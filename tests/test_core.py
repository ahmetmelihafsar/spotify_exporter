import json
import sqlite3
from unittest.mock import MagicMock, patch

import pytest

from spotify_exporter.auth import SpotifySetupError
from spotify_exporter.core import (
    ExportRequest,
    SpotifyAuthenticationError,
    SpotifyExporterCore,
)
from spotify_exporter.progress import CancellationToken, ExportCancelled, ExportProgress


@patch(
    "spotify_exporter.core.get_spotify_client",
    side_effect=SpotifySetupError("Use the automatic loopback callback."),
)
def test_setup_error_is_preserved_for_interfaces(mock_get_client) -> None:
    core = SpotifyExporterCore()

    with pytest.raises(SpotifyAuthenticationError, match="automatic loopback"):
        core.authenticate()

    assert not core.is_authenticated()
    mock_get_client.assert_called_once_with()


@patch("spotify_exporter.core.iter_playlist_tracks")
@patch("spotify_exporter.core.fetch_playlists")
def test_playlist_export_writes_metadata_and_tracks(
    mock_fetch_playlists,
    mock_fetch_playlist_tracks,
    tmp_path,
) -> None:
    playlists = [{"id": "playlist-1", "name": "Road Trip"}]
    tracks = [{"playlist_id": "playlist-1", "track_id": "track-1"}]
    mock_fetch_playlists.return_value = playlists
    mock_fetch_playlist_tracks.return_value = iter(tracks)
    core = SpotifyExporterCore()
    core.sp = MagicMock()

    messages = core.execute_export(
        ExportRequest(
            data_type="playlists",
            format="json",
            out_dir=str(tmp_path),
            output_mode="overwrite",
        )
    )

    assert json.loads((tmp_path / "playlists.json").read_text()) == playlists
    assert json.loads((tmp_path / "playlist_tracks.json").read_text()) == tracks
    assert "Export completed successfully!" in messages
    call = mock_fetch_playlist_tracks.call_args
    assert call.args == (core.sp, playlists)
    assert call.kwargs["progress_callback"] is None
    assert call.kwargs["cancellation_token"] is core.cancellation_token


@patch("spotify_exporter.core.fetch_top_items", return_value=[])
@patch("spotify_exporter.core.fetch_saved_audiobooks", return_value=[])
@patch("spotify_exporter.core.fetch_saved_episodes", return_value=[])
@patch("spotify_exporter.core.fetch_saved_shows", return_value=[])
@patch("spotify_exporter.core.fetch_followed_artists", return_value=[])
@patch("spotify_exporter.core.fetch_saved_albums", return_value=[])
@patch("spotify_exporter.core.fetch_recently_played", return_value=[])
@patch("spotify_exporter.core.fetch_playlists", side_effect=RuntimeError("Spotify unavailable"))
@patch("spotify_exporter.core.fetch_liked_songs", return_value=[{"id": "track-1"}])
def test_all_export_continues_after_a_dataset_failure(
    mock_fetch_liked_songs,
    mock_fetch_playlists,
    mock_fetch_recently_played,
    mock_fetch_saved_albums,
    mock_fetch_followed_artists,
    mock_fetch_saved_shows,
    mock_fetch_saved_episodes,
    mock_fetch_saved_audiobooks,
    mock_fetch_top_items,
    tmp_path,
) -> None:
    core = SpotifyExporterCore()
    core.sp = MagicMock()

    messages = core.execute_export(
        ExportRequest(
            data_type="all",
            format="json",
            out_dir=str(tmp_path),
            output_mode="overwrite",
        )
    )

    assert json.loads((tmp_path / "liked_songs.json").read_text()) == [{"id": "track-1"}]
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["status"] == "partial"
    assert "playlists failed" in manifest["errors"][0]
    assert "completed with errors" in messages[-1]
    mock_fetch_liked_songs.assert_called_once_with(
        core.sp,
        cancellation_token=core.cancellation_token,
    )
    mock_fetch_playlists.assert_called_once_with(
        core.sp,
        cancellation_token=core.cancellation_token,
    )
    assert mock_fetch_top_items.call_count == 2
    mock_fetch_recently_played.assert_called_once_with(
        core.sp,
        after_ms=None,
        cancellation_token=core.cancellation_token,
    )
    for fetch_mock in (
        mock_fetch_saved_albums,
        mock_fetch_followed_artists,
        mock_fetch_saved_shows,
        mock_fetch_saved_episodes,
        mock_fetch_saved_audiobooks,
    ):
        fetch_mock.assert_called_once_with(
            core.sp,
            cancellation_token=core.cancellation_token,
        )


