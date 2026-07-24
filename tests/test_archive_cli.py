import sys
from unittest.mock import patch

import pytest

from spotify_exporter.archive_cli import main


@patch("spotify_exporter.archive_cli._read_summary")
@patch("spotify_exporter.archive_cli._log_json")
def test_archive_cli_summary(mock_log_json, mock_summary, tmp_path) -> None:
    summary = {"dataset_counts": {"liked_songs": 1}}
    mock_summary.return_value = summary

    with patch.object(
        sys,
        "argv",
        ["spotify-archive", "summary", "--archive", str(tmp_path / "archive.sqlite3")],
    ):
        main()

    mock_summary.assert_called_once_with(tmp_path / "archive.sqlite3")
    mock_log_json.assert_called_once_with(summary)


def test_archive_cli_delete_requires_explicit_confirmation(tmp_path) -> None:
    with (
        patch.object(
            sys,
            "argv",
            ["spotify-archive", "delete", "--archive", str(tmp_path / "archive.sqlite3")],
        ),
        pytest.raises(SystemExit) as exc_info,
    ):
        main()

    assert exc_info.value.code == 2
