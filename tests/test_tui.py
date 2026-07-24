from unittest.mock import patch

import pytest
from textual.widgets import Input, Log, Select

from spotify_exporter.tui import SpotifyExporterTUI


@pytest.mark.asyncio
async def test_tui_layout():
    app = SpotifyExporterTUI()
    async with app.run_test():
        # Check initial states of widgets
        data_sel = app.query_one("#select_data", Select)
        format_sel = app.query_one("#select_format", Select)
        time_range_sel = app.query_one("#select_time_range", Select)
        out_input = app.query_one("#input_out_dir", Input)

        assert data_sel is not None
        assert format_sel.value == "csv"
        assert time_range_sel.value == "medium_term"
        assert out_input.value == "exports"


@pytest.mark.asyncio
@patch("spotify_exporter.tui.SpotifyExporterCore.execute_export")
async def test_tui_export_flow(mock_execute):
    mock_execute.return_value = ["Mocking auth...", "Export completed successfully!"]

    app = SpotifyExporterTUI()
    async with app.run_test() as pilot:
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
