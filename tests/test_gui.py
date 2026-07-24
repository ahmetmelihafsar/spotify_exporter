from unittest.mock import patch

import pytest

from spotify_exporter.core import ExportRequest
from spotify_exporter.gui import ExportWorker, SpotifyExporterGUI


# Need this fixture to test PySide6 apps
@pytest.fixture
def app(qtbot):
    main_window = SpotifyExporterGUI()
    qtbot.addWidget(main_window)
    return main_window


def test_gui_defaults(app):
    assert app.data_combo.currentText() == "liked_songs"
    assert app.format_combo.currentText() == "csv"
    assert app.time_range_combo.currentText() == "medium_term"
    assert app.out_dir_input.text() == "exports"


@patch("spotify_exporter.gui.SpotifyExporterCore.execute_export")
def test_gui_worker(mock_execute, qtbot, app):
    mock_execute.return_value = ["Test completed!"]

    req = ExportRequest(data_type="all", format="json")
    worker = ExportWorker(req, app.core)

    # We use QSignalSpy to wait for the worker to finish
    with qtbot.waitSignal(worker.finished_signal, timeout=1000):
        worker.start()

    mock_execute.assert_called_once()
