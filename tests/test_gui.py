from unittest.mock import patch

import pytest

from spotify_exporter.auth import SpotifySetup, SpotifySetupError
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
    assert app.output_mode_combo.currentText() == "timestamped"
    assert app.archive_path_input.text() == ""
    assert not app.cancel_btn.isEnabled()
    assert "Spotify Premium" in app.setup_note.text()
    assert app.dashboard_btn.text() == "Open Spotify Dashboard"


@patch("spotify_exporter.gui.inspect_spotify_setup")
def test_gui_setup_check_reports_actionable_failure(mock_inspect, app):
    mock_inspect.side_effect = SpotifySetupError("Use the loopback callback")

    app.check_setup()

    assert "Setup needs attention" in app.log_output.toPlainText()
    assert "Use the loopback callback" in app.log_output.toPlainText()


@patch("spotify_exporter.gui.inspect_spotify_setup")
def test_gui_setup_check_reports_ready_configuration(mock_inspect, app, tmp_path):
    mock_inspect.return_value = SpotifySetup(
        client_id="client-id",
        redirect_uri="http://127.0.0.1:8080/callback",
        callback_port=8080,
        cache_path=tmp_path / "token.json",
    )

    app.check_setup()

    assert "Spotify setup is ready" in app.log_output.toPlainText()
    assert "127.0.0.1:8080/callback" in app.log_output.toPlainText()


@patch("spotify_exporter.gui.SpotifyExporterCore.execute_export")
def test_gui_worker(mock_execute, qtbot, app):
    mock_execute.return_value = ["Test completed!"]

    req = ExportRequest(data_type="all", format="json")
    worker = ExportWorker(req, app.core)

    # We use QSignalSpy to wait for the worker to finish
    with qtbot.waitSignal(worker.finished_signal, timeout=1000):
        worker.start()

    mock_execute.assert_called_once()


def test_gui_worker_can_request_cancellation(app):
    worker = ExportWorker(ExportRequest(data_type="all", format="json"), app.core)

    worker.cancel_export()

    assert worker.cancellation_token.is_cancelled
