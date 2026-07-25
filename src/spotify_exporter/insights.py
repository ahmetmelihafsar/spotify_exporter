"""Local archive comparisons, search, and privacy-preserving listening insights."""

import json
import sqlite3
from pathlib import Path
from types import TracebackType
from typing import Any, Self, cast

from spotify_exporter.archive import (
    ARCHIVE_SCHEMA_VERSION,
    ArchiveSchemaError,
)
from spotify_exporter.exporter import export_manifest, export_text
from spotify_exporter.insight_models import (
    ArchiveOverview,
    ArchiveRecordItem,
    ArchiveRecordPage,
    DatasetCount,
    ExportRunItem,
    ExportRunPage,
    LinkFilter,
    ListeningOverview,
    RankedPlay,
    RecordKind,
    RecordSort,
    RunChanges,
    TimeBucket,
)
from spotify_exporter.insight_queries import (
    bounded_dataset_changes,
    listening_summary,
)
from spotify_exporter.insight_reports import render_dashboard
from spotify_exporter.manifest import utc_now

APPEND_ONLY_DATASETS = frozenset({"recently_played"})
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MAX_PAGE_SIZE = 200
MAX_CHANGE_DETAILS = 100
RECORD_KINDS = frozenset(
    {"track", "artist", "album", "playlist", "show", "episode", "audiobook", "other"}
)
RECORD_KIND_SQL = """
CASE
    WHEN dataset IN ('liked_songs', 'playlist_tracks', 'recently_played')
         OR dataset LIKE 'top_tracks_%' THEN 'track'
    WHEN dataset = 'followed_artists' OR dataset LIKE 'top_artists_%' THEN 'artist'
    WHEN dataset = 'saved_albums' THEN 'album'
    WHEN dataset = 'playlists' THEN 'playlist'
    WHEN dataset = 'saved_shows' THEN 'show'
    WHEN dataset = 'saved_episodes' THEN 'episode'
    WHEN dataset = 'saved_audiobooks' THEN 'audiobook'
    ELSE 'other'
END
"""
SPOTIFY_LINK_SQL = """
COALESCE(
    NULLIF(json_extract(record_json, '$.track_url'), ''),
    NULLIF(json_extract(record_json, '$.url'), ''),
    ''
)
"""


