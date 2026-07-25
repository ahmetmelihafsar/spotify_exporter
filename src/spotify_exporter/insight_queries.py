"""Bounded SQLite aggregations for native local insight consumers."""

import json
import sqlite3
from typing import Any, Literal, cast

from spotify_exporter.insight_models import (
    DatasetChanges,
    RankingChange,
)

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
ChangeKind = Literal["added", "removed", "updated"]


def listening_summary(connection: sqlite3.Connection) -> dict[str, Any]:
    """Aggregate recent-play metrics in SQLite with bounded result sets."""
    statistics = connection.execute(
        """
        SELECT
            COUNT(*) AS total_plays,
            MIN(json_extract(record_json, '$.played_at')) AS first_played_at,
            MAX(json_extract(record_json, '$.played_at')) AS latest_played_at,
            COUNT(
                DISTINCT COALESCE(
                    NULLIF(json_extract(record_json, '$.track_id'), ''),
                    NULLIF(json_extract(record_json, '$.track_name'), ''),
                    'Unknown track'
                )
            ) AS unique_tracks,
            COALESCE(
                SUM(
                    CASE
                        WHEN json_type(record_json, '$.duration_ms')
                             IN ('integer', 'real')
                        THEN CAST(
                            json_extract(record_json, '$.duration_ms') AS INTEGER
                        )
                        ELSE 0
                    END
                ),
                0
            ) AS total_duration_ms
        FROM archive_records
        WHERE dataset = 'recently_played'
        """
    ).fetchone()
    assert statistics is not None
    top_tracks = [
        {"name": str(row["name"]), "plays": int(row["plays"])}
        for row in connection.execute(
            """
            SELECT
                MIN(
                    COALESCE(
                        NULLIF(json_extract(record_json, '$.track_name'), ''),
                        'Unknown track'
                    )
                ) AS name,
                COUNT(*) AS plays
            FROM archive_records
            WHERE dataset = 'recently_played'
            GROUP BY COALESCE(
                NULLIF(json_extract(record_json, '$.track_id'), ''),
                NULLIF(json_extract(record_json, '$.track_name'), ''),
                'Unknown track'
            )
            ORDER BY plays DESC, name COLLATE NOCASE ASC
            LIMIT 10
            """
        )
    ]
    top_artists = [
        {"name": str(row["name"]), "plays": int(row["plays"])}
        for row in connection.execute(
            """
            WITH RECURSIVE artist_parts(artist, rest) AS (
                SELECT
                    '',
                    COALESCE(
                        NULLIF(
                            TRIM(json_extract(record_json, '$.artists')),
                            ''
                        ),
                        'Unknown artist'
                    ) || ','
                FROM archive_records
                WHERE dataset = 'recently_played'
                UNION ALL
                SELECT
                    TRIM(SUBSTR(rest, 1, INSTR(rest, ',') - 1)),
                    LTRIM(SUBSTR(rest, INSTR(rest, ',') + 1))
                FROM artist_parts
                WHERE rest <> ''
            )
            SELECT MIN(artist) AS name, COUNT(*) AS plays
            FROM artist_parts
            WHERE artist <> ''
            GROUP BY casefold(artist)
            ORDER BY plays DESC, name COLLATE NOCASE ASC
            LIMIT 10
            """
        )
    ]
    hour_counts = {
        str(row["bucket"]): int(row["plays"])
        for row in connection.execute(
            """
            SELECT
                strftime(
                    '%H:00',
                    json_extract(record_json, '$.played_at'),
                    'localtime'
                ) AS bucket,
                COUNT(*) AS plays
            FROM archive_records
            WHERE dataset = 'recently_played'
              AND bucket IS NOT NULL
            GROUP BY bucket
            ORDER BY bucket
            """
        )
    }
    weekday_numbers = {
        int(row["bucket"]): int(row["plays"])
        for row in connection.execute(
            """
            SELECT
                CAST(
                    strftime(
                        '%w',
                        json_extract(record_json, '$.played_at'),
                        'localtime'
                    ) AS INTEGER
                ) AS bucket,
                COUNT(*) AS plays
            FROM archive_records
            WHERE dataset = 'recently_played'
              AND json_extract(record_json, '$.played_at') IS NOT NULL
            GROUP BY bucket
            """
        )
    }
    weekday_counts = {
        weekday: weekday_numbers.get((index + 1) % 7, 0) for index, weekday in enumerate(WEEKDAYS)
    }
    return {
        "total_plays": int(statistics["total_plays"]),
        "unique_tracks": int(statistics["unique_tracks"]),
        "first_played_at": (
            str(statistics["first_played_at"])
            if statistics["first_played_at"] is not None
            else None
        ),
        "latest_played_at": (
            str(statistics["latest_played_at"])
            if statistics["latest_played_at"] is not None
            else None
        ),
        "total_duration_ms": int(statistics["total_duration_ms"]),
        "top_tracks": top_tracks,
        "top_artists": top_artists,
        "plays_by_hour": hour_counts,
        "plays_by_weekday": weekday_counts,
    }


