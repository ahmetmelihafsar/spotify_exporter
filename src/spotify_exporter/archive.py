"""Transactional SQLite archive for export history and incremental synchronization."""

import hashlib
import json
import os
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from platformdirs import user_data_path

ArchiveRunStatus = Literal["running", "completed", "partial", "failed", "cancelled"]
ArchiveMode = Literal["disabled", "private", "custom"]
ARCHIVE_SCHEMA_VERSION = 1


class ArchiveSchemaError(RuntimeError):
    """Raised when an archive requires an unsupported migration."""


def default_archive_path() -> Path:
    """Return the operating-system appropriate persistent archive path."""
    return user_data_path("spotify-exporter") / "spotify-archive.sqlite3"


def resolve_archive_path(mode: ArchiveMode, custom_path: str = "") -> Path | None:
    """Resolve an explicit local-history preference to an archive path."""
    if mode == "disabled":
        return None
    if mode == "private":
        return default_archive_path()
    normalized_path = custom_path.strip()
    if not normalized_path:
        raise ValueError("Choose a custom archive location before exporting.")
    return Path(normalized_path).expanduser()


def record_key(dataset: str, record: dict[str, Any]) -> str:
    """Return a stable identity for one normalized dataset record."""
    identity: tuple[object, ...]
    if dataset == "recently_played":
        identity = (
            record.get("played_at"),
            record.get("track_id"),
            record.get("context_uri"),
        )
    elif dataset == "playlist_tracks":
        identity = (
            record.get("playlist_id"),
            record.get("track_id"),
            record.get("added_at"),
            record.get("position"),
        )
    else:
        identity = (record.get("id"),)

    if any(value not in (None, "") for value in identity):
        identity_json = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
    else:
        identity_json = _canonical_json(record)
    return hashlib.sha256(f"{dataset}:{identity_json}".encode()).hexdigest()


