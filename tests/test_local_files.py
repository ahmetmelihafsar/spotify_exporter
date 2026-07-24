from unittest.mock import patch

import pytest

from spotify_exporter.local_files import open_local_directory


def test_open_local_directory_uses_a_file_uri(tmp_path) -> None:
    with patch("spotify_exporter.local_files.webbrowser.open") as mock_open:
        opened = open_local_directory(tmp_path)

    assert opened == tmp_path.resolve()
    mock_open.assert_called_once_with(tmp_path.resolve().as_uri())


def test_open_local_directory_rejects_missing_path(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        open_local_directory(tmp_path / "missing")
