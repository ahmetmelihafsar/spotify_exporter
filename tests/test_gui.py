from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt

from spotify_exporter.auth import SpotifySetup, SpotifySetupError
from spotify_exporter.core import ExportRequest
from spotify_exporter.gui import ExportWorker, SpotifyExporterGUI


# Need this fixture to test PySide6 apps
@pytest.fixture
def app(qtbot, monkeypatch, tmp_path):
    monkeypatch.delenv("SPOTIPY_CLIENT_ID", raising=False)
    monkeypatch.setattr(
        "spotify_exporter.auth.spotify_config_path",
        lambda: tmp_path / "settings.env",
    )
    main_window = SpotifyExporterGUI()
    qtbot.addWidget(main_window)
    return main_window


def test_gui_defaults(app):
    assert app.data_combo.currentText() == "Liked songs"
    assert app.data_combo.currentData() == "liked_songs"
    assert app.format_combo.currentText() == "CSV"
    assert app.format_combo.currentData() == "csv"
    assert app.time_range_combo.currentText() == "Last 6 months"
    assert app.time_range_combo.currentData() == "medium_term"
    assert app.out_dir_input.text() == "exports"
    assert app.output_mode_combo.currentText() == "New timestamped folder"
    assert app.output_mode_combo.currentData() == "timestamped"
    assert app.archive_path_input.text() == ""
    assert not app.cancel_btn.isEnabled()
    assert "Client Secret" in app.setup_note.text()
    assert app.dashboard_btn.text() == "Open Spotify Dashboard"
    assert app.client_id_input.accessibleName() == "Spotify Client ID"
    assert app.data_combo.accessibleName() == "Data Type"
    assert app.format_combo.accessibleName() == "Export Format"
    assert app.log_output.accessibleName() == "Activity Log"


def test_gui_keyboard_focus_reaches_export_combos(app, qtbot):
    app.show()
    app.client_id_input.setFocus()

    expected_focus_order = [
        app.save_setup_btn,
        app.dashboard_btn,
        app.check_setup_btn,
        app.clear_login_btn,
        app.data_combo,
        app.format_combo,
        app.time_range_combo,
        app.out_dir_input,
        app.output_mode_combo,
        app.archive_path_input,
        app.export_btn,
    ]
    for expected_widget in expected_focus_order:
        qtbot.keyClick(app, Qt.Key.Key_Tab)
        assert app.focusWidget() is expected_widget, (
            f"expected {expected_widget.objectName()} {expected_widget!r}, "
            f"got {app.focusWidget()!r}"
        )


@patch("spotify_exporter.gui.save_spotify_client_id")
@patch("spotify_exporter.gui.inspect_spotify_setup")
def test_gui_can_save_and_check_client_id(mock_inspect, mock_save, app, tmp_path):
    mock_save.return_value = tmp_path / "settings.env"
    mock_inspect.return_value = SpotifySetup(
        client_id="client-id",
        redirect_uri="http://127.0.0.1:8080/callback",
        callback_port=8080,
        cache_path=tmp_path / "token.json",
    )
    app.client_id_input.setText("client-id")

    app.save_and_check_setup()

    mock_save.assert_called_once_with("client-id")
    assert app.setup_status.text() == "Ready to export"
    assert "Saved local Spotify setup" in app.log_output.toPlainText()


@patch("spotify_exporter.gui.inspect_spotify_setup")
def test_gui_setup_check_reports_actionable_failure(mock_inspect, app):
    mock_inspect.side_effect = SpotifySetupError("Use the loopback callback")

    app.check_setup()

    assert "Setup needs attention" in app.log_output.toPlainText()
    assert "Use the loopback callback" in app.log_output.toPlainText()
    assert app.setup_status.text() == "Setup needs attention"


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
    assert app.setup_status.text() == "Ready to export"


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
