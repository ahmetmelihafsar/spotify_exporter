import webbrowser
from pathlib import Path
from typing import cast

from textual import work
from textual.app import App, ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Button, Collapsible, Footer, Header, Input, Log, Select, Static
from textual.worker import get_current_worker

from spotify_exporter.archive import (
    ArchiveMode,
    default_archive_path,
    delete_archive,
    resolve_archive_path,
)
from spotify_exporter.auth import (
    SPOTIFY_DASHBOARD_URL,
    SpotifySetupError,
    clear_token_cache,
    format_spotify_setup_guide,
    inspect_spotify_setup,
)
from spotify_exporter.core import ExportRequest, SpotifyExporterCore
from spotify_exporter.local_files import open_local_directory
from spotify_exporter.progress import (
    CancellationToken,
    ExportCancelled,
    ExportProgress,
)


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

    .hidden {
        display: none;
    }
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.cancellation_token: CancellationToken | None = None
        self.pending_archive_delete: Path | None = None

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
                yield Button("Clear Spotify Login", id="btn_clear_login")
            yield Static("Select Data Type:")
            yield Select(
                [
                    ("Liked Songs", "liked_songs"),
                    ("Playlists", "playlists"),
                    ("Top Tracks", "top_tracks"),
                    ("Top Artists", "top_artists"),
                    ("Recently Played", "recently_played"),
                    ("Saved Albums", "saved_albums"),
                    ("Followed Artists", "followed_artists"),
                    ("Saved Shows", "saved_shows"),
                    ("Saved Episodes", "saved_episodes"),
                    ("Saved Audiobooks", "saved_audiobooks"),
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
                    ("Resume interrupted run", "resume"),
                ],
                id="select_output_mode",
                value="timestamped",
            )

            yield Static("Local Insights History:")
            yield Select(
                [
                    ("Off — export files only", "disabled"),
                    ("Private on-device history", "private"),
                    ("Custom archive location", "custom"),
                ],
                id="select_archive_mode",
                value="disabled",
            )
            yield Static(
                "Optional and stored only on this device. Archives contain personal data.",
                id="archive-privacy-note",
            )
            yield Input(
                placeholder="Path to a private SQLite archive",
                id="input_archive_path",
                classes="hidden",
            )
            yield Button("Open Output Folder", id="btn_open_output")
            yield Button("Delete SQLite Archive", id="btn_delete_archive")

            with Vertical(classes="row"):
                yield Button("Export Data", id="btn_export", variant="primary")
                yield Button("Cancel Export", id="btn_cancel", disabled=True)

            yield Log(id="log-view", highlight=True)

        yield Footer()

    @work(exclusive=True, thread=True)
    def do_export(self, req: ExportRequest, cancellation_token: CancellationToken) -> None:
        worker = get_current_worker()

        def report_progress(progress: ExportProgress) -> None:
            if worker.is_cancelled:
                cancellation_token.cancel()
            else:
                self.call_from_thread(self.log_message, progress.message)

        core = SpotifyExporterCore(
            progress_callback=report_progress,
            cancellation_token=cancellation_token,
        )

        self.call_from_thread(self.log_message, "Authenticating and fetching data...")

        try:
            messages = core.execute_export(req)
            for msg in messages:
                if not worker.is_cancelled:
                    self.call_from_thread(self.log_message, msg)
        except ExportCancelled:
            self.call_from_thread(self.log_message, "Export cancelled.")
        except Exception as e:
            self.call_from_thread(self.log_message, f"An error occurred: {e}")
        finally:
            self.call_from_thread(self.finish_export, cancellation_token)

    def finish_export(self, cancellation_token: CancellationToken) -> None:
        """Restore controls after the matching export finishes."""
        if self.cancellation_token is cancellation_token:
            self.cancellation_token = None
            self.query_one("#btn_export", Button).disabled = False
            self.query_one("#btn_cancel", Button).disabled = True

    def log_message(self, message: str) -> None:
        log_widget = self.query_one("#log-view", Log)
        log_widget.write_line(message)

    def on_select_changed(self, event: Select.Changed) -> None:
        """Reveal the advanced archive path only for the custom mode."""
        if event.select.id != "select_archive_mode":
            return
        archive_input = self.query_one("#input_archive_path", Input)
        archive_input.set_class(event.value != "custom", "hidden")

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

        if event.button.id == "btn_clear_login":
            if self.cancellation_token is not None:
                self.log_message("Wait for the active export to finish before clearing login.")
                return
            removed_path = clear_token_cache()
            if removed_path is None:
                self.log_message("No cached Spotify login exists.")
            else:
                self.log_message(f"Removed cached Spotify login: {removed_path}")
            return

        if event.button.id == "btn_open_output":
            output_path = Path(self.query_one("#input_out_dir", Input).value)
            try:
                directory = open_local_directory(output_path)
            except FileNotFoundError as exc:
                self.log_message(str(exc))
                return
            self.log_message(f"Opened output directory: {directory}")
            return

        if event.button.id == "btn_delete_archive":
            if self.cancellation_token is not None:
                self.log_message(
                    "Wait for the active export to finish before deleting its archive."
                )
                return
            archive_mode = cast(
                ArchiveMode,
                self.query_one("#select_archive_mode", Select).value,
            )
            archive_text = self.query_one("#input_archive_path", Input).value
            try:
                archive_path = resolve_archive_path(archive_mode, archive_text)
            except ValueError as exc:
                self.log_message(str(exc))
                return
            archive_path = archive_path or default_archive_path()
            if self.pending_archive_delete != archive_path:
                self.pending_archive_delete = archive_path
                self.log_message(
                    f"Press Delete SQLite Archive again to confirm permanent deletion: "
                    f"{archive_path}"
                )
                return
            self.pending_archive_delete = None
            try:
                removed = delete_archive(archive_path)
            except ValueError as exc:
                self.log_message(str(exc))
                return
            if removed:
                self.log_message(f"Deleted archive files: {', '.join(map(str, removed))}")
            else:
                self.log_message(f"No archive exists at {archive_path}.")
            return

        if event.button.id == "btn_cancel":
            if self.cancellation_token is not None:
                self.cancellation_token.cancel()
                self.log_message("Cancellation requested...")
            return

        if event.button.id == "btn_export":
            data_sel = self.query_one("#select_data", Select)
            format_sel = self.query_one("#select_format", Select)
            time_range_sel = self.query_one("#select_time_range", Select)
            output_mode_sel = self.query_one("#select_output_mode", Select)
            archive_mode_sel = self.query_one("#select_archive_mode", Select)
            out_input = self.query_one("#input_out_dir", Input)
            archive_input = self.query_one("#input_archive_path", Input)

            data_val = data_sel.value
            format_val = format_sel.value
            time_range_val = time_range_sel.value
            output_mode_val = output_mode_sel.value
            out_val = out_input.value
            archive_mode = cast(ArchiveMode, archive_mode_sel.value)
            try:
                archive_path = resolve_archive_path(archive_mode, archive_input.value)
            except ValueError as exc:
                self.log_message(str(exc))
                return
            archive_val = str(archive_path) if archive_path is not None else None

            if not data_val:
                self.log_message("Please select a data type!")
                return

            req = ExportRequest(
                data_type=data_val,  # type: ignore
                format=format_val,  # type: ignore
                time_range=time_range_val,  # type: ignore
                out_dir=out_val,
                output_mode=output_mode_val,  # type: ignore
                archive_path=archive_val,
            )

            self.log_message(f"Starting export: {data_val} -> {format_val} at '{out_val}'")
            self.cancellation_token = CancellationToken()
            event.button.disabled = True
            self.query_one("#btn_cancel", Button).disabled = False
            self.do_export(req, self.cancellation_token)


def main() -> None:
    app = SpotifyExporterTUI()
    app.run()


if __name__ == "__main__":
    main()
