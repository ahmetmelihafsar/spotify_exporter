import sys
from pathlib import Path

from loguru import logger
from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from spotify_exporter.archive import default_archive_path, delete_archive
from spotify_exporter.auth import (
    SPOTIFY_DASHBOARD_URL,
    SpotifySetupError,
    clear_token_cache,
    format_spotify_setup_guide,
    inspect_spotify_setup,
)
from spotify_exporter.core import ExportRequest, SpotifyExporterCore
from spotify_exporter.local_files import open_local_directory
from spotify_exporter.progress import CancellationToken, ExportCancelled, ExportProgress


class ExportWorker(QThread):
    """
    Background worker thread to run the core export logic
    without blocking the GUI.
    """

    log_signal = Signal(str)
    finished_signal = Signal()

    def __init__(self, request: ExportRequest, core: SpotifyExporterCore) -> None:
        super().__init__()
        self.request = request
        self.core = core
        self.cancellation_token = CancellationToken()
        self.core.cancellation_token = self.cancellation_token
        self.core.progress_callback = self._report_progress

    def _report_progress(self, progress: ExportProgress) -> None:
        """Forward a structured core event to the Qt event loop."""
        self.log_signal.emit(progress.message)

    def cancel_export(self) -> None:
        """Request cooperative cancellation at the next safe checkpoint."""
        self.cancellation_token.cancel()

    def run(self) -> None:
        self.log_signal.emit("Authenticating and fetching data... (This may take a moment)")
        try:
            messages = self.core.execute_export(self.request)
            for msg in messages:
                self.log_signal.emit(msg)
        except ExportCancelled:
            self.log_signal.emit("Export cancelled.")
        except Exception as e:
            self.log_signal.emit(f"Error during export: {e}")
            logger.exception("GUI Export Worker Failed")
        finally:
            self.finished_signal.emit()


