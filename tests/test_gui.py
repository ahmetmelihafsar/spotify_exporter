import sqlite3
from contextlib import closing
from datetime import datetime
from unittest.mock import patch

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication, QWidget

from spotify_exporter.archive import ArchiveStore
from spotify_exporter.auth import SpotifySetup, SpotifySetupError
from spotify_exporter.core import ExportRequest
from spotify_exporter.gui import APP_STYLESHEET, ExportWorker, SpotifyExporterGUI


# Need this fixture to test PySide6 apps
@pytest.fixture
def app(qtbot, monkeypatch, tmp_path):
    monkeypatch.delenv("SPOTIPY_CLIENT_ID", raising=False)
    monkeypatch.setattr(
        "spotify_exporter.gui.default_archive_path",
        lambda: tmp_path / "default" / "spotify-archive.sqlite3",
    )
    monkeypatch.setattr(
        "spotify_exporter.auth.spotify_config_path",
        lambda: tmp_path / "settings.env",
    )
    qt_app = QApplication.instance()
    assert isinstance(qt_app, QApplication)
    previous_stylesheet = qt_app.styleSheet()
    qt_app.setStyle("Fusion")
    qt_app.setStyleSheet(APP_STYLESHEET)
    main_window = SpotifyExporterGUI()
    qtbot.addWidget(main_window)
    yield main_window
    qt_app.setStyleSheet(previous_stylesheet)


def _window_rect(widget: QWidget, window: SpotifyExporterGUI) -> QRect:
    return QRect(widget.mapTo(window, QPoint(0, 0)), widget.size())


def _assert_vertical_order(
    upper: QWidget,
    lower: QWidget,
    window: SpotifyExporterGUI,
) -> None:
    assert _window_rect(upper, window).bottom() < _window_rect(lower, window).top()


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
    assert app.archive_mode_combo.currentData() == "disabled"
    assert app.archive_path_input.text() == ""
    assert not app.archive_path_input.isVisible()
    assert not app.cancel_btn.isEnabled()
    assert "Client Secret" in app.setup_note.text()
    assert app.dashboard_btn.text() == "Open Spotify Dashboard"
    assert app.client_id_input.accessibleName() == "Spotify Client ID"
    assert app.data_combo.accessibleName() == "Data Type"
    assert app.format_combo.accessibleName() == "Export Format"
    assert app.archive_mode_combo.accessibleName() == "Local Insights"
    assert app.log_output.accessibleName() == "Activity Log"
    assert app.workspace_tabs.accessibleName() == "Application sections"
    assert app.workspace_tabs.count() == 2
    assert app.workspace_tabs.tabText(0) == "Export"
    assert app.workspace_tabs.tabText(1) == "Insights"
    assert app.workspace_tabs.currentWidget() is app.export_page


def test_gui_insights_empty_state_navigates_to_export(app, qtbot):
    app.show()
    app.workspace_tabs.setCurrentWidget(app.insights_workspace)

    assert app.insights_workspace.section_tabs.count() == 3
    assert app.insights_workspace.section_tabs.accessibleName() == "Insights sections"
    assert "Local Insights is off" in app.insights_workspace.archive_status.text()
    assert not app.insights_workspace.refresh_button.isEnabled()
    assert app.insights_workspace.go_to_export_button.isVisible()

    qtbot.mouseClick(
        app.insights_workspace.go_to_export_button,
        Qt.MouseButton.LeftButton,
    )

    assert app.workspace_tabs.currentWidget() is app.export_page


def test_gui_insights_recognizes_selected_local_archive(app, qtbot, tmp_path):
    archive_path = tmp_path / "private.sqlite3"
    archive = ArchiveStore(archive_path)
    archive.close()

    app.show()
    app.archive_mode_combo.setCurrentIndex(2)
    app.archive_path_input.setText(str(archive_path))
    app.workspace_tabs.setCurrentWidget(app.insights_workspace)
    qtbot.waitUntil(lambda: app.insights_workspace.overview_worker is None)

    assert "Archive ready" in app.insights_workspace.archive_status.text()
    assert str(archive_path) in app.insights_workspace.archive_status.text()
    assert app.insights_workspace.refresh_button.isEnabled()
    assert not app.insights_workspace.go_to_export_button.isVisible()


