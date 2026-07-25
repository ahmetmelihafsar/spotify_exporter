import json
import sqlite3
from pathlib import Path

import pytest

from spotify_exporter.archive import ArchiveSchemaError, ArchiveStore
from spotify_exporter.core import SpotifyExporterCore
from spotify_exporter.insights import ArchiveInsights, generate_archive_reports


def _capture(
    archive: ArchiveStore,
    run_id: str,
    dataset: str,
    records: list[dict[str, object]],
) -> None:
    list(archive.capture_dataset(run_id, dataset, records))


def test_insights_compare_snapshots_and_treat_recent_plays_as_append_only(tmp_path) -> None:
    archive_path = tmp_path / "archive.sqlite3"
    archive = ArchiveStore(archive_path)
    first_run = archive.begin_run({}, "exports/first")
    _capture(
        archive,
        first_run,
        "liked_songs",
        [{"id": "one", "name": "Original"}, {"id": "removed", "name": "Removed"}],
    )
    _capture(
        archive,
        first_run,
        "top_tracks_medium_term",
        [{"id": "one", "name": "First", "rank": 1}],
    )
    _capture(
        archive,
        first_run,
        "recently_played",
        [
            {
                "played_at": "2026-07-25T10:00:00Z",
                "track_id": "one",
                "track_name": "First",
                "artists": "Artist",
                "duration_ms": 3_600_000,
                "context_uri": "",
            }
        ],
    )
    archive.finish_run(first_run, "completed")

    second_run = archive.begin_run({}, "exports/second")
    _capture(
        archive,
        second_run,
        "liked_songs",
        [
            {
                "id": "one",
                "name": "Updated",
                "url": "https://open.spotify.com/track/one",
            },
            {"id": "new", "name": "New"},
        ],
    )
    _capture(
        archive,
        second_run,
        "top_tracks_medium_term",
        [{"id": "one", "name": "First", "rank": 2}],
    )
    _capture(
        archive,
        second_run,
        "recently_played",
        [
            {
                "played_at": "2026-07-25T11:00:00Z",
                "track_id": "one",
                "track_name": "First",
                "artists": "Artist",
                "duration_ms": 3_600_000,
                "context_uri": "",
            }
        ],
    )
    archive.finish_run(second_run, "completed")
    archive.close()

    insights = ArchiveInsights(archive_path)
    comparison = insights.compare_run(
        second_run,
        ["liked_songs", "top_tracks_medium_term", "recently_played"],
    )
    summary = insights.summary()
    search_results = insights.search("updated", dataset="liked_songs")
    overview = insights.overview()
    record_page = insights.record_page(
        query="UPDATED",
        dataset="liked_songs",
        limit=1,
    )
    bounded_page = insights.record_page(limit=999, offset=-10)
    linked_tracks = insights.record_page(kind="track", link="available")
    playlists = insights.record_page(kind="playlist")
    run_page = insights.run_page(limit=1)
    typed_changes = insights.run_changes(second_run)
    insights.close()

    liked = comparison["datasets"]["liked_songs"]
    assert liked["added_count"] == 1
    assert liked["removed_count"] == 1
    assert liked["updated_count"] == 1
    ranking = comparison["datasets"]["top_tracks_medium_term"]["ranking_changes"]
    assert ranking == [{"id": "one", "name": "First", "before": 1, "after": 2}]
    recent = comparison["datasets"]["recently_played"]
    assert recent["added_count"] == 1
    assert recent["removed_count"] == 0
    assert summary["listening"]["total_plays"] == 2
    assert summary["listening"]["unique_tracks"] == 1
    assert summary["listening"]["repeat_ratio"] == 0.5
    assert summary["listening"]["estimated_listening_hours"] == 2.0
    assert summary["listening"]["first_played_at"] == "2026-07-25T10:00:00Z"
    assert summary["listening"]["latest_played_at"] == "2026-07-25T11:00:00Z"
    assert search_results[0]["record"]["name"] == "Updated"
    assert overview.listening.total_plays == 2
    assert overview.listening.first_played_at == "2026-07-25T10:00:00Z"
    assert overview.listening.latest_played_at == "2026-07-25T11:00:00Z"
    assert len(overview.listening.plays_by_hour) == 24
    assert [bucket.label for bucket in overview.listening.plays_by_weekday] == [
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday",
    ]
    assert record_page.total == 1
    assert record_page.items[0].record["name"] == "Updated"
    assert "liked_songs" in record_page.datasets
    assert bounded_page.limit == 200
    assert bounded_page.offset == 0
    assert linked_tracks.total == 1
    assert linked_tracks.items[0].record["name"] == "Updated"
    assert playlists.total == 0
    assert run_page.total == 2
    assert run_page.items[0].run_id == second_run
    assert run_page.has_next
    typed_liked = next(
        changes for changes in typed_changes.datasets if changes.dataset == "liked_songs"
    )
    assert len(typed_liked.added) == 1
    assert len(typed_liked.removed) == 1
    typed_ranking = next(
        changes for changes in typed_changes.datasets if changes.dataset == "top_tracks_medium_term"
    )
    assert typed_ranking.ranking_changes[0].before == 1
    assert typed_ranking.ranking_changes[0].after == 2

    core = SpotifyExporterCore()
    assert core.archive_overview(str(archive_path)).listening.total_plays == 2
    assert (
        core.archive_records(
            str(archive_path),
            query="updated",
            dataset="liked_songs",
        ).total
        == 1
    )
    assert core.archive_runs(str(archive_path), limit=1).items[0].run_id == second_run
    assert core.archive_run_changes(str(archive_path), second_run).run_id == second_run


