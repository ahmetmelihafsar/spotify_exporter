import sys
from itertools import pairwise
from pathlib import Path
from typing import cast

from loguru import logger
from PySide6.QtCore import QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from spotify_exporter.archive import (
    ArchiveMode,
    default_archive_path,
    delete_archive,
    resolve_archive_path,
)
from spotify_exporter.auth import (
    DEFAULT_REDIRECT_URI,
    SPOTIFY_DASHBOARD_URL,
    SpotifySetupError,
    clear_token_cache,
    configured_spotify_client_id,
    format_spotify_setup_guide,
    inspect_spotify_setup,
    save_spotify_client_id,
)
from spotify_exporter.core import ExportRequest, SpotifyExporterCore
from spotify_exporter.gui_insights import InsightsWorkspace
from spotify_exporter.gui_style import APP_STYLESHEET
from spotify_exporter.local_files import open_local_directory
from spotify_exporter.progress import CancellationToken, ExportCancelled, ExportProgress
from spotify_exporter.request import DataType, ExportFormat, OutputMode, TimeRange

MINIMUM_WINDOW_SIZE = QSize(720, 740)
DEFAULT_WINDOW_SIZE = QSize(820, 760)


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
        self.setWindowTitle("Spotify Exporter")
        self.core = SpotifyExporterCore()
        self.worker: ExportWorker | None = None

        self._init_ui()
        minimum_size = self.minimumSizeHint().expandedTo(MINIMUM_WINDOW_SIZE)
        self.setMinimumSize(minimum_size)
        self.resize(DEFAULT_WINDOW_SIZE.expandedTo(minimum_size))

    def _init_ui(self) -> None:
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(20, 18, 20, 18)
        main_layout.setSpacing(12)

        title = QLabel("Spotify Exporter")
        title.setObjectName("appTitle")
        main_layout.addWidget(title)

        subtitle = QLabel(
            "Export and archive your Spotify library with a private, read-only connection."
        )
        subtitle.setObjectName("appSubtitle")
        main_layout.addWidget(subtitle)

        self.workspace_tabs = QTabWidget()
        self.workspace_tabs.setAccessibleName("Application sections")
        self.export_page = QWidget()
        export_page_layout = QVBoxLayout(self.export_page)
        export_page_layout.setContentsMargins(4, 8, 4, 4)
        export_page_layout.setSpacing(12)

        self.setup_group = QGroupBox("Spotify connection")
        setup_layout = QVBoxLayout(self.setup_group)
        setup_layout.setSpacing(8)

        self.setup_status = QLabel("Setup not checked")
        self._set_setup_status("Setup not checked", ready=False)
        setup_layout.addWidget(self.setup_status)

        self.setup_note = QLabel(
            f"Create a Web API app, add {DEFAULT_REDIRECT_URI} as its Redirect URI, "
            "then paste the Client ID below. No Client Secret is needed."
        )
        self.setup_note.setWordWrap(True)
        self.setup_note.setObjectName("setupNote")
        setup_layout.addWidget(self.setup_note)

        client_layout = QHBoxLayout()
        client_layout.setSpacing(10)
        self.client_id_input = QLineEdit(configured_spotify_client_id())
        self.client_id_input.setPlaceholderText("Spotify Client ID")
        self.client_id_input.setClearButtonEnabled(True)
        client_layout.addWidget(self.client_id_input, 1)
        self.save_setup_btn = QPushButton("Save && Check")
        self.save_setup_btn.setObjectName("primaryButton")
        self.save_setup_btn.clicked.connect(self.save_and_check_setup)
        client_layout.addWidget(self.save_setup_btn)
        setup_layout.addLayout(client_layout)

        setup_actions = QHBoxLayout()
        setup_actions.setSpacing(8)
        self.dashboard_btn = QPushButton("Open Spotify Dashboard")
        self.dashboard_btn.clicked.connect(self.open_spotify_dashboard)
        setup_actions.addWidget(self.dashboard_btn)
        self.check_setup_btn = QPushButton("Check Setup")
        self.check_setup_btn.clicked.connect(self.check_setup)
        setup_actions.addWidget(self.check_setup_btn)
        self.clear_login_btn = QPushButton("Clear Spotify Login")
        self.clear_login_btn.clicked.connect(self.clear_login)
        setup_actions.addWidget(self.clear_login_btn)
        setup_actions.addStretch()
        setup_layout.addLayout(setup_actions)
        export_page_layout.addWidget(self.setup_group)

        self.export_group = QGroupBox("Export")
        export_layout = QVBoxLayout(self.export_group)
        form_layout = QGridLayout()
        form_layout.setHorizontalSpacing(16)
        form_layout.setVerticalSpacing(8)
        form_layout.setColumnStretch(1, 1)
        form_layout.setColumnStretch(3, 1)
        for row in range(3):
            form_layout.setRowMinimumHeight(row, 32)

        self.data_combo = QComboBox()
        for label, value in (
            ("Liked songs", "liked_songs"),
            ("Playlists", "playlists"),
            ("Top tracks", "top_tracks"),
            ("Top artists", "top_artists"),
            ("Recently played", "recently_played"),
            ("Saved albums", "saved_albums"),
            ("Followed artists", "followed_artists"),
            ("Saved shows", "saved_shows"),
            ("Saved episodes", "saved_episodes"),
            ("Saved audiobooks", "saved_audiobooks"),
            ("Everything", "all"),
        ):
            self.data_combo.addItem(label, value)
        form_layout.addWidget(QLabel("Data Type:"), 0, 0)
        form_layout.addWidget(self.data_combo, 0, 1)

        self.format_combo = QComboBox()
        for label, value in (("CSV", "csv"), ("JSON", "json"), ("CSV + JSON", "both")):
            self.format_combo.addItem(label, value)
        form_layout.addWidget(QLabel("Format:"), 0, 2)
        form_layout.addWidget(self.format_combo, 0, 3)

        self.time_range_combo = QComboBox()
        for label, value in (
            ("Last 4 weeks", "short_term"),
            ("Last 6 months", "medium_term"),
            ("Several years", "long_term"),
        ):
            self.time_range_combo.addItem(label, value)
        self.time_range_combo.setCurrentIndex(1)
        form_layout.addWidget(QLabel("Time Range:"), 1, 0)
        form_layout.addWidget(self.time_range_combo, 1, 1)

        self.out_dir_input = QLineEdit("exports")
        form_layout.addWidget(QLabel("Output Directory:"), 2, 0)
        form_layout.addWidget(self.out_dir_input, 2, 1)

        self.output_mode_combo = QComboBox()
        for label, value in (
            ("New timestamped folder", "timestamped"),
            ("Stop if files exist", "fail"),
            ("Replace existing files", "overwrite"),
            ("Resume interrupted export", "resume"),
        ):
            self.output_mode_combo.addItem(label, value)
        form_layout.addWidget(QLabel("Output Mode:"), 1, 2)
        form_layout.addWidget(self.output_mode_combo, 1, 3)

        self.archive_mode_combo = QComboBox()
        for label, value in (
            ("Off — export files only", "disabled"),
            ("Private on-device history", "private"),
            ("Custom archive location…", "custom"),
        ):
            self.archive_mode_combo.addItem(label, value)
        self.archive_mode_combo.currentIndexChanged.connect(self._on_archive_mode_changed)
        form_layout.addWidget(QLabel("Local Insights:"), 2, 2)
        form_layout.addWidget(self.archive_mode_combo, 2, 3)

        self.archive_location_label = QLabel("Archive Location:")
        self.archive_path_input = QLineEdit()
        self.archive_path_input.setPlaceholderText("Path to a private SQLite archive")
        self.archive_location_label.setVisible(False)
        self.archive_path_input.setVisible(False)
        form_layout.addWidget(self.archive_location_label, 3, 2)
        form_layout.addWidget(self.archive_path_input, 3, 3)

        export_layout.addLayout(form_layout)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        self.export_btn = QPushButton("Export Data")
        self.export_btn.setObjectName("primaryButton")
        self.export_btn.clicked.connect(self.start_export)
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
        btn_layout.addStretch()
        export_layout.addLayout(btn_layout)
        export_page_layout.addWidget(self.export_group)

        self.activity_group = QGroupBox("Activity")
        activity_layout = QVBoxLayout(self.activity_group)
        self.log_output = QTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setPlaceholderText("Setup checks and export progress will appear here.")
        self.log_output.setMinimumHeight(132)
        activity_layout.addWidget(self.log_output)
        export_page_layout.addWidget(self.activity_group, 1)

        self.workspace_tabs.addTab(self.export_page, "Export")
        self.insights_workspace = InsightsWorkspace(self.core)
        self.insights_workspace.go_to_export.connect(self._show_export_workspace)
        self.workspace_tabs.addTab(self.insights_workspace, "Insights")
        self.workspace_tabs.currentChanged.connect(self._on_workspace_changed)
        main_layout.addWidget(self.workspace_tabs, 1)

        self._refresh_insights_archive_state()
        self._configure_accessibility()

    def _archive_mode(self) -> ArchiveMode:
        """Return the selected local-history preference."""
        return cast(ArchiveMode, self.archive_mode_combo.currentData())

    def _on_archive_mode_changed(self) -> None:
        """Reveal the advanced path field only for a custom archive."""
        custom_selected = self._archive_mode() == "custom"
        self.archive_location_label.setVisible(custom_selected)
        self.archive_path_input.setVisible(custom_selected)
        self._refresh_insights_archive_state()
        minimum_size = self.minimumSizeHint().expandedTo(MINIMUM_WINDOW_SIZE)
        self.setMinimumSize(minimum_size)
        if self.height() < minimum_size.height():
            self.resize(self.width(), minimum_size.height())

    def _show_export_workspace(self) -> None:
        """Open the export workspace from an insights empty state."""
        self.workspace_tabs.setCurrentWidget(self.export_page)

    def _on_workspace_changed(self, index: int) -> None:
        """Refresh archive availability whenever Insights becomes visible."""
        if self.workspace_tabs.widget(index) is self.insights_workspace:
            self._refresh_insights_archive_state()
            self.insights_workspace.refresh_if_needed()

    def _refresh_insights_archive_state(self) -> None:
        """Expose the selected private archive to the Insights workspace."""
        mode = self._archive_mode()
        try:
            path = resolve_archive_path(mode, self.archive_path_input.text())
        except ValueError:
            path = None
        if path is None and mode == "disabled":
            path = default_archive_path()
        self.insights_workspace.set_archive_path(
            path,
            collection_enabled=mode != "disabled",
        )

    def _selected_archive_path(self) -> str | None:
        """Resolve the current local-history controls for an export request."""
        path = resolve_archive_path(self._archive_mode(), self.archive_path_input.text())
        return str(path) if path is not None else None

    def _configure_accessibility(self) -> None:
        """Provide semantic labels and a deterministic keyboard focus order."""
        self.setup_status.setAccessibleName("Spotify setup status")
        self.client_id_input.setAccessibleName("Spotify Client ID")
        self.client_id_input.setAccessibleDescription(
            "Client ID copied from the Spotify Developer Dashboard. No Client Secret is needed."
        )
        self.data_combo.setAccessibleName("Data Type")
        self.data_combo.setAccessibleDescription("Spotify data collection to export.")
        self.format_combo.setAccessibleName("Export Format")
        self.format_combo.setAccessibleDescription("File format for exported records.")
        self.time_range_combo.setAccessibleName("Time Range")
        self.time_range_combo.setAccessibleDescription(
            "Time period used by top tracks and top artists exports."
        )
        self.out_dir_input.setAccessibleName("Output Directory")
        self.out_dir_input.setAccessibleDescription("Directory where export files are written.")
        self.output_mode_combo.setAccessibleName("Output Mode")
        self.output_mode_combo.setAccessibleDescription(
            "How existing output files and interrupted exports are handled."
        )
        self.archive_mode_combo.setAccessibleName("Local Insights")
        self.archive_mode_combo.setAccessibleDescription(
            "Choose whether exports build a private on-device history for insights."
        )
        self.archive_path_input.setAccessibleName("SQLite Archive")
        self.archive_path_input.setAccessibleDescription(
            "Advanced custom location for the private SQLite archive."
        )
        self.log_output.setAccessibleName("Activity Log")
        self.log_output.setAccessibleDescription("Setup checks and export progress.")

        focus_order = (
            self.workspace_tabs,
            self.client_id_input,
            self.save_setup_btn,
            self.dashboard_btn,
            self.check_setup_btn,
            self.clear_login_btn,
            self.data_combo,
            self.format_combo,
            self.time_range_combo,
            self.out_dir_input,
            self.output_mode_combo,
            self.archive_mode_combo,
            self.archive_path_input,
            self.export_btn,
            self.cancel_btn,
            self.open_output_btn,
            self.delete_archive_btn,
            self.log_output,
        )
        for widget in focus_order:
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for current, following in pairwise(focus_order):
            QWidget.setTabOrder(current, following)

    def start_export(self) -> None:
        data_type = cast(DataType, self.data_combo.currentData())
        export_format = cast(ExportFormat, self.format_combo.currentData())
        time_range = cast(TimeRange, self.time_range_combo.currentData())
        out_dir = self.out_dir_input.text()
        output_mode = cast(OutputMode, self.output_mode_combo.currentData())
        try:
            archive_path = self._selected_archive_path()
        except ValueError as exc:
            self.append_log(str(exc))
            self.archive_path_input.setFocus()
            return

        req = ExportRequest(
            data_type=data_type,
            format=export_format,
            time_range=time_range,
            out_dir=out_dir,
            output_mode=output_mode,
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

    def save_and_check_setup(self) -> None:
        """Persist the GUI Client ID and validate the complete OAuth setup."""
        try:
            config_path = save_spotify_client_id(self.client_id_input.text())
        except SpotifySetupError as exc:
            self._set_setup_status("Setup needs attention", ready=False)
            self.append_log(str(exc))
            return
        self.append_log(f"Saved local Spotify setup: {config_path}")
        self.check_setup()

    def check_setup(self) -> None:
        """Validate local Spotify setup and present an actionable result."""
        try:
            setup = inspect_spotify_setup()
        except SpotifySetupError as exc:
            self._set_setup_status("Setup needs attention", ready=False)
            self.append_log(f"Setup needs attention: {exc}")
            self.append_log(format_spotify_setup_guide())
            return

        self._set_setup_status("Ready to export", ready=True)
        self.append_log("Spotify setup is ready.")
        self.append_log(f"Automatic callback: {setup.redirect_uri}")
        self.append_log(f"Token cache: {setup.cache_path}")

    def _set_setup_status(self, message: str, *, ready: bool) -> None:
        """Render a compact connection status badge."""
        foreground = "#8af0ad" if ready else "#f5c56b"
        background = "#153a22" if ready else "#3a2b12"
        self.setup_status.setText(message)
        self.setup_status.setStyleSheet(
            f"color: {foreground}; background: {background}; border-radius: 7px; "
            "font-weight: 700; padding: 6px 10px;"
        )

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
        try:
            archive_path = resolve_archive_path(
                self._archive_mode(),
                self.archive_path_input.text(),
            )
        except ValueError as exc:
            self.append_log(str(exc))
            return
        archive_path = archive_path or default_archive_path()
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

    def closeEvent(self, event: QCloseEvent) -> None:
        """Finish background work before destroying its Qt workers."""
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel_export()
            self.worker.wait()
        self.insights_workspace.shutdown()
        super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)

    # Configure app style
    app.setStyle("Fusion")
    app.setStyleSheet(APP_STYLESHEET)

    window = SpotifyExporterGUI()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