def test_gui_insights_loads_metrics_and_accessible_chart_values(app, qtbot, tmp_path):
    archive_path = tmp_path / "listening.sqlite3"
    archive = ArchiveStore(archive_path)
    run_id = archive.begin_run({}, "exports")
    list(
        archive.capture_dataset(
            run_id,
            "recently_played",
            [
                {
                    "played_at": "2026-07-20T09:15:00Z",
                    "track_id": "track-one",
                    "track_name": "First Track",
                    "artists": "First Artist",
                    "duration_ms": 3_600_000,
                },
                {
                    "played_at": "2026-07-21T18:30:00Z",
                    "track_id": "track-one",
                    "track_name": "First Track",
                    "artists": "First Artist",
                    "duration_ms": 1_800_000,
                },
            ],
        )
    )
    archive.finish_run(run_id, "completed")
    archive.close()

    app.show()
    app.archive_mode_combo.setCurrentIndex(2)
    app.archive_path_input.setText(str(archive_path))
    app.workspace_tabs.setCurrentWidget(app.insights_workspace)
    qtbot.waitUntil(lambda: app.insights_workspace.overview_worker is None)

    overview = app.insights_workspace.overview_page
    assert overview.total_plays.value_label.text() == "2"
    assert overview.unique_tracks.value_label.text() == "1"
    assert overview.listening_hours.value_label.text() == "1.50"
    assert overview.repeat_ratio.value_label.text() == "50%"
    first_play = datetime.fromisoformat("2026-07-20T09:15:00+00:00").astimezone()
    second_play = datetime.fromisoformat("2026-07-21T18:30:00+00:00").astimezone()
    assert f"{first_play.hour:02d}:00: 1" in overview.hour_chart.accessibleDescription()
    assert f"{second_play.hour:02d}:00: 1" in overview.hour_chart.values_label.text()
    assert f"{first_play.strftime('%A')}: 1" in overview.weekday_chart.accessibleDescription()
    assert f"{second_play.strftime('%A')}: 1" in overview.weekday_chart.accessibleDescription()
    assert "First Track: 2 plays" in overview.top_tracks.accessibleDescription()
    assert "Based on 2 play events observed" in overview.coverage_note.text()
    assert "at most 50 events per request" in overview.coverage_note.text()
    assert "not a complete multi-month listening history" in overview.coverage_note.text()
    assert "sum full track durations" in overview.coverage_note.text()
    assert overview.content_page.horizontalScrollBar().maximum() == 0
    assert overview.content_page.widget().width() <= overview.content_page.viewport().width()
    assert overview.stack.currentWidget() is overview.content_page


