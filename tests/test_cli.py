import sys
from unittest.mock import patch

import pytest

from spotify_exporter.auth import SpotifySetup, SpotifySetupError
from spotify_exporter.cli import main as cli_main
from spotify_exporter.core import SpotifyAuthenticationError


def test_cli_help(capsys):
    with patch.object(sys, "argv", ["spotify-cli", "--help"]):
        with pytest.raises(SystemExit) as e:
            cli_main()
        assert e.value.code == 0

    captured = capsys.readouterr()
    assert "Spotify Data Exporter CLI" in captured.out


@patch("spotify_exporter.cli.SpotifyExporterCore.execute_export")
def test_cli_export(mock_execute, caplog):
    # Mocking the core execute so we don't actually hit Spotify API or disk
    mock_execute.return_value = ["Export completed successfully!"]

    test_args = [
        "spotify-cli",
        "--data",
        "top_artists",
        "--format",
        "both",
        "--output-mode",
        "fail",
        "--archive",
        "/tmp/test-spotify-archive.sqlite3",
    ]
    with patch.object(sys, "argv", test_args):
        cli_main()

    # Check that core logic was called with correct arguments
    mock_execute.assert_called_once()
    called_req = mock_execute.call_args[0][0]
    assert called_req.data_type == "top_artists"
    assert called_req.format == "both"
    assert called_req.output_mode == "fail"
    assert called_req.archive_path == "/tmp/test-spotify-archive.sqlite3"


@patch("spotify_exporter.cli.SpotifyExporterCore.execute_export")
def test_cli_auth_failure_returns_nonzero_exit(mock_execute):
    mock_execute.side_effect = SpotifyAuthenticationError("Authentication failed")

    with patch.object(sys, "argv", ["spotify-cli", "--data", "liked_songs"]):
        with pytest.raises(SystemExit) as exc_info:
            cli_main()

    assert exc_info.value.code == 1


@patch("spotify_exporter.cli.inspect_spotify_setup")
def test_cli_setup_check_does_not_start_an_export(mock_inspect, tmp_path):
    mock_inspect.return_value = SpotifySetup(
        client_id="client-id",
        redirect_uri="http://127.0.0.1:8080/callback",
        callback_port=8080,
        cache_path=tmp_path / "spotify-token.json",
    )

    with (
        patch.object(sys, "argv", ["spotify-cli", "--check-setup"]),
        patch("spotify_exporter.cli.SpotifyExporterCore.execute_export") as mock_export,
    ):
        cli_main()

    mock_inspect.assert_called_once_with()
    mock_export.assert_not_called()


@patch("spotify_exporter.cli.inspect_spotify_setup")
def test_cli_setup_check_returns_nonzero_for_invalid_config(mock_inspect):
    mock_inspect.side_effect = SpotifySetupError("Use a loopback redirect")

    with (
        patch.object(sys, "argv", ["spotify-cli", "--check-setup"]),
        pytest.raises(SystemExit) as exc_info,
    ):
        cli_main()

    assert exc_info.value.code == 1


@patch("spotify_exporter.cli.get_spotify_setup_steps")
def test_cli_setup_guide_does_not_require_export_arguments(mock_steps):
    mock_steps.return_value = ("Create an app.", "Configure the callback.")

    with (
        patch.object(sys, "argv", ["spotify-cli", "--setup-guide"]),
        patch("spotify_exporter.cli.SpotifyExporterCore.execute_export") as mock_export,
    ):
        cli_main()

    mock_steps.assert_called_once_with()
    mock_export.assert_not_called()


@patch("spotify_exporter.cli.clear_token_cache")
def test_cli_logout_does_not_require_export_arguments(mock_clear):
    mock_clear.return_value = None

    with (
        patch.object(sys, "argv", ["spotify-cli", "--logout"]),
        patch("spotify_exporter.cli.SpotifyExporterCore.execute_export") as mock_export,
    ):
        cli_main()

    mock_clear.assert_called_once_with()
    mock_export.assert_not_called()