def test_generate_archive_reports_writes_json_and_standalone_html(tmp_path) -> None:
    archive_path = tmp_path / "archive.sqlite3"
    archive = ArchiveStore(archive_path)
    run_id = archive.begin_run({}, "exports")
    _capture(archive, run_id, "liked_songs", [{"id": "one", "name": "<Track>"}])
    archive.finish_run(run_id, "completed")
    archive.close()
    output_directory = tmp_path / "reports"

    reports = generate_archive_reports(
        archive_path,
        output_directory,
        run_id,
        ["liked_songs"],
    )

    assert {Path(path).name for path in reports} == {
        "insights.json",
        "changes.json",
        "insights.html",
    }
    assert json.loads((output_directory / "changes.json").read_text())["run_id"] == run_id
    html = (output_directory / "insights.html").read_text()
    assert "<!doctype html>" in html
    assert "Spotify Exporter Insights" in html
    assert "not a complete multi-month listening history" not in html


def test_typed_changes_keep_complete_counts_but_bound_details(tmp_path) -> None:
    archive_path = tmp_path / "large.sqlite3"
    archive = ArchiveStore(archive_path)
    first_run = archive.begin_run({}, "exports/first")
    _capture(
        archive,
        first_run,
        "liked_songs",
        [{"id": f"old-{index}", "name": f"Old {index}"} for index in range(150)],
    )
    archive.finish_run(first_run, "completed")
    second_run = archive.begin_run({}, "exports/second")
    _capture(
        archive,
        second_run,
        "liked_songs",
        [{"id": f"new-{index}", "name": f"New {index}"} for index in range(150)],
    )
    archive.finish_run(second_run, "completed")
    archive.close()

    with ArchiveInsights(archive_path) as insights:
        changes = insights.run_changes(second_run, detail_limit=40)
        dataset = changes.datasets[0]
        assert dataset.added_count == 150
        assert dataset.removed_count == 150
        assert len(dataset.added) == 40
        assert len(dataset.removed) == 40
        assert insights.connection.execute("PRAGMA query_only").fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError):
            insights.connection.execute("DELETE FROM archive_records WHERE dataset = 'liked_songs'")


def test_insights_reject_foreign_sqlite_database(tmp_path) -> None:
    foreign_path = tmp_path / "foreign.sqlite3"
    with sqlite3.connect(foreign_path) as connection:
        connection.execute("CREATE TABLE unrelated (value TEXT)")

    with pytest.raises(ArchiveSchemaError, match="not a valid Spotify Exporter archive"):
        ArchiveInsights(foreign_path)


def test_insights_reject_unsupported_archive_schema(tmp_path) -> None:
    archive_path = tmp_path / "future.sqlite3"
    archive = ArchiveStore(archive_path)
    archive.close()
    with sqlite3.connect(archive_path) as connection:
        connection.execute("UPDATE archive_metadata SET value = '999' WHERE key = 'schema_version'")

    with pytest.raises(ArchiveSchemaError, match="schema version 999 is unsupported"):
        ArchiveInsights(archive_path)