def test_gui_archive_browser_searches_paginates_and_shows_local_detail(
    app,
    qtbot,
    tmp_path,
):
    archive_path = tmp_path / "browser.sqlite3"
    archive = ArchiveStore(archive_path)
    run_id = archive.begin_run({}, "exports")
    records: list[dict[str, object]] = [
        {"id": f"track-{index:02d}", "name": f"Track {index:02d}"} for index in range(30)
    ]
    records.extend(
        (
            {
                "id": "unicode",
                "name": "Björk Session",
                "artists": "Local Artist",
                "url": "https://open.spotify.com/track/unicode",
            },
            {
                "custom_field": None,
                "url": "https://example.com/not-a-spotify-link",
            },
        )
    )
    list(archive.capture_dataset(run_id, "liked_songs", records))
    list(
        archive.capture_dataset(
            run_id,
            "playlists",
            [
                {
                    "id": "playlist",
                    "name": "Road Trip",
                    "url": "https://open.spotify.com/playlist/playlist",
                }
            ],
        )
    )
    archive.finish_run(run_id, "completed")
    archive.close()

    app.show()
    app.archive_mode_combo.setCurrentIndex(2)
    app.archive_path_input.setText(str(archive_path))
    app.workspace_tabs.setCurrentWidget(app.insights_workspace)
    qtbot.waitUntil(lambda: app.insights_workspace.overview_worker is None)
    browser = app.insights_workspace.browse_page
    app.insights_workspace.section_tabs.setCurrentWidget(browser)
    qtbot.waitUntil(lambda: app.insights_workspace.browse_worker is None)

    assert browser.current_page is not None
    assert browser.current_page.total == 33
    assert browser.table.rowCount() == 25
    assert browser.results_status.text() == "1–25 of 33 items"
    assert browser.next_button.isEnabled()
    assert browser.dataset_combo.findData("liked_songs") >= 0
    assert browser.dataset_combo.findData("playlists") >= 0

    qtbot.mouseClick(browser.next_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: app.insights_workspace.browse_worker is None)
    assert browser.table.rowCount() == 8
    assert browser.results_status.text() == "26–33 of 33 items"
    assert browser.previous_button.isEnabled()

    browser.search_input.setText("BJÖRK")
    qtbot.mouseClick(browser.search_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: app.insights_workspace.browse_worker is None)
    assert browser.table.rowCount() == 1
    assert browser.results_status.text() == "1–1 of 1 items"
    assert browser.table.item(0, 1).text() == "Björk Session — Local Artist"

    browser.table.setCurrentCell(0, 1)
    assert "Name: Björk Session" in browser.detail.toPlainText()
    assert "URL: https://open.spotify.com/track/unicode" in browser.detail.toPlainText()
    assert browser.open_spotify_button.isEnabled()
    with patch(
        "spotify_exporter.gui_browser.QDesktopServices.openUrl",
        return_value=True,
    ) as open_url:
        qtbot.mouseClick(browser.open_spotify_button, Qt.MouseButton.LeftButton)
    assert open_url.call_args.args[0].toString() == ("https://open.spotify.com/track/unicode")
    assert "Björk Session" not in app.log_output.toPlainText()

    browser.search_input.clear()
    browser.kind_combo.setCurrentIndex(browser.kind_combo.findData("playlist"))
    qtbot.mouseClick(browser.search_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: app.insights_workspace.browse_worker is None)
    assert browser.current_page is not None
    assert browser.current_page.total == 1
    assert browser.table.item(0, 0).text() == "Playlists"

    browser.kind_combo.setCurrentIndex(browser.kind_combo.findData("track"))
    browser.link_combo.setCurrentIndex(browser.link_combo.findData("available"))
    qtbot.mouseClick(browser.search_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: app.insights_workspace.browse_worker is None)
    assert browser.current_page is not None
    assert browser.current_page.total == 1
    assert browser.table.item(0, 1).text() == "Björk Session — Local Artist"

    browser.kind_combo.setCurrentIndex(browser.kind_combo.findData(None))
    browser.link_combo.setCurrentIndex(browser.link_combo.findData("any"))
    browser.search_input.setText("not-a-spotify-link")
    qtbot.mouseClick(browser.search_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: app.insights_workspace.browse_worker is None)
    assert browser.current_page is not None
    assert browser.current_page.total == 1
    browser.table.setCurrentCell(0, 1)
    assert not browser.open_spotify_button.isEnabled()


