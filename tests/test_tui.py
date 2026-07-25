from unittest.mock import patch

import pytest
from textual.widgets import Button, Collapsible, Input, Log, Select, Static

from spotify_exporter.auth import SpotifySetupError
from spotify_exporter.tui import SpotifyExporterTUI


@pytest.mark.asyncio
async def test_tui_layout():
    app = SpotifyExporterTUI()
    async with app.run_test():
        # Check initial states of widgets
        data_sel = app.query_one("#select_data", Select)
        format_sel = app.query_one("#select_format", Select)
        time_range_sel = app.query_one("#select_time_range", Select)
        output_mode_sel = app.query_one("#select_output_mode", Select)
        archive_mode_sel = app.query_one("#select_archive_mode", Select)
        out_input = app.query_one("#input_out_dir", Input)
        archive_input = app.query_one("#input_archive_path", Input)
        setup_guide = app.query_one("#setup-guide", Static)

        assert data_sel is not None
        assert format_sel.value == "csv"
        assert time_range_sel.value == "medium_term"
        assert output_mode_sel.value == "timestamped"
        assert archive_mode_sel.value == "disabled"
        assert out_input.value == "exports"
        assert archive_input.value == ""
        assert archive_input.has_class("hidden")
        assert "Spotify Premium" in str(setup_guide.render())


@pytest.mark.asyncio
@patch("spotify_exporter.tui.SpotifyExporterCore.execute_export")
async def test_tui_export_flow(mock_execute, monkeypatch, tmp_path):
    mock_execute.return_value = ["Mocking auth...", "Export completed successfully!"]
    archive_path = tmp_path / "private" / "spotify-archive.sqlite3"
    monkeypatch.setattr("spotify_exporter.archive.default_archive_path", lambda: archive_path)

    app = SpotifyExporterTUI()
    async with app.run_test(size=(80, 40)) as pilot:
        # We need to set a value in the data dropdown before clicking export
        data_sel = app.query_one("#select_data", Select)
        data_sel.value = "liked_songs"
        time_range_sel = app.query_one("#select_time_range", Select)
        time_range_sel.value = "short_term"
        archive_mode_sel = app.query_one("#select_archive_mode", Select)
        archive_mode_sel.value = "private"

        # Click the export button
        app.query_one("#btn_export", Button).focus()
        await pilot.press("enter")
        await pilot.pause()

        log_widget = app.query_one("#log-view", Log)
        log_content = "".join(log_widget.lines)

        assert "Starting export" in log_content

        # Core is called in a worker thread, wait for it
        await pilot.pause(0.1)
        mock_execute.assert_called_once()
        called_req = mock_execute.call_args[0][0]

        assert called_req.data_type == "liked_songs"
        assert called_req.format == "csv"
        assert called_req.time_range == "short_term"
        assert called_req.output_mode == "timestamped"
        assert called_req.archive_path == str(archive_path)


@pytest.mark.asyncio
async def test_tui_custom_archive_mode_reveals_and_validates_path():
    app = SpotifyExporterTUI()
    async with app.run_test(size=(80, 40)) as pilot:
        data_sel = app.query_one("#select_data", Select)
        data_sel.value = "liked_songs"
        archive_mode_sel = app.query_one("#select_archive_mode", Select)
        archive_mode_sel.value = "custom"
        await pilot.pause()

        archive_input = app.query_one("#input_archive_path", Input)
        assert not archive_input.has_class("hidden")

        app.query_one("#btn_export", Button).focus()
        await pilot.press("enter")
        await pilot.pause()
        log_widget = app.query_one("#log-view", Log)
        assert "Choose a custom archive location" in "".join(log_widget.lines)


@pytest.mark.asyncio
@patch("spotify_exporter.tui.inspect_spotify_setup")
async def test_tui_setup_check_reports_failure(mock_inspect):
    mock_inspect.side_effect = SpotifySetupError("invalid callback")

    app = SpotifyExporterTUI()
    async with app.run_test() as pilot:
        setup_section = app.query_one("#setup-section", Collapsible)
        setup_section.collapsed = False
        await pilot.pause()
        await pilot.click("#btn_check_setup")
        await pilot.pause()

        log_widget = app.query_one("#log-view", Log)
        assert "invalid callback" in "".join(log_widget.lines)
