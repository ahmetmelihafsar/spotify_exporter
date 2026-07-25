"""Local archive comparisons, search, and privacy-preserving listening insights."""

import json
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Any, Self, cast

from spotify_exporter.exporter import export_manifest, export_text
from spotify_exporter.insight_models import (
    ArchiveOverview,
    ArchiveRecordItem,
    ArchiveRecordPage,
    DatasetChanges,
    DatasetCount,
    ExportRunItem,
    ExportRunPage,
    ListeningOverview,
    RankedPlay,
    RankingChange,
    RecordSort,
    RunChanges,
    TimeBucket,
)
from spotify_exporter.insight_reports import render_dashboard
from spotify_exporter.manifest import utc_now

APPEND_ONLY_DATASETS = frozenset({"recently_played"})
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MAX_PAGE_SIZE = 200


class ArchiveInsights:
    """Read an exporter archive without contacting Spotify."""

    def __init__(self, path: Path) -> None:
        """Open an existing archive for local analysis."""
        self.path = path.expanduser()
        if not self.path.is_file():
            raise FileNotFoundError(f"SQLite archive does not exist: {self.path}")
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.create_function("casefold", 1, _sqlite_casefold, deterministic=True)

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
        recent_records = self._archived_records("recently_played")
        track_counts: Counter[str] = Counter()
        artist_counts: Counter[str] = Counter()
        hour_counts: Counter[str] = Counter()
        weekday_counts: Counter[str] = Counter()
        total_duration_ms = 0

        for record in recent_records:
            track_name = str(record.get("track_name") or "Unknown track")
            track_id = str(record.get("track_id") or track_name)
            track_counts[f"{track_name}\x00{track_id}"] += 1
            for artist in str(record.get("artists") or "Unknown artist").split(","):
                artist_counts[artist.strip()] += 1
            duration_ms = record.get("duration_ms")
            if isinstance(duration_ms, int):
                total_duration_ms += duration_ms
            played_at = _parse_datetime(record.get("played_at"))
            if played_at is not None:
                local_played_at = played_at.astimezone()
                hour_counts[f"{local_played_at.hour:02d}:00"] += 1
                weekday_counts[local_played_at.strftime("%A")] += 1

        total_plays = len(recent_records)
        unique_tracks = len(track_counts)
        repeat_ratio = (1 - unique_tracks / total_plays) if total_plays else 0.0
        return {
            "generated_at": utc_now(),
            "archive_path": str(self.path),
            "dataset_counts": dataset_counts,
            "listening": {
                "total_plays": total_plays,
                "unique_tracks": unique_tracks,
                "repeat_ratio": round(repeat_ratio, 4),
                "estimated_listening_hours": round(total_duration_ms / 3_600_000, 2),
                "top_tracks": [
                    {"name": key.split("\x00", 1)[0], "plays": count}
                    for key, count in track_counts.most_common(10)
                ],
                "top_artists": [
                    {"name": name, "plays": count} for name, count in artist_counts.most_common(10)
                ],
                "plays_by_hour": dict(sorted(hour_counts.items())),
                "plays_by_weekday": dict(weekday_counts),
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

    def run_changes(self, run_id: str) -> RunChanges:
        """Return typed per-dataset changes for one archived export run."""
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
        comparison = self.compare_run(run_id, datasets)
        raw_datasets = cast(dict[str, dict[str, Any]], comparison["datasets"])
        return RunChanges(
            run_id=str(comparison["run_id"]),
            run_started_at=str(comparison["run_started_at"]),
            run_status=str(comparison["run_status"]),
            datasets=tuple(
                _typed_dataset_changes(dataset, raw_datasets[dataset]) for dataset in datasets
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
        normalized_query = query.casefold().strip()
        if not normalized_query:
            return []
        parameters: tuple[object, ...]
        sql = "SELECT dataset, record_json FROM archive_records"
        if dataset is not None:
            sql += " WHERE dataset = ?"
            parameters = (dataset,)
        else:
            parameters = ()
        sql += " ORDER BY last_seen_at DESC"

        matches: list[dict[str, Any]] = []
        for row in self.connection.execute(sql, parameters):
            record_json = str(row["record_json"])
            if normalized_query not in record_json.casefold():
                continue
            matches.append(
                {
                    "dataset": str(row["dataset"]),
                    "record": _load_record(record_json),
                }
            )
            if len(matches) >= max(1, min(limit, 1000)):
                break
        return matches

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

    def _archived_records(self, dataset: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT record_json
            FROM archive_records
            WHERE dataset = ?
            """,
            (dataset,),
        )
        return [_load_record(str(row["record_json"])) for row in rows]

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


def _typed_dataset_changes(
    dataset: str,
    details: dict[str, Any],
) -> DatasetChanges:
    """Convert one trusted comparison dictionary to a typed result."""
    ranking_items = cast(list[dict[str, Any]], details["ranking_changes"])
    return DatasetChanges(
        dataset=dataset,
        previous_run_id=(
            str(details["previous_run_id"]) if details["previous_run_id"] is not None else None
        ),
        added=tuple(cast(list[dict[str, Any]], details["added"])),
        removed=tuple(cast(list[dict[str, Any]], details["removed"])),
        updated=tuple(cast(list[dict[str, Any]], details["updated"])),
        ranking_changes=tuple(
            RankingChange(
                item_id=str(item["id"]) if item.get("id") is not None else None,
                name=str(item["name"]) if item.get("name") is not None else None,
                before=_optional_int(item.get("before")),
                after=_optional_int(item.get("after")),
            )
            for item in ranking_items
        ),
    )


def _optional_int(value: object) -> int | None:
    """Return an integer only when the trusted JSON value is numeric."""
    return int(value) if isinstance(value, int) else None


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


def _parse_datetime(value: object) -> datetime | None:
    """Parse an optional Spotify UTC timestamp."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