@patch("spotify_exporter.core.fetch_liked_songs", return_value=[])
def test_empty_dataset_is_reported_without_creating_a_file(mock_fetch, tmp_path) -> None:
    core = SpotifyExporterCore()
    core.sp = MagicMock()

    messages = core.execute_export(
        ExportRequest(
            data_type="liked_songs",
            format="both",
            out_dir=str(tmp_path),
            output_mode="overwrite",
        )
    )

    assert messages == [
        f"Export directory: {tmp_path}",
        "No data returned for liked_songs, skipping.",
        f"Manifest written to {tmp_path / 'manifest.json'}",
        "Export completed successfully!",
    ]
    assert [path.name for path in tmp_path.iterdir()] == ["manifest.json"]
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["datasets"]["liked_songs"]["records"] == 0
    assert manifest["schema_version"] == 2
    mock_fetch.assert_called_once_with(
        core.sp,
        cancellation_token=core.cancellation_token,
    )


@patch(
    "spotify_exporter.core.fetch_recently_played",
    return_value=[{"played_at": "2026-07-25T10:00:00Z", "track_id": "track-1"}],
)
def test_recently_played_is_available_as_a_standalone_export(mock_fetch, tmp_path) -> None:
    core = SpotifyExporterCore()
    core.sp = MagicMock()

    core.execute_export(
        ExportRequest(
            data_type="recently_played",
            format="json",
            out_dir=str(tmp_path),
            output_mode="overwrite",
        )
    )

    assert json.loads((tmp_path / "recently_played.json").read_text())[0]["track_id"] == "track-1"
    mock_fetch.assert_called_once_with(
        core.sp,
        after_ms=None,
        cancellation_token=core.cancellation_token,
    )


@patch("spotify_exporter.core.fetch_liked_songs", return_value=[{"id": "track-1"}])
def test_timestamped_output_preserves_previous_runs(mock_fetch, tmp_path) -> None:
    core = SpotifyExporterCore()
    core.sp = MagicMock()

    core.execute_export(
        ExportRequest(data_type="liked_songs", format="json", out_dir=str(tmp_path))
    )
    core.execute_export(
        ExportRequest(data_type="liked_songs", format="json", out_dir=str(tmp_path))
    )

    run_directories = sorted(path for path in tmp_path.iterdir() if path.is_dir())
    assert len(run_directories) == 2
    assert all((run_dir / "liked_songs.json").exists() for run_dir in run_directories)
    assert all((run_dir / "manifest.json").exists() for run_dir in run_directories)
    assert mock_fetch.call_count == 2


def test_cancelled_export_records_cancelled_manifest(tmp_path) -> None:
    token = CancellationToken()
    events: list[ExportProgress] = []
    core = SpotifyExporterCore(
        progress_callback=events.append,
        cancellation_token=token,
    )
    core.sp = MagicMock()
    token.cancel()

    with pytest.raises(ExportCancelled):
        core.execute_export(
            ExportRequest(
                data_type="liked_songs",
                format="json",
                out_dir=str(tmp_path),
                output_mode="overwrite",
            )
        )

    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["status"] == "cancelled"
    assert events[-1].stage == "cancelled"