def test_gui_export_history_paginates_and_explains_typed_changes(app, qtbot, tmp_path):
    archive_path = tmp_path / "history.sqlite3"
    archive = ArchiveStore(archive_path)
    for index in range(24):
        run_id = archive.begin_run({"dummy": index}, f"exports/{index}")
        archive.finish_run(run_id, "completed")

    first_run = archive.begin_run({}, "exports/first")
    list(
        archive.capture_dataset(
            first_run,
            "liked_songs",
            [
                {"id": "kept", "name": "Original"},
                {"id": "removed", "name": "Removed Song"},
            ],
        )
    )
    list(
        archive.capture_dataset(
            first_run,
            "top_tracks_medium_term",
            [{"id": "ranked", "name": "Ranked Song", "rank": 1}],
        )
    )
    list(
        archive.capture_dataset(
            first_run,
            "recently_played",
            [
                {
                    "played_at": "2026-07-20T09:00:00Z",
                    "track_id": "kept",
                    "track_name": "Original",
                }
            ],
        )
    )
    archive.finish_run(first_run, "completed")

    second_run = archive.begin_run({}, "exports/second")
    list(
        archive.capture_dataset(
            second_run,
            "liked_songs",
            [
                {"id": "kept", "name": "Updated"},
                {"id": "added", "name": "Added Song"},
            ],
        )
    )
    list(
        archive.capture_dataset(
            second_run,
            "top_tracks_medium_term",
            [{"id": "ranked", "name": "Ranked Song", "rank": 2}],
        )
    )
    list(
        archive.capture_dataset(
            second_run,
            "recently_played",
            [
                {
                    "played_at": "2026-07-21T10:00:00Z",
                    "track_id": "added",
                    "track_name": "Added Song",
                }
            ],
        )
    )
    archive.finish_run(second_run, "partial")
    archive.close()

    app.show()
    app.archive_mode_combo.setCurrentIndex(2)
    app.archive_path_input.setText(str(archive_path))
    app.workspace_tabs.setCurrentWidget(app.insights_workspace)
    qtbot.waitUntil(lambda: app.insights_workspace.overview_worker is None)
    history = app.insights_workspace.changes_page
    app.insights_workspace.section_tabs.setCurrentWidget(history)
    qtbot.waitUntil(lambda: app.insights_workspace.run_worker is None)

    assert history.current_page is not None
    assert history.current_page.total == 26
    assert history.run_table.rowCount() == 25
    assert history.run_table.item(0, 1).text() == "Partial"
    assert history.run_status.text() == "1–25 of 26 runs"
    assert history.next_button.isEnabled()
    assert history.change_table.rowCount() == 0
    assert "Select an export run" in history.changes_status.text()

    history.run_table.setCurrentCell(0, 0)
    qtbot.waitUntil(lambda: app.insights_workspace.changes_worker is None)
    dataset_rows = {
        history.change_table.item(row, 0).text(): row
        for row in range(history.change_table.rowCount())
        if not history.change_table.item(row, 0).text().startswith("  ")
    }
    assert (
        "1 added · 1 removed · 1 updated"
        in history.change_table.item(dataset_rows["Liked Songs"], 1).text()
    )
    assert (
        "1 rank moves"
        in history.change_table.item(dataset_rows["Top Tracks Medium Term"], 1).text()
    )
    assert (
        "1 added · 0 removed"
        in history.change_table.item(dataset_rows["Recently Played (append-only)"], 1).text()
    )
    assert "append-only" in history.append_only_note.text().lower()
    updated_row = next(
        row
        for row in range(history.change_table.rowCount())
        if history.change_table.item(row, 1).text() == "Updated"
    )
    assert 'name="Original"' in history.change_table.item(updated_row, 2).text()
    assert 'name="Updated"' in history.change_table.item(updated_row, 3).text()
    assert "Liked Songs: 1 added" in history.change_table.accessibleDescription()

    qtbot.mouseClick(history.next_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(
        lambda: app.insights_workspace.run_worker is None
        and app.insights_workspace.changes_worker is None
    )
    assert history.run_table.rowCount() == 1
    assert history.run_status.text() == "26–26 of 26 runs"
    assert history.previous_button.isEnabled()


def test_gui_insights_handles_invalid_and_missing_archives(app, qtbot, tmp_path):
    invalid_path = tmp_path / "foreign.sqlite3"
    with closing(sqlite3.connect(invalid_path)) as connection:
        connection.execute("CREATE TABLE unrelated (value TEXT)")

    app.show()
    app.archive_mode_combo.setCurrentIndex(2)
    app.archive_path_input.setText(str(invalid_path))
    app.workspace_tabs.setCurrentWidget(app.insights_workspace)
    qtbot.waitUntil(lambda: app.insights_workspace.overview_worker is None)

    assert "Archive could not be read" in app.insights_workspace.archive_status.text()
    assert "not a valid Spotify Exporter archive" in (
        app.insights_workspace.overview_page.message.text()
    )
    assert app.insights_workspace.refresh_button.isEnabled()

    invalid_path.unlink()
    qtbot.mouseClick(
        app.insights_workspace.refresh_button,
        Qt.MouseButton.LeftButton,
    )

    assert "No local history yet" in app.insights_workspace.archive_status.text()
    assert not app.insights_workspace.refresh_button.isEnabled()
    assert app.insights_workspace.browse_page.current_page is None
    assert app.insights_workspace.changes_page.current_page is None


def test_gui_insight_panels_keep_focus_order_and_minimum_layout(app, qtbot):
    app.resize(app.minimumSize())
    app.show()
    app.workspace_tabs.setCurrentWidget(app.insights_workspace)
    browser = app.insights_workspace.browse_page
    app.insights_workspace.section_tabs.setCurrentWidget(browser)
    qtbot.wait(1)

    _assert_vertical_order(browser.search_input, browser.dataset_combo, app)
    _assert_vertical_order(browser.table, browser.detail, app)
    browser.search_input.setFocus()
    for expected in (
        browser.dataset_combo,
        browser.kind_combo,
        browser.link_combo,
        browser.sort_combo,
        browser.search_button,
        browser.table,
    ):
        qtbot.keyClick(app, Qt.Key.Key_Tab)
        assert app.focusWidget() is expected

    history = app.insights_workspace.changes_page
    app.insights_workspace.section_tabs.setCurrentWidget(history)
    qtbot.wait(1)
    _assert_vertical_order(history.append_only_note, history.run_table, app)
    _assert_vertical_order(history.run_table, history.change_table, app)
    assert history.run_table.accessibleName() == "Local export run history"
    assert history.change_table.accessibleName() == "Changes in selected export run"


def test_gui_close_shuts_down_insight_workers(app):
    with patch.object(app.insights_workspace, "shutdown") as mock_shutdown:
        app.close()

    mock_shutdown.assert_called_once_with()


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
        app.archive_mode_combo,
        app.export_btn,
    ]
    for expected_widget in expected_focus_order:
        qtbot.keyClick(app, Qt.Key.Key_Tab)
        assert app.focusWidget() is expected_widget, (
            f"expected {expected_widget.objectName()} {expected_widget!r}, "
            f"got {app.focusWidget()!r}"
        )


