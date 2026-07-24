import json
from unittest.mock import MagicMock, patch

import pytest

from spotify_exporter.auth import SpotifySetupError
from spotify_exporter.core import (
    ExportRequest,
    SpotifyAuthenticationError,
    SpotifyExporterCore,
)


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


@patch("spotify_exporter.core.fetch_playlist_tracks")
@patch("spotify_exporter.core.fetch_playlists")
def test_playlist_export_writes_metadata_and_tracks(
    mock_fetch_playlists,
    mock_fetch_playlist_tracks,
    tmp_path,
) -> None:
    playlists = [{"id": "playlist-1", "name": "Road Trip"}]
    tracks = [{"playlist_id": "playlist-1", "track_id": "track-1"}]
    mock_fetch_playlists.return_value = playlists
    mock_fetch_playlist_tracks.return_value = tracks
    core = SpotifyExporterCore()
    core.sp = MagicMock()

    messages = core.execute_export(
        ExportRequest(data_type="playlists", format="json", out_dir=str(tmp_path))
    )

    assert json.loads((tmp_path / "playlists.json").read_text()) == playlists
    assert json.loads((tmp_path / "playlist_tracks.json").read_text()) == tracks
    assert "Export completed successfully!" in messages
    mock_fetch_playlist_tracks.assert_called_once_with(core.sp, playlists)


@patch("spotify_exporter.core.fetch_playlists", side_effect=RuntimeError("Spotify unavailable"))
@patch("spotify_exporter.core.fetch_liked_songs", return_value=[{"id": "track-1"}])
def test_all_export_persists_completed_datasets_before_later_failure(
    mock_fetch_liked_songs,
    mock_fetch_playlists,
    tmp_path,
) -> None:
    core = SpotifyExporterCore()
    core.sp = MagicMock()

    with pytest.raises(RuntimeError, match="Spotify unavailable"):
        core.execute_export(ExportRequest(data_type="all", format="json", out_dir=str(tmp_path)))

    assert json.loads((tmp_path / "liked_songs.json").read_text()) == [{"id": "track-1"}]
    mock_fetch_liked_songs.assert_called_once_with(core.sp)
    mock_fetch_playlists.assert_called_once_with(core.sp)


@patch("spotify_exporter.core.fetch_liked_songs", return_value=[])
def test_empty_dataset_is_reported_without_creating_a_file(mock_fetch, tmp_path) -> None:
    core = SpotifyExporterCore()
    core.sp = MagicMock()

    messages = core.execute_export(
        ExportRequest(data_type="liked_songs", format="both", out_dir=str(tmp_path))
    )

    assert messages == [
        "No data returned for liked_songs, skipping.",
        "Export completed successfully!",
    ]
    assert list(tmp_path.iterdir()) == []
    mock_fetch.assert_called_once_with(core.sp)
