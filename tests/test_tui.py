from unittest.mock import patch

import pytest
from textual.widgets import Collapsible, Input, Log, Select, Static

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
        out_input = app.query_one("#input_out_dir", Input)
        archive_input = app.query_one("#input_archive_path", Input)
        setup_guide = app.query_one("#setup-guide", Static)

        assert data_sel is not None
        assert format_sel.value == "csv"
        assert time_range_sel.value == "medium_term"
        assert output_mode_sel.value == "timestamped"
        assert out_input.value == "exports"
        assert archive_input.value == ""
        assert "Spotify Premium" in str(setup_guide.render())


@pytest.mark.asyncio
@patch("spotify_exporter.tui.SpotifyExporterCore.execute_export")
async def test_tui_export_flow(mock_execute):
    mock_execute.return_value = ["Mocking auth...", "Export completed successfully!"]

    app = SpotifyExporterTUI()
    async with app.run_test(size=(80, 40)) as pilot:
        # We need to set a value in the data dropdown before clicking export
        data_sel = app.query_one("#select_data", Select)
        data_sel.value = "liked_songs"
        time_range_sel = app.query_one("#select_time_range", Select)
        time_range_sel.value = "short_term"

        # Click the export button
        await pilot.click("#btn_export")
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