def bounded_dataset_changes(
    connection: sqlite3.Connection,
    *,
    run_id: str,
    previous_run_id: str | None,
    dataset: str,
    limit: int,
    append_only: bool,
    ranked: bool,
) -> DatasetChanges:
    """Return complete counts and bounded details for one dataset comparison."""
    detail_limit = max(1, min(limit, 200))
    added_count, added_rows = _change_rows(
        connection,
        "added",
        run_id,
        previous_run_id,
        dataset,
        detail_limit,
        append_only=append_only,
    )
    removed_count, removed_rows = _change_rows(
        connection,
        "removed",
        run_id,
        previous_run_id,
        dataset,
        detail_limit,
        append_only=append_only,
    )
    updated_count, updated_rows = _change_rows(
        connection,
        "updated",
        run_id,
        previous_run_id,
        dataset,
        detail_limit,
        append_only=append_only,
    )
    ranking_count, ranking_rows = (
        _ranking_rows(
            connection,
            run_id,
            previous_run_id,
            dataset,
            detail_limit,
        )
        if ranked
        else (0, ())
    )
    return DatasetChanges(
        dataset=dataset,
        previous_run_id=previous_run_id,
        added_count=added_count,
        removed_count=removed_count,
        updated_count=updated_count,
        ranking_change_count=ranking_count,
        added=tuple(_load_record(str(row["current_json"])) for row in added_rows),
        removed=tuple(_load_record(str(row["previous_json"])) for row in removed_rows),
        updated=tuple(
            {
                "before": _load_record(str(row["previous_json"])),
                "after": _load_record(str(row["current_json"])),
            }
            for row in updated_rows
        ),
        ranking_changes=tuple(
            RankingChange(
                item_id=str(row["item_id"]) if row["item_id"] is not None else None,
                name=str(row["name"]) if row["name"] is not None else None,
                before=_optional_int(row["before_rank"]),
                after=_optional_int(row["after_rank"]),
            )
            for row in ranking_rows
        ),
    )


def _change_rows(
    connection: sqlite3.Connection,
    kind: ChangeKind,
    run_id: str,
    previous_run_id: str | None,
    dataset: str,
    limit: int,
    *,
    append_only: bool,
) -> tuple[int, tuple[sqlite3.Row, ...]]:
    """Return a complete diff count and bounded JSON rows."""
    query = _change_query(kind, append_only=append_only)
    if append_only or kind == "removed":
        parameters = (run_id, dataset, previous_run_id or "", dataset)
    else:
        parameters = (previous_run_id or "", dataset, run_id, dataset)
    count_row = connection.execute(
        f"SELECT COUNT(*) AS changes FROM ({query})",  # noqa: S608
        parameters,
    ).fetchone()
    assert count_row is not None
    rows = connection.execute(
        f"{query} ORDER BY 1 LIMIT ?",  # noqa: S608
        (*parameters, limit),
    )
    return int(count_row["changes"]), tuple(rows)


