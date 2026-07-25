import json
from pathlib import Path

from spotify_exporter.archive import ArchiveStore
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
        [{"id": "one", "name": "Updated"}, {"id": "new", "name": "New"}],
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
    assert search_results[0]["record"]["name"] == "Updated"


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