class ArchiveStore:
    """Store normalized records and immutable per-run snapshots in SQLite."""

    def __init__(self, path: Path) -> None:
        """Open or create an archive and initialize its versioned schema."""
        self.path = path.expanduser()
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        os.chmod(self.path, 0o600)
        try:
            self.connection.execute("PRAGMA foreign_keys = ON")
            self.connection.execute("PRAGMA journal_mode = WAL")
            self._initialize_schema()
            self._validate_schema_version()
        except BaseException:
            self.connection.close()
            raise

    def begin_run(self, request: dict[str, Any], output_directory: str) -> str:
        """Create a running archive entry and return its opaque run id."""
        run_id = uuid4().hex
        self.connection.execute(
            """
            INSERT INTO export_runs (
                run_id, started_at, status, request_json, output_directory
            ) VALUES (?, ?, 'running', ?, ?)
            """,
            (run_id, _utc_now(), _canonical_json(request), output_directory),
        )
        self.connection.commit()
        return run_id

    def finish_run(self, run_id: str, status: ArchiveRunStatus) -> None:
        """Finish an archive run with the matching manifest status."""
        self.connection.execute(
            """
            UPDATE export_runs
            SET completed_at = ?, status = ?
            WHERE run_id = ?
            """,
            (_utc_now(), status, run_id),
        )
        self.connection.commit()

    def capture_dataset(
        self,
        run_id: str,
        dataset: str,
        records: Iterable[dict[str, Any]],
    ) -> Iterator[dict[str, Any]]:
        """Archive records transactionally while yielding them to file writers."""
        cursor = self.connection.cursor()
        latest_played_ms: int | None = None
        cursor.execute("BEGIN")
        try:
            for record in records:
                key = record_key(dataset, record)
                record_json = _canonical_json(record)
                existing = cursor.execute(
                    """
                    SELECT record_json
                    FROM archive_records
                    WHERE dataset = ? AND record_key = ?
                    """,
                    (dataset, key),
                ).fetchone()
                change_kind = (
                    "new"
                    if existing is None
                    else "unchanged"
                    if existing[0] == record_json
                    else "updated"
                )
                now = _utc_now()
                cursor.execute(
                    """
                    INSERT INTO archive_records (
                        dataset, record_key, record_json, first_seen_at,
                        last_seen_at, last_run_id
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(dataset, record_key) DO UPDATE SET
                        record_json = excluded.record_json,
                        last_seen_at = excluded.last_seen_at,
                        last_run_id = excluded.last_run_id
                    """,
                    (dataset, key, record_json, now, now, run_id),
                )
                cursor.execute(
                    """
                    INSERT INTO run_records (
                        run_id, dataset, record_key, record_json, change_kind
                    ) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(run_id, dataset, record_key) DO UPDATE SET
                        record_json = excluded.record_json,
                        change_kind = excluded.change_kind
                    """,
                    (run_id, dataset, key, record_json, change_kind),
                )
                if dataset == "recently_played":
                    played_ms = _iso_to_milliseconds(record.get("played_at"))
                    if played_ms is not None:
                        latest_played_ms = max(latest_played_ms or played_ms, played_ms)
                yield record

            if latest_played_ms is not None:
                cursor.execute(
                    """
                    INSERT INTO archive_metadata (key, value)
                    VALUES ('recently_played_after_ms', ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (str(latest_played_ms),),
                )
            self.connection.commit()
        except BaseException:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def recent_played_after_ms(self) -> int | None:
        """Return the newest successfully archived recent-play timestamp."""
        row = self.connection.execute(
            """
            SELECT value FROM archive_metadata
            WHERE key = 'recently_played_after_ms'
            """
        ).fetchone()
        if row is None:
            return None
        try:
            return int(row[0])
        except (TypeError, ValueError):
            return None

    def close(self) -> None:
        """Close the SQLite connection."""
        self.connection.close()

    def _initialize_schema(self) -> None:
        """Create archive schema version 1 without modifying existing records."""
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS archive_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS export_runs (
                run_id TEXT PRIMARY KEY,
                started_at TEXT NOT NULL,
                completed_at TEXT,
                status TEXT NOT NULL,
                request_json TEXT NOT NULL,
                output_directory TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS archive_records (
                dataset TEXT NOT NULL,
                record_key TEXT NOT NULL,
                record_json TEXT NOT NULL,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                last_run_id TEXT NOT NULL,
                PRIMARY KEY (dataset, record_key),
                FOREIGN KEY (last_run_id) REFERENCES export_runs(run_id)
            );

            CREATE TABLE IF NOT EXISTS run_records (
                run_id TEXT NOT NULL,
                dataset TEXT NOT NULL,
                record_key TEXT NOT NULL,
                record_json TEXT NOT NULL,
                change_kind TEXT NOT NULL,
                PRIMARY KEY (run_id, dataset, record_key),
                FOREIGN KEY (run_id) REFERENCES export_runs(run_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS run_records_dataset_idx
            ON run_records(dataset, run_id);

            CREATE INDEX IF NOT EXISTS archive_records_updated_idx
            ON archive_records(last_seen_at DESC, dataset, record_key);

            CREATE INDEX IF NOT EXISTS export_runs_started_idx
            ON export_runs(started_at DESC);

            INSERT INTO archive_metadata (key, value)
            VALUES ('schema_version', '1')
            ON CONFLICT(key) DO NOTHING;
            """
        )
        self.connection.commit()

    def _validate_schema_version(self) -> None:
        """Reject archives newer than this application can safely understand."""
        row = self.connection.execute(
            """
            SELECT value FROM archive_metadata
            WHERE key = 'schema_version'
            """
        ).fetchone()
        try:
            version = int(row[0]) if row is not None else 0
        except (TypeError, ValueError) as exc:
            raise ArchiveSchemaError("Archive schema version is invalid.") from exc
        if version != ARCHIVE_SCHEMA_VERSION:
            raise ArchiveSchemaError(
                f"Archive schema version {version} is unsupported; "
                f"this application supports version {ARCHIVE_SCHEMA_VERSION}."
            )
        self.connection.execute(f"PRAGMA user_version = {ARCHIVE_SCHEMA_VERSION}")
        self.connection.commit()


def _canonical_json(value: object) -> str:
    """Serialize values deterministically for equality checks and hashing."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _utc_now() -> str:
    """Return a stable UTC timestamp."""
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _iso_to_milliseconds(value: object) -> int | None:
    """Convert a Spotify ISO timestamp to Unix milliseconds."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return int(parsed.timestamp() * 1000)


def delete_archive(path: Path) -> list[Path]:
    """Delete an exact, validated Spotify Exporter archive and its sidecars.

    Args:
        path: Explicit archive database path.

    Returns:
        Files that were removed. An absent target returns an empty list.

    Raises:
        ValueError: If the file is not a recognized Spotify Exporter archive.
    """
    archive_path = path.expanduser()
    if not archive_path.exists():
        return []
    if not archive_path.is_file():
        raise ValueError(f"Archive target is not a file: {archive_path}")

    uri = f"{archive_path.resolve().as_uri()}?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            row = connection.execute(
                """
                SELECT value
                FROM archive_metadata
                WHERE key = 'schema_version'
                """
            ).fetchone()
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"Refusing to delete an unrecognized SQLite file: {archive_path}") from exc
    if row is None:
        raise ValueError(
            f"Refusing to delete a database without Spotify Exporter metadata: {archive_path}"
        )

    candidates = [
        archive_path,
        Path(f"{archive_path}-wal"),
        Path(f"{archive_path}-shm"),
    ]
    removed: list[Path] = []
    for candidate in candidates:
        if candidate.is_file():
            candidate.unlink()
            removed.append(candidate)
    return removed
