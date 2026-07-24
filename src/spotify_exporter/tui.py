import webbrowser

from textual import work
from textual.app import App, ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Button, Collapsible, Footer, Header, Input, Log, Select, Static
from textual.worker import get_current_worker

from spotify_exporter.auth import (
    SPOTIFY_DASHBOARD_URL,
    SpotifySetupError,
    format_spotify_setup_guide,
    inspect_spotify_setup,
)
from spotify_exporter.core import ExportRequest, SpotifyExporterCore


class SpotifyExporterTUI(App[None]):
    """A Textual TUI for exporting Spotify data."""

    CSS = """
    Screen {
        layout: vertical;
    }

    #main-container {
        padding: 1 2;
        layout: vertical;
        height: 100%;
    }

    .row {
        height: auto;
        margin-bottom: 1;
    }

    #log-view {
        height: 1fr;
        border: solid green;
        margin-top: 1;
    }
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        with VerticalScroll(id="main-container"):
            with Collapsible(title="Spotify Setup", collapsed=True, id="setup-section"):
                yield Static(
                    format_spotify_setup_guide(),
                    id="setup-guide",
                    classes="row",
                )
                yield Button("Open Spotify Dashboard", id="btn_dashboard")
                yield Button("Check Spotify Setup", id="btn_check_setup")
            yield Static("Select Data Type:")
            yield Select(
                [
                    ("Liked Songs", "liked_songs"),
                    ("Playlists", "playlists"),
                    ("Top Tracks", "top_tracks"),
                    ("Top Artists", "top_artists"),
                    ("Everything", "all"),
                ],
                id="select_data",
            )

            yield Static("Select Format:")
            yield Select(
                [
                    ("CSV", "csv"),
                    ("JSON", "json"),
                    ("Both", "both"),
                ],
                id="select_format",
                value="csv",
            )

            yield Static("Select Time Range:")
            yield Select(
                [
                    ("Last 4 weeks", "short_term"),
                    ("Last 6 months", "medium_term"),
                    ("Long term", "long_term"),
                ],
                id="select_time_range",
                value="medium_term",
            )

            yield Static("Output Directory:")
            yield Input(value="exports", id="input_out_dir")

            yield Static("Output Safety:")
            yield Select(
                [
                    ("Timestamped run directory", "timestamped"),
                    ("Require empty directory", "fail"),
                    ("Atomically overwrite", "overwrite"),
                ],
                id="select_output_mode",
                value="timestamped",
            )

            with Vertical(classes="row"):
                yield Button("Export Data", id="btn_export", variant="primary")

            yield Log(id="log-view", highlight=True)

        yield Footer()

    @work(exclusive=True, thread=True)
    def do_export(self, req: ExportRequest) -> None:
        worker = get_current_worker()
        core = SpotifyExporterCore()

        self.call_from_thread(self.log_message, "Authenticating and fetching data...")

        try:
            messages = core.execute_export(req)
            for msg in messages:
                if not worker.is_cancelled:
                    self.call_from_thread(self.log_message, msg)
        except Exception as e:
            self.call_from_thread(self.log_message, f"An error occurred: {e}")

    def log_message(self, message: str) -> None:
        log_widget = self.query_one("#log-view", Log)
        log_widget.write_line(message)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn_dashboard":
            webbrowser.open(SPOTIFY_DASHBOARD_URL)
            self.log_message("Opened Spotify Developer Dashboard in the default browser.")
            return

        if event.button.id == "btn_check_setup":
            try:
                setup = inspect_spotify_setup()
            except SpotifySetupError as exc:
                self.log_message(f"Setup needs attention: {exc}")
                self.log_message(format_spotify_setup_guide())
                return

            self.log_message("Spotify setup is ready.")
            self.log_message(f"Automatic callback: {setup.redirect_uri}")
            self.log_message(f"Token cache: {setup.cache_path}")
            return

        if event.button.id == "btn_export":
            data_sel = self.query_one("#select_data", Select)
            format_sel = self.query_one("#select_format", Select)
            time_range_sel = self.query_one("#select_time_range", Select)
            output_mode_sel = self.query_one("#select_output_mode", Select)
            out_input = self.query_one("#input_out_dir", Input)

            data_val = data_sel.value
            format_val = format_sel.value
            time_range_val = time_range_sel.value
            output_mode_val = output_mode_sel.value
            out_val = out_input.value

            if not data_val:
                self.log_message("Please select a data type!")
                return

            req = ExportRequest(
                data_type=data_val,  # type: ignore
                format=format_val,  # type: ignore
                time_range=time_range_val,  # type: ignore
                out_dir=out_val,
                output_mode=output_mode_val,  # type: ignore
            )

            self.log_message(f"Starting export: {data_val} -> {format_val} at '{out_val}'")
            self.do_export(req)


def main() -> None:
    app = SpotifyExporterTUI()
    app.run()


if __name__ == "__main__":
    main()