class SpotifyExporterGUI(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Spotify Data Exporter")
        self.setMinimumSize(500, 400)
        self.core = SpotifyExporterCore()
        self.worker: ExportWorker | None = None

        self._init_ui()

    def _init_ui(self) -> None:
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        self.setup_note = QLabel(format_spotify_setup_guide())
        self.setup_note.setWordWrap(True)
        main_layout.addWidget(self.setup_note)

        setup_actions = QHBoxLayout()
        self.dashboard_btn = QPushButton("Open Spotify Dashboard")
        self.dashboard_btn.clicked.connect(self.open_spotify_dashboard)
        setup_actions.addWidget(self.dashboard_btn)
        self.check_setup_btn = QPushButton("Check Setup")
        self.check_setup_btn.clicked.connect(self.check_setup)
        setup_actions.addWidget(self.check_setup_btn)
        self.clear_login_btn = QPushButton("Clear Spotify Login")
        self.clear_login_btn.clicked.connect(self.clear_login)
        setup_actions.addWidget(self.clear_login_btn)
        main_layout.addLayout(setup_actions)

        # Form Layout for inputs
        form_layout = QFormLayout()

        self.data_combo = QComboBox()
        self.data_combo.addItems(
            [
                "liked_songs",
                "playlists",
                "top_tracks",
                "top_artists",
                "recently_played",
                "saved_albums",
                "followed_artists",
                "saved_shows",
                "saved_episodes",
                "saved_audiobooks",
                "all",
            ]
        )
        form_layout.addRow("Data Type:", self.data_combo)

        self.format_combo = QComboBox()
        self.format_combo.addItems(["csv", "json", "both"])
        form_layout.addRow("Format:", self.format_combo)

        self.time_range_combo = QComboBox()
        self.time_range_combo.addItems(["short_term", "medium_term", "long_term"])
        self.time_range_combo.setCurrentText("medium_term")
        form_layout.addRow("Time Range:", self.time_range_combo)

        self.out_dir_input = QLineEdit("exports")
        form_layout.addRow("Output Directory:", self.out_dir_input)

        self.output_mode_combo = QComboBox()
        self.output_mode_combo.addItems(["timestamped", "fail", "overwrite", "resume"])
        form_layout.addRow("Output Mode:", self.output_mode_combo)

        self.archive_path_input = QLineEdit()
        self.archive_path_input.setPlaceholderText("Optional SQLite archive path")
        form_layout.addRow("SQLite Archive:", self.archive_path_input)

        main_layout.addLayout(form_layout)

        # Export Button
        btn_layout = QHBoxLayout()
        self.export_btn = QPushButton("Export Data")
        self.export_btn.clicked.connect(self.start_export)
        btn_layout.addStretch()
        btn_layout.addWidget(self.export_btn)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_export)
        btn_layout.addWidget(self.cancel_btn)
        self.open_output_btn = QPushButton("Open Output Folder")
        self.open_output_btn.clicked.connect(self.open_output_directory)
        btn_layout.addWidget(self.open_output_btn)
        self.delete_archive_btn = QPushButton("Delete Archive")
        self.delete_archive_btn.clicked.connect(self.delete_local_archive)
        btn_layout.addWidget(self.delete_archive_btn)
        main_layout.addLayout(btn_layout)

        # Log Output
        self.log_output = QTextEdit()
        self.log_output.setReadOnly(True)
        main_layout.addWidget(self.log_output)

    def start_export(self) -> None:
        data_type = self.data_combo.currentText()
        export_format = self.format_combo.currentText()
        time_range = self.time_range_combo.currentText()
        out_dir = self.out_dir_input.text()
        output_mode = self.output_mode_combo.currentText()
        archive_path = self.archive_path_input.text().strip() or None

        req = ExportRequest(
            data_type=data_type,  # type: ignore
            format=export_format,  # type: ignore
            time_range=time_range,  # type: ignore
            out_dir=out_dir,
            output_mode=output_mode,  # type: ignore
            archive_path=archive_path,
        )

        self.export_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.log_output.clear()

        # Create and start the worker thread
        self.worker = ExportWorker(req, self.core)
        self.worker.log_signal.connect(self.append_log)
        self.worker.finished_signal.connect(self.on_export_finished)
        self.worker.start()

    def cancel_export(self) -> None:
        """Request cancellation of the active background export."""
        if self.worker is not None:
            self.worker.cancel_export()
            self.append_log("Cancellation requested...")

    def open_spotify_dashboard(self) -> None:
        """Open the Spotify Developer Dashboard in the default browser."""
        QDesktopServices.openUrl(QUrl(SPOTIFY_DASHBOARD_URL))

    def check_setup(self) -> None:
        """Validate local Spotify setup and present an actionable result."""
        try:
            setup = inspect_spotify_setup()
        except SpotifySetupError as exc:
            self.append_log(f"Setup needs attention: {exc}")
            self.append_log(format_spotify_setup_guide())
            return

        self.append_log("Spotify setup is ready.")
        self.append_log(f"Automatic callback: {setup.redirect_uri}")
        self.append_log(f"Token cache: {setup.cache_path}")

    def append_log(self, message: str) -> None:
        self.log_output.append(message)

    def clear_login(self) -> None:
        """Confirm and remove the local OAuth token cache."""
        if self.worker is not None:
            self.append_log("Wait for the active export to finish before clearing login.")
            return
        answer = QMessageBox.question(
            self,
            "Clear Spotify Login",
            "Remove the cached Spotify login? The next export will ask you to sign in again.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        removed_path = clear_token_cache()
        if removed_path is None:
            self.append_log("No cached Spotify login exists.")
        else:
            self.append_log(f"Removed cached Spotify login: {removed_path}")

    def delete_local_archive(self) -> None:
        """Confirm and delete only a validated exporter archive."""
        if self.worker is not None:
            self.append_log("Wait for the active export to finish before deleting its archive.")
            return
        archive_text = self.archive_path_input.text().strip()
        archive_path = Path(archive_text) if archive_text else default_archive_path()
        answer = QMessageBox.question(
            self,
            "Delete SQLite Archive",
            f"Permanently delete the validated local archive?\n{archive_path}",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            removed = delete_archive(archive_path)
        except ValueError as exc:
            self.append_log(str(exc))
            return
        if removed:
            self.append_log(f"Deleted archive files: {', '.join(map(str, removed))}")
        else:
            self.append_log(f"No archive exists at {archive_path}.")

    def open_output_directory(self) -> None:
        """Open the configured output directory in the system file browser."""
        try:
            directory = open_local_directory(Path(self.out_dir_input.text()))
        except FileNotFoundError as exc:
            self.append_log(str(exc))
            return
        self.append_log(f"Opened output directory: {directory}")

    def on_export_finished(self) -> None:
        self.export_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.worker = None


def main() -> None:
    app = QApplication(sys.argv)

    # Configure app style
    app.setStyle("Fusion")

    window = SpotifyExporterGUI()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