def test_gui_minimum_size_keeps_controls_separate(app, qtbot):
    app.resize(app.minimumSize())
    app.show()
    qtbot.wait(1)

    assert app.minimumWidth() >= 720
    assert app.minimumHeight() >= 740
    _assert_vertical_order(app.setup_group, app.export_group, app)
    _assert_vertical_order(app.export_group, app.activity_group, app)
    _assert_vertical_order(app.setup_note, app.client_id_input, app)
    _assert_vertical_order(app.client_id_input, app.dashboard_btn, app)
    _assert_vertical_order(app.data_combo, app.time_range_combo, app)
    _assert_vertical_order(app.time_range_combo, app.out_dir_input, app)
    _assert_vertical_order(app.out_dir_input, app.export_btn, app)


def test_gui_controls_remain_compact_and_combo_text_has_room(app, qtbot):
    app.resize(app.minimumSize())
    app.show()
    qtbot.wait(1)

    compact_controls = (
        app.client_id_input,
        app.data_combo,
        app.format_combo,
        app.time_range_combo,
        app.out_dir_input,
        app.output_mode_combo,
        app.archive_mode_combo,
        app.archive_path_input,
        app.save_setup_btn,
        app.dashboard_btn,
        app.check_setup_btn,
        app.clear_login_btn,
        app.export_btn,
        app.cancel_btn,
        app.open_output_btn,
        app.delete_archive_btn,
    )
    for control in compact_controls:
        assert 28 <= control.sizeHint().height() <= 34

    for combo in (
        app.data_combo,
        app.format_combo,
        app.time_range_combo,
        app.output_mode_combo,
        app.archive_mode_combo,
    ):
        metrics = QFontMetrics(combo.font())
        widest_label = max(
            metrics.horizontalAdvance(combo.itemText(index)) for index in range(combo.count())
        )
        assert combo.width() - widest_label >= 48


def test_gui_local_insights_preferences(app, monkeypatch, tmp_path):
    private_path = tmp_path / "private" / "spotify-archive.sqlite3"
    monkeypatch.setattr("spotify_exporter.archive.default_archive_path", lambda: private_path)

    assert app._selected_archive_path() is None

    app.archive_mode_combo.setCurrentIndex(1)
    assert app._selected_archive_path() == str(private_path)
    assert not app.archive_path_input.isVisible()

    app.show()
    app.archive_mode_combo.setCurrentIndex(2)
    assert app.archive_path_input.isVisible()
    with pytest.raises(ValueError, match="Choose a custom archive location"):
        app._selected_archive_path()

    custom_path = tmp_path / "custom.sqlite3"
    app.archive_path_input.setText(str(custom_path))
    assert app._selected_archive_path() == str(custom_path)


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
