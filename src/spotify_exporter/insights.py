"""Local archive comparisons, search, and privacy-preserving listening insights."""

import json
import sqlite3
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any, cast

from spotify_exporter.exporter import export_manifest, export_text
from spotify_exporter.manifest import utc_now

APPEND_ONLY_DATASETS = frozenset({"recently_played"})


class ArchiveInsights:
    """Read an exporter archive without contacting Spotify."""

    def __init__(self, path: Path) -> None:
        """Open an existing archive for local analysis."""
        self.path = path.expanduser()
        if not self.path.is_file():
            raise FileNotFoundError(f"SQLite archive does not exist: {self.path}")
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row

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
                hour_counts[f"{played_at.hour:02d}:00"] += 1
                weekday_counts[played_at.strftime("%A")] += 1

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


def render_dashboard(summary: dict[str, Any], comparison: dict[str, Any]) -> str:
    """Render a dependency-free local HTML dashboard."""
    listening = cast(dict[str, Any], summary["listening"])
    dataset_counts = cast(dict[str, int], summary["dataset_counts"])
    comparisons = cast(dict[str, dict[str, Any]], comparison["datasets"])
    count_cards = "".join(
        f"<div class='card'><strong>{count:,}</strong><span>{escape(name)}</span></div>"
        for name, count in dataset_counts.items()
    )
    top_artists = _render_ranked_list(cast(list[dict[str, Any]], listening["top_artists"]))
    top_tracks = _render_ranked_list(cast(list[dict[str, Any]], listening["top_tracks"]))
    change_rows = "".join(
        "<tr>"
        f"<td>{escape(dataset)}</td>"
        f"<td>{details['added_count']}</td>"
        f"<td>{details['removed_count']}</td>"
        f"<td>{details['updated_count']}</td>"
        "</tr>"
        for dataset, details in comparisons.items()
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Spotify Exporter Insights</title>
  <style>
    :root {{ color-scheme: dark; font-family: system-ui, sans-serif; }}
    body {{ max-width: 1100px; margin: 0 auto; padding: 2rem; background: #0b0f0d;
      color: #f4f7f5; }}
    h1, h2 {{ color: #1ed760; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 1rem; }}
    .card, section {{ background: #151b18; border: 1px solid #29332e; border-radius: 12px;
      padding: 1rem; margin-bottom: 1rem; }}
    .card strong {{ display: block; font-size: 1.8rem; }}
    .card span, small {{ color: #aebbb4; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ padding: .6rem; text-align: left; border-bottom: 1px solid #29332e; }}
    ol {{ line-height: 1.8; }}
  </style>
</head>
<body>
  <h1>Spotify Exporter Insights</h1>
  <small>Generated {escape(str(summary["generated_at"]))}; all analysis is local.</small>
  <h2>Archive</h2><div class="grid">{count_cards}</div>
  <section><h2>Listening</h2>
    <div class="grid">
      <div class="card"><strong>{listening["total_plays"]:,}</strong><span>plays</span></div>
      <div class="card"><strong>{listening["unique_tracks"]:,}</strong><span>unique tracks</span></div>
      <div class="card"><strong>{listening["estimated_listening_hours"]}</strong><span>estimated hours</span></div>
      <div class="card"><strong>{float(listening["repeat_ratio"]):.0%}</strong><span>repeat ratio</span></div>
    </div>
  </section>
  <div class="grid">
    <section><h2>Top artists</h2>{top_artists}</section>
    <section><h2>Top tracks</h2>{top_tracks}</section>
  </div>
  <section><h2>Changes in this run</h2>
    <table><thead><tr><th>Dataset</th><th>Added</th><th>Removed</th><th>Updated</th></tr></thead>
    <tbody>{change_rows}</tbody></table>
  </section>
</body>
</html>
"""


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


def _render_ranked_list(items: list[dict[str, Any]]) -> str:
    """Render one compact ordered list."""
    if not items:
        return "<p>No listening history archived yet.</p>"
    rows = "".join(
        f"<li>{escape(str(item['name']))} <small>({item['plays']} plays)</small></li>"
        for item in items
    )
    return f"<ol>{rows}</ol>"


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