@patch(
    "spotify_exporter.core.fetch_recently_played",
    side_effect=[
        [
            {
                "played_at": "2026-07-25T10:00:00Z",
                "track_id": "track-1",
                "context_uri": "",
            }
        ],
        [],
    ],
)
def test_sqlite_archive_drives_incremental_recent_play_fetch(mock_fetch, tmp_path) -> None:
    archive_path = tmp_path / "archive.sqlite3"
    request = ExportRequest(
        data_type="recently_played",
        format="json",
        out_dir=str(tmp_path / "exports"),
        output_mode="overwrite",
        archive_path=str(archive_path),
    )

    cancellation_tokens = []
    for _ in range(2):
        core = SpotifyExporterCore()
        core.sp = MagicMock()
        cancellation_tokens.append(core.cancellation_token)
        core.execute_export(request)

    assert mock_fetch.call_args_list[0].kwargs == {
        "after_ms": None,
        "cancellation_token": cancellation_tokens[0],
    }
    assert mock_fetch.call_args_list[1].kwargs == {
        "after_ms": 1784973600000,
        "cancellation_token": cancellation_tokens[1],
    }

    with sqlite3.connect(archive_path) as connection:
        runs = connection.execute(
            "SELECT status FROM export_runs ORDER BY started_at, rowid"
        ).fetchall()
        record_count = connection.execute("SELECT COUNT(*) FROM archive_records").fetchone()

    assert runs == [("completed",), ("completed",)]
    assert record_count == (1,)
    assert (tmp_path / "exports" / "insights.json").is_file()
    assert (tmp_path / "exports" / "changes.json").is_file()
    assert (tmp_path / "exports" / "insights.html").is_file()
    manifest = json.loads((tmp_path / "exports" / "manifest.json").read_text())
    assert len(manifest["reports"]) == 3


def test_interrupted_all_export_resumes_only_incomplete_datasets(tmp_path) -> None:
    output_directory = tmp_path / "resumable"
    initial_request = ExportRequest(
        data_type="all",
        format="json",
        out_dir=str(output_directory),
        output_mode="overwrite",
    )
    resumed_request = ExportRequest(
        data_type="all",
        format="json",
        out_dir=str(output_directory),
        output_mode="resume",
    )

    with (
        patch("spotify_exporter.core.fetch_liked_songs", return_value=[{"id": "track-1"}]),
        patch(
            "spotify_exporter.core.fetch_playlists",
            side_effect=RuntimeError("temporary failure"),
        ),
        patch("spotify_exporter.core.fetch_top_items", return_value=[]),
        patch("spotify_exporter.core.fetch_recently_played", return_value=[]),
        patch("spotify_exporter.core.fetch_saved_albums", return_value=[]),
        patch("spotify_exporter.core.fetch_followed_artists", return_value=[]),
        patch("spotify_exporter.core.fetch_saved_shows", return_value=[]),
        patch("spotify_exporter.core.fetch_saved_episodes", return_value=[]),
        patch("spotify_exporter.core.fetch_saved_audiobooks", return_value=[]),
    ):
        initial_core = SpotifyExporterCore()
        initial_core.sp = MagicMock()
        initial_core.execute_export(initial_request)

    with (
        patch("spotify_exporter.core.fetch_liked_songs") as mock_liked,
        patch("spotify_exporter.core.fetch_playlists", return_value=[]) as mock_playlists,
        patch("spotify_exporter.core.fetch_top_items") as mock_top,
        patch("spotify_exporter.core.fetch_recently_played") as mock_recent,
        patch("spotify_exporter.core.fetch_saved_albums") as mock_albums,
        patch("spotify_exporter.core.fetch_followed_artists") as mock_artists,
        patch("spotify_exporter.core.fetch_saved_shows") as mock_shows,
        patch("spotify_exporter.core.fetch_saved_episodes") as mock_episodes,
        patch("spotify_exporter.core.fetch_saved_audiobooks") as mock_audiobooks,
    ):
        resumed_core = SpotifyExporterCore()
        resumed_core.sp = MagicMock()
        messages = resumed_core.execute_export(resumed_request)

    mock_liked.assert_not_called()
    mock_playlists.assert_called_once()
    for restored_fetch in (
        mock_top,
        mock_recent,
        mock_albums,
        mock_artists,
        mock_shows,
        mock_episodes,
        mock_audiobooks,
    ):
        restored_fetch.assert_not_called()
    assert any("Resumed completed dataset liked_songs" in message for message in messages)
    manifest = json.loads((output_directory / "manifest.json").read_text())
    assert manifest["status"] == "completed"
    assert manifest["resumed_from"] is not None