def _change_query(kind: ChangeKind, *, append_only: bool) -> str:
    """Return one trusted static snapshot-diff query."""
    if append_only:
        if kind == "added":
            return """
                SELECT
                    current_records.record_key,
                    current_records.record_json AS current_json,
                    NULL AS previous_json
                FROM run_records AS current_records
                WHERE current_records.run_id = ?
                  AND current_records.dataset = ?
                  AND ? IS NOT NULL
                  AND ? IS NOT NULL
            """
        return """
            SELECT
                current_records.record_key,
                current_records.record_json AS current_json,
                current_records.record_json AS previous_json
            FROM run_records AS current_records
            WHERE 0
              AND ? IS NOT NULL
              AND ? IS NOT NULL
              AND ? IS NOT NULL
              AND ? IS NOT NULL
        """
    if kind == "added":
        return """
            SELECT
                current_records.record_key,
                current_records.record_json AS current_json,
                previous_records.record_json AS previous_json
            FROM run_records AS current_records
            LEFT JOIN run_records AS previous_records
              ON previous_records.run_id = ?
             AND previous_records.dataset = ?
             AND previous_records.record_key = current_records.record_key
            WHERE current_records.run_id = ?
              AND current_records.dataset = ?
              AND previous_records.record_key IS NULL
        """
    if kind == "removed":
        return """
            SELECT
                previous_records.record_key,
                current_records.record_json AS current_json,
                previous_records.record_json AS previous_json
            FROM run_records AS previous_records
            LEFT JOIN run_records AS current_records
              ON current_records.run_id = ?
             AND current_records.dataset = ?
             AND current_records.record_key = previous_records.record_key
            WHERE previous_records.run_id = ?
              AND previous_records.dataset = ?
              AND current_records.record_key IS NULL
        """
    return """
        SELECT
            current_records.record_key,
            current_records.record_json AS current_json,
            previous_records.record_json AS previous_json
        FROM run_records AS current_records
        JOIN run_records AS previous_records
          ON previous_records.run_id = ?
         AND previous_records.dataset = ?
         AND previous_records.record_key = current_records.record_key
        WHERE current_records.run_id = ?
          AND current_records.dataset = ?
          AND current_records.record_json <> previous_records.record_json
    """


def _ranking_rows(
    connection: sqlite3.Connection,
    run_id: str,
    previous_run_id: str | None,
    dataset: str,
    limit: int,
) -> tuple[int, tuple[sqlite3.Row, ...]]:
    """Return complete rank-movement count and bounded details."""
    query = """
        SELECT
            current_records.record_key,
            json_extract(current_records.record_json, '$.id') AS item_id,
            json_extract(current_records.record_json, '$.name') AS name,
            json_extract(previous_records.record_json, '$.rank') AS before_rank,
            json_extract(current_records.record_json, '$.rank') AS after_rank
        FROM run_records AS current_records
        JOIN run_records AS previous_records
          ON previous_records.run_id = ?
         AND previous_records.dataset = ?
         AND previous_records.record_key = current_records.record_key
        WHERE current_records.run_id = ?
          AND current_records.dataset = ?
          AND json_extract(current_records.record_json, '$.rank')
              IS NOT json_extract(previous_records.record_json, '$.rank')
    """
    parameters = (previous_run_id or "", dataset, run_id, dataset)
    count_row = connection.execute(
        f"SELECT COUNT(*) AS changes FROM ({query})",  # noqa: S608
        parameters,
    ).fetchone()
    assert count_row is not None
    rows = connection.execute(
        f"{query} ORDER BY 1 LIMIT ?",  # noqa: S608
        (*parameters, limit),
    )
    return int(count_row["changes"]), tuple(rows)


def _load_record(value: str) -> dict[str, Any]:
    """Load one trusted record JSON object."""
    parsed: object = json.loads(value)
    if not isinstance(parsed, dict):
        raise ValueError("Archive record is not a JSON object.")
    return cast(dict[str, Any], parsed)


def _optional_int(value: object) -> int | None:
    """Return an integer only for SQLite numeric values."""
    return int(value) if isinstance(value, int) else None
