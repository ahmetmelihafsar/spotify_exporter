import sys
from unittest.mock import patch

import pytest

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

    test_args = ["spotify-cli", "--data", "top_artists", "--format", "both"]
    with patch.object(sys, "argv", test_args):
        cli_main()

    # Check that core logic was called with correct arguments
    mock_execute.assert_called_once()
    called_req = mock_execute.call_args[0][0]
    assert called_req.data_type == "top_artists"
    assert called_req.format == "both"


@patch("spotify_exporter.cli.SpotifyExporterCore.execute_export")
def test_cli_auth_failure_returns_nonzero_exit(mock_execute):
    mock_execute.side_effect = SpotifyAuthenticationError("Authentication failed")

    with patch.object(sys, "argv", ["spotify-cli", "--data", "liked_songs"]):
        with pytest.raises(SystemExit) as exc_info:
            cli_main()

    assert exc_info.value.code == 1