class ArchiveInsights:
    """Read an exporter archive without contacting Spotify."""

    def __init__(self, path: Path) -> None:
        """Open an existing archive for local analysis."""
        self.path = path.expanduser()
        if not self.path.is_file():
            raise FileNotFoundError(f"SQLite archive does not exist: {self.path}")
        archive_uri = f"{self.path.resolve().as_uri()}?mode=ro"
        self.connection = sqlite3.connect(archive_uri, uri=True)
        try:
            self.connection.row_factory = sqlite3.Row
            self.connection.execute("PRAGMA query_only = ON")
            self.connection.create_function(
                "casefold",
                1,
                _sqlite_casefold,
                deterministic=True,
            )
            self._validate_archive()
        except BaseException:
            self.connection.close()
            raise

    def __enter__(self) -> Self:
        """Return this open archive reader."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the archive reader when leaving a context."""
        self.close()

    def _validate_archive(self) -> None:
        """Reject foreign, corrupt, or unsupported databases before querying."""
        try:
            row = self.connection.execute(
                """
                SELECT value
                FROM archive_metadata
                WHERE key = 'schema_version'
                """
            ).fetchone()
        except sqlite3.DatabaseError as exc:
            raise ArchiveSchemaError("This is not a valid Spotify Exporter archive.") from exc
        if row is None:
            raise ArchiveSchemaError("This is not a valid Spotify Exporter archive.")
        try:
            version = int(row["value"])
        except (TypeError, ValueError) as exc:
            raise ArchiveSchemaError("Archive schema version is invalid.") from exc
        if version != ARCHIVE_SCHEMA_VERSION:
            raise ArchiveSchemaError(
                f"Archive schema version {version} is unsupported; "
                f"this application supports version {ARCHIVE_SCHEMA_VERSION}."
            )

    def summary(self) -> dict[str, Any]:
        """Return library counts and listening statistics from archived records."""
        dataset_counts = {
            str(row["dataset"]): int(row["records"])
            for row in self.connection.execute(
                """
                SELECT dataset, COUNT(*) AS records
                FROM archive_records
                GROUP BY dataset
                ORDER BY dataset
                """
            )
        }
        listening = listening_summary(self.connection)
        total_plays = int(listening["total_plays"])
        unique_tracks = int(listening["unique_tracks"])
        repeat_ratio = (1 - unique_tracks / total_plays) if total_plays else 0.0
        return {
            "generated_at": utc_now(),
            "archive_path": str(self.path),
            "dataset_counts": dataset_counts,
            "listening": {
                "total_plays": total_plays,
                "unique_tracks": unique_tracks,
                "first_played_at": listening["first_played_at"],
                "latest_played_at": listening["latest_played_at"],
                "repeat_ratio": round(repeat_ratio, 4),
                "estimated_listening_hours": round(
                    int(listening["total_duration_ms"]) / 3_600_000,
                    2,
                ),
                "top_tracks": listening["top_tracks"],
                "top_artists": listening["top_artists"],
                "plays_by_hour": listening["plays_by_hour"],
                "plays_by_weekday": listening["plays_by_weekday"],
            },
        }

    def overview(self) -> ArchiveOverview:
        """Return typed overview metrics with complete chronological time buckets."""
        summary = self.summary()
        listening = cast(dict[str, Any], summary["listening"])
        hours = cast(dict[str, int], listening["plays_by_hour"])
        weekdays = cast(dict[str, int], listening["plays_by_weekday"])
        return ArchiveOverview(
            generated_at=str(summary["generated_at"]),
            archive_path=str(summary["archive_path"]),
            dataset_counts=tuple(
                DatasetCount(dataset=str(dataset), records=int(records))
                for dataset, records in cast(
                    dict[str, int],
                    summary["dataset_counts"],
                ).items()
            ),
            listening=ListeningOverview(
                total_plays=int(listening["total_plays"]),
                unique_tracks=int(listening["unique_tracks"]),
                first_played_at=(
                    str(listening["first_played_at"])
                    if listening["first_played_at"] is not None
                    else None
                ),
                latest_played_at=(
                    str(listening["latest_played_at"])
                    if listening["latest_played_at"] is not None
                    else None
                ),
                repeat_ratio=float(listening["repeat_ratio"]),
                estimated_listening_hours=float(listening["estimated_listening_hours"]),
                top_tracks=_ranked_plays(listening["top_tracks"]),
                top_artists=_ranked_plays(listening["top_artists"]),
                plays_by_hour=tuple(
                    TimeBucket(label=f"{hour:02d}:00", plays=hours.get(f"{hour:02d}:00", 0))
                    for hour in range(24)
                ),
                plays_by_weekday=tuple(
                    TimeBucket(label=weekday, plays=weekdays.get(weekday, 0))
                    for weekday in WEEKDAYS
                ),
            ),
        )

    def record_page(
        self,
        *,
        query: str = "",
        dataset: str | None = None,
        kind: RecordKind | None = None,
        link: LinkFilter = "any",
        limit: int = 50,
        offset: int = 0,
        sort: RecordSort = "newest",
    ) -> ArchiveRecordPage:
        """Return a bounded, filtered page of current normalized records."""
        page_limit, page_offset = _bounded_page(limit, offset)
        conditions: list[str] = []
        parameters: list[object] = []
        if dataset is not None:
            conditions.append("dataset = ?")
            parameters.append(dataset)
        if kind is not None:
            if kind not in RECORD_KINDS:
                raise ValueError(f"Unsupported archive item type: {kind}")
            conditions.append(f"({RECORD_KIND_SQL}) = ?")
            parameters.append(kind)
        if link == "available":
            conditions.append(f"({SPOTIFY_LINK_SQL}) LIKE 'https://open.spotify.com/%'")
        elif link == "missing":
            conditions.append(f"({SPOTIFY_LINK_SQL}) NOT LIKE 'https://open.spotify.com/%'")
        elif link != "any":
            raise ValueError(f"Unsupported Spotify link filter: {link}")
        normalized_query = query.casefold().strip()
        if normalized_query:
            conditions.append("instr(casefold(record_json), ?) > 0")
            parameters.append(normalized_query)
        where_sql = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        total_row = self.connection.execute(
            f"SELECT COUNT(*) AS records FROM archive_records{where_sql}",  # noqa: S608
            parameters,
        ).fetchone()
        assert total_row is not None
        order_sql = {
            "newest": "last_seen_at DESC, dataset ASC, record_key ASC",
            "oldest": "first_seen_at ASC, dataset ASC, record_key ASC",
            "dataset": "dataset ASC, last_seen_at DESC, record_key ASC",
        }[sort]
        rows = self.connection.execute(
            f"""
            SELECT dataset, record_key, record_json, first_seen_at,
                   last_seen_at, last_run_id
            FROM archive_records
            {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,  # noqa: S608
            (*parameters, page_limit, page_offset),
        )
        return ArchiveRecordPage(
            items=tuple(
                ArchiveRecordItem(
                    dataset=str(row["dataset"]),
                    record_key=str(row["record_key"]),
                    record=_load_record(str(row["record_json"])),
                    first_seen_at=str(row["first_seen_at"]),
                    last_seen_at=str(row["last_seen_at"]),
                    last_run_id=str(row["last_run_id"]),
                )
                for row in rows
            ),
            total=int(total_row["records"]),
            offset=page_offset,
            limit=page_limit,
            datasets=self.datasets(),
        )

    def datasets(self) -> tuple[str, ...]:
        """Return normalized dataset names present in this archive."""
        rows = self.connection.execute(
            "SELECT DISTINCT dataset FROM archive_records ORDER BY dataset"
        )
        return tuple(str(row["dataset"]) for row in rows)

    def run_page(self, *, limit: int = 25, offset: int = 0) -> ExportRunPage:
        """Return a bounded page of export runs in reverse chronological order."""
        page_limit, page_offset = _bounded_page(limit, offset)
        total_row = self.connection.execute("SELECT COUNT(*) AS runs FROM export_runs").fetchone()
        assert total_row is not None
        rows = self.connection.execute(
            """
            SELECT run_id, started_at, completed_at, status, request_json,
                   output_directory
            FROM export_runs
            ORDER BY started_at DESC, rowid DESC
            LIMIT ? OFFSET ?
            """,
            (page_limit, page_offset),
        )
        items: list[ExportRunItem] = []
        for row in rows:
            run_id = str(row["run_id"])
            dataset_rows = self.connection.execute(
                """
                SELECT DISTINCT dataset
                FROM run_records
                WHERE run_id = ?
                ORDER BY dataset
                """,
                (run_id,),
            )
            items.append(
                ExportRunItem(
                    run_id=run_id,
                    started_at=str(row["started_at"]),
                    completed_at=(
                        str(row["completed_at"]) if row["completed_at"] is not None else None
                    ),
                    status=str(row["status"]),
                    output_directory=str(row["output_directory"]),
                    request=_load_record(str(row["request_json"])),
                    datasets=tuple(str(item["dataset"]) for item in dataset_rows),
                )
            )
        return ExportRunPage(
            items=tuple(items),
            total=int(total_row["runs"]),
            offset=page_offset,
            limit=page_limit,
        )

    def run_changes(
        self,
        run_id: str,
        *,
        detail_limit: int = MAX_CHANGE_DETAILS,
    ) -> RunChanges:
        """Return complete change counts with bounded per-kind details."""
        run = self.connection.execute(
            """
            SELECT started_at, status
            FROM export_runs
            WHERE run_id = ?
            """,
            (run_id,),
        ).fetchone()
        if run is None:
            raise ValueError(f"Archive run does not exist: {run_id}")
        datasets = [
            str(row["dataset"])
            for row in self.connection.execute(
                """
                SELECT DISTINCT dataset
                FROM run_records
                WHERE run_id = ?
                ORDER BY dataset
                """,
                (run_id,),
            )
        ]
        return RunChanges(
            run_id=run_id,
            run_started_at=str(run["started_at"]),
            run_status=str(run["status"]),
            datasets=tuple(
                bounded_dataset_changes(
                    self.connection,
                    run_id=run_id,
                    previous_run_id=self._previous_run_id(run_id, dataset),
                    dataset=dataset,
                    limit=detail_limit,
                    append_only=dataset in APPEND_ONLY_DATASETS,
                    ranked=dataset.startswith(("top_tracks_", "top_artists_")),
                )
                for dataset in datasets
            ),
        )

    def compare_run(
        self,
        run_id: str,
        datasets: list[str],
    ) -> dict[str, Any]:
        """Compare a run's snapshots with the preceding snapshot per dataset."""
        run = self.connection.execute(
            """
            SELECT run_id, started_at, status
            FROM export_runs
            WHERE run_id = ?
            """,
            (run_id,),
        ).fetchone()
        if run is None:
            raise ValueError(f"Archive run does not exist: {run_id}")

        comparisons: dict[str, Any] = {}
        for dataset in datasets:
            current = self._run_records(run_id, dataset)
            previous_run_id = self._previous_run_id(run_id, dataset)
            previous = (
                self._run_records(previous_run_id, dataset) if previous_run_id is not None else {}
            )
            comparisons[dataset] = _compare_records(
                dataset,
                current,
                previous,
                previous_run_id,
            )

        return {
            "generated_at": utc_now(),
            "run_id": run_id,
            "run_started_at": run["started_at"],
            "run_status": run["status"],
            "datasets": comparisons,
        }

    def search(
        self,
        query: str,
        *,
        dataset: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Search normalized archive JSON locally with an optional dataset filter."""
        if not query.casefold().strip():
            return []
        page = self.record_page(
            query=query,
            dataset=dataset,
            limit=limit,
        )
        return [{"dataset": item.dataset, "record": item.record} for item in page.items]

    def latest_dashboard_data(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return summary and comparison data for the latest archived run."""
        latest = self.connection.execute(
            """
            SELECT run_id, started_at, status
            FROM export_runs
            WHERE status IN ('completed', 'partial')
            ORDER BY started_at DESC, rowid DESC
            LIMIT 1
            """
        ).fetchone()
        summary = self.summary()
        if latest is None:
            return (
                summary,
                {
                    "generated_at": utc_now(),
                    "run_id": None,
                    "run_started_at": None,
                    "run_status": None,
                    "datasets": {},
                },
            )
        run_id = str(latest["run_id"])
        datasets = [
            str(row["dataset"])
            for row in self.connection.execute(
                """
                SELECT DISTINCT dataset
                FROM run_records
                WHERE run_id = ?
                ORDER BY dataset
                """,
                (run_id,),
            )
        ]
        return summary, self.compare_run(run_id, datasets)

    def close(self) -> None:
        """Close the archive connection."""
        self.connection.close()

    def _run_records(self, run_id: str, dataset: str) -> dict[str, dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT record_key, record_json
            FROM run_records
            WHERE run_id = ? AND dataset = ?
            """,
            (run_id, dataset),
        )
        return {str(row["record_key"]): _load_record(str(row["record_json"])) for row in rows}

    def _previous_run_id(self, run_id: str, dataset: str) -> str | None:
        row = self.connection.execute(
            """
            SELECT previous.run_id
            FROM export_runs AS current
            JOIN export_runs AS previous
              ON (
                previous.started_at < current.started_at
                OR (
                  previous.started_at = current.started_at
                  AND previous.rowid < current.rowid
                )
              )
            WHERE current.run_id = ?
              AND previous.status IN ('completed', 'partial')
              AND EXISTS (
                SELECT 1
                FROM run_records
                WHERE run_records.run_id = previous.run_id
                  AND run_records.dataset = ?
              )
            ORDER BY previous.started_at DESC, previous.rowid DESC
            LIMIT 1
            """,
            (run_id, dataset),
        ).fetchone()
        return str(row["run_id"]) if row is not None else None


def generate_archive_reports(
    archive_path: Path,
    output_directory: Path,
    run_id: str,
    datasets: list[str],
) -> list[str]:
    """Write summary, comparison, and standalone HTML reports for one run."""
    insights = ArchiveInsights(archive_path)
    try:
        summary = insights.summary()
        comparison = insights.compare_run(run_id, datasets)
    finally:
        insights.close()

    summary_path = output_directory / "insights.json"
    changes_path = output_directory / "changes.json"
    dashboard_path = output_directory / "insights.html"
    export_manifest(summary, str(summary_path))
    export_manifest(comparison, str(changes_path))
    export_text(
        render_dashboard(summary, comparison),
        dashboard_path,
        overwrite=True,
    )
    return [str(summary_path), str(changes_path), str(dashboard_path)]


def _bounded_page(limit: int, offset: int) -> tuple[int, int]:
    """Normalize pagination inputs to safe deterministic bounds."""
    return max(1, min(limit, MAX_PAGE_SIZE)), max(0, offset)


def _ranked_plays(value: object) -> tuple[RankedPlay, ...]:
    """Convert trusted ranked-play dictionaries to typed items."""
    items = cast(list[dict[str, Any]], value)
    return tuple(RankedPlay(name=str(item["name"]), plays=int(item["plays"])) for item in items)


def _sqlite_casefold(value: object) -> str:
    """Case-fold one SQLite value for local Unicode-aware search."""
    return str(value or "").casefold()


def _compare_records(
    dataset: str,
    current: dict[str, dict[str, Any]],
    previous: dict[str, dict[str, Any]],
    previous_run_id: str | None,
) -> dict[str, Any]:
    """Return added, removed, updated, and rank movement details."""
    current_keys = set(current)
    previous_keys = set(previous)
    added_keys = current_keys if dataset in APPEND_ONLY_DATASETS else current_keys - previous_keys
    removed_keys: set[str] = (
        set() if dataset in APPEND_ONLY_DATASETS else previous_keys - current_keys
    )
    shared_keys = current_keys & previous_keys
    updated_keys = {key for key in shared_keys if current[key] != previous[key]}
    ranking_changes = []
    if dataset.startswith(("top_tracks_", "top_artists_")):
        for key in sorted(shared_keys):
            before_rank = previous[key].get("rank")
            after_rank = current[key].get("rank")
            if before_rank != after_rank:
                ranking_changes.append(
                    {
                        "id": current[key].get("id"),
                        "name": current[key].get("name"),
                        "before": before_rank,
                        "after": after_rank,
                    }
                )
    return {
        "previous_run_id": previous_run_id,
        "added_count": len(added_keys),
        "removed_count": len(removed_keys),
        "updated_count": len(updated_keys),
        "added": [current[key] for key in sorted(added_keys)],
        "removed": [previous[key] for key in sorted(removed_keys)],
        "updated": [
            {"before": previous[key], "after": current[key]} for key in sorted(updated_keys)
        ],
        "ranking_changes": ranking_changes,
    }


def _load_record(value: str) -> dict[str, Any]:
    """Load one trusted record object stored by the exporter."""
    parsed: object = json.loads(value)
    if not isinstance(parsed, dict):
        raise ValueError("Archive record is not a JSON object.")
    return cast(dict[str, Any], parsed)
