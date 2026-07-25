"""Accessible native workspace for private local Spotify insights."""

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from spotify_exporter.core import SpotifyExporterCore
from spotify_exporter.gui_browser import ArchiveBrowserPanel
from spotify_exporter.gui_history import ExportHistoryPanel
from spotify_exporter.gui_overview import OverviewPanel
from spotify_exporter.gui_workers import (
    OverviewWorker,
    RecordPageRequest,
    RecordPageWorker,
    RunChangesWorker,
    RunPageRequest,
    RunPageWorker,
)
from spotify_exporter.insight_models import (
    ArchiveOverview,
    ArchiveRecordPage,
    ExportRunPage,
    RunChanges,
)


class InsightsWorkspace(QWidget):
    """Native Overview, Browse, and Changes workspace for a local archive."""

    go_to_export = Signal()
    refresh_requested = Signal(str)

    def __init__(self, core: SpotifyExporterCore) -> None:
        """Create the accessible insights information architecture."""
        super().__init__()
        self.core = core
        self.archive_path: Path | None = None
        self.collection_enabled = False
        self.loaded_path: Path | None = None
        self.overview_worker: OverviewWorker | None = None
        self.browse_worker: RecordPageWorker | None = None
        self.run_worker: RunPageWorker | None = None
        self.changes_worker: RunChangesWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 8, 4, 4)
        layout.setSpacing(12)

        header = QHBoxLayout()
        heading_layout = QVBoxLayout()
        heading_layout.setSpacing(2)
        title = QLabel("Your Spotify Insights")
        title.setObjectName("sectionTitle")
        subtitle = QLabel(
            "Explore private listening patterns and archive changes without uploading data."
        )
        subtitle.setObjectName("mutedText")
        subtitle.setWordWrap(True)
        heading_layout.addWidget(title)
        heading_layout.addWidget(subtitle)
        header.addLayout(heading_layout, 1)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self._refresh_current_section)
        header.addWidget(self.refresh_button)
        layout.addLayout(header)

        self.archive_status = QLabel()
        self.archive_status.setObjectName("insightsStatus")
        self.archive_status.setWordWrap(True)
        self.archive_status.setAccessibleName("Insights archive status")
        layout.addWidget(self.archive_status)

        self.section_tabs = QTabWidget()
        self.section_tabs.setAccessibleName("Insights sections")
        self.overview_page = OverviewPanel()
        self.browse_page = ArchiveBrowserPanel()
        self.browse_page.page_requested.connect(self._request_record_page)
        self.changes_page = ExportHistoryPanel()
        self.changes_page.run_page_requested.connect(self._request_run_page)
        self.changes_page.changes_requested.connect(self._request_run_changes)
        self.section_tabs.addTab(self.overview_page, "Overview")
        self.section_tabs.addTab(self.browse_page, "Browse")
        self.section_tabs.addTab(self.changes_page, "Changes")
        self.section_tabs.currentChanged.connect(self._on_section_changed)
        layout.addWidget(self.section_tabs, 1)

        self.go_to_export_button = QPushButton("Go to Export")
        self.go_to_export_button.clicked.connect(self.go_to_export.emit)
        layout.addWidget(self.go_to_export_button)
        self.set_archive_path(None, collection_enabled=False)

    def set_archive_path(
        self,
        path: Path | None,
        *,
        collection_enabled: bool,
    ) -> None:
        """Update the local-only archive state shown to the user."""
        path_changed = path != self.archive_path
        self.archive_path = path
        self.collection_enabled = collection_enabled
        if path_changed:
            self.loaded_path = None
            self.browse_page.clear("Loading the selected local archive…")
            self.changes_page.clear("Loading the selected local archive…")
        archive_exists = path is not None and path.is_file()
        self.refresh_button.setEnabled(archive_exists)
        if archive_exists:
            self.archive_status.setText(f"Archive ready · Analysis stays on this device.\n{path}")
            self.go_to_export_button.setVisible(False)
            if path_changed:
                self.overview_page.set_message("Loading the private local archive…")
            return

        self.go_to_export_button.setVisible(True)
        if collection_enabled:
            self.archive_status.setText(
                "No local history yet · Run an export to create this private archive."
            )
        else:
            self.archive_status.setText(
                "Local Insights is off · Enable private on-device history in Export."
            )
        self.overview_page.set_message(
            "Your overview will appear after an export builds local history."
        )
        self.browse_page.clear("Run an export with Local Insights enabled to browse records.")
        self.changes_page.clear(
            "Run an export with Local Insights enabled to inspect change history."
        )

    def refresh_if_needed(self) -> None:
        """Load a newly selected archive once when Insights becomes visible."""
        if self.section_tabs.currentWidget() is self.browse_page:
            if self.browse_page.current_page is None:
                self.browse_page.search()
        elif self.section_tabs.currentWidget() is self.changes_page:
            if self.changes_page.current_page is None:
                self.changes_page.request_first_page()
        elif self.loaded_path != self.archive_path:
            self._request_refresh()

    def _refresh_current_section(self) -> None:
        """Refresh the visible insight destination."""
        if not self._archive_is_available():
            return
        if self.section_tabs.currentWidget() is self.browse_page:
            self.browse_page.search()
            return
        if self.section_tabs.currentWidget() is self.changes_page:
            self.changes_page.request_first_page()
            return
        self._request_refresh()

    def _on_section_changed(self, index: int) -> None:
        """Load a destination lazily when the user opens it."""
        if (
            self.section_tabs.widget(index) is self.browse_page
            and self.browse_page.current_page is None
        ):
            self.browse_page.search()
        if (
            self.section_tabs.widget(index) is self.changes_page
            and self.changes_page.current_page is None
        ):
            self.changes_page.request_first_page()

    def _request_refresh(self) -> None:
        """Request insight loading only for an existing local archive."""
        if not self._archive_is_available() or self.overview_worker is not None:
            return
        assert self.archive_path is not None
        self.refresh_button.setEnabled(False)
        self.overview_page.set_message("Loading the private local archive…")
        self.refresh_requested.emit(str(self.archive_path))
        self.overview_worker = OverviewWorker(self.core, self.archive_path)
        self.overview_worker.loaded.connect(self._show_overview)
        self.overview_worker.failed.connect(self._show_overview_error)
        self.overview_worker.finished.connect(self._overview_finished)
        self.overview_worker.start()

    def _request_record_page(self, result: object) -> None:
        """Run one bounded browser request through the shared core."""
        if not isinstance(result, RecordPageRequest):
            self.browse_page.set_error("The browser produced an unexpected request.")
            return
        if not self._archive_is_available() or self.browse_worker is not None:
            return
        assert self.archive_path is not None
        self.refresh_button.setEnabled(False)
        self.browse_page.set_loading()
        self.refresh_requested.emit(str(self.archive_path))
        self.browse_worker = RecordPageWorker(self.core, self.archive_path, result)
        self.browse_worker.loaded.connect(self._show_record_page)
        self.browse_worker.failed.connect(self.browse_page.set_error)
        self.browse_worker.finished.connect(self._browse_finished)
        self.browse_worker.start()

    def _request_run_page(self, result: object) -> None:
        """Run one bounded export-history request through the core."""
        if not isinstance(result, RunPageRequest):
            self.changes_page.set_run_error("The history view produced an unexpected request.")
            return
        if not self._archive_is_available() or self.run_worker is not None:
            return
        assert self.archive_path is not None
        self.refresh_button.setEnabled(False)
        self.changes_page.set_runs_loading()
        self.refresh_requested.emit(str(self.archive_path))
        self.run_worker = RunPageWorker(self.core, self.archive_path, result)
        self.run_worker.loaded.connect(self._show_run_page)
        self.run_worker.failed.connect(self.changes_page.set_run_error)
        self.run_worker.finished.connect(self._run_page_finished)
        self.run_worker.start()

    def _request_run_changes(self, run_id: str) -> None:
        """Compare one selected local run on a background thread."""
        if not self._archive_is_available() or self.changes_worker is not None:
            return
        assert self.archive_path is not None
        self.refresh_button.setEnabled(False)
        self.changes_page.set_changes_loading()
        self.changes_worker = RunChangesWorker(self.core, self.archive_path, run_id)
        self.changes_worker.loaded.connect(self._show_run_changes)
        self.changes_worker.failed.connect(self.changes_page.set_changes_error)
        self.changes_worker.finished.connect(self._run_changes_finished)
        self.changes_worker.start()

    def _show_record_page(self, result: object) -> None:
        """Render a typed browser page returned by the core."""
        if not isinstance(result, ArchiveRecordPage):
            self.browse_page.set_error("The archive returned an unexpected record page.")
            return
        self.browse_page.set_page(result)

    def _browse_finished(self) -> None:
        """Restore browser controls after a background page read."""
        self.browse_worker = None
        self._update_refresh_button()

    def _show_run_page(self, result: object) -> None:
        """Render a typed export-history page."""
        if not isinstance(result, ExportRunPage):
            self.changes_page.set_run_error("The archive returned an unexpected run page.")
            return
        self.changes_page.set_run_page(result)

    def _show_run_changes(self, result: object) -> None:
        """Render typed changes for the selected export run."""
        if not isinstance(result, RunChanges):
            self.changes_page.set_changes_error("The archive returned an unexpected comparison.")
            return
        self.changes_page.set_changes(result)

    def _run_page_finished(self) -> None:
        """Restore controls after loading export history."""
        self.run_worker = None
        self._update_refresh_button()

    def _run_changes_finished(self) -> None:
        """Restore controls after comparing a run."""
        self.changes_worker = None
        self._update_refresh_button()

    def _show_overview(self, result: object) -> None:
        """Render a successfully loaded typed overview."""
        if not isinstance(result, ArchiveOverview):
            self._show_overview_error("The archive returned an unexpected overview result.")
            return
        self.loaded_path = Path(result.archive_path)
        self.overview_page.set_overview(result)

    def _show_overview_error(self, message: str) -> None:
        """Render an actionable local archive read error."""
        self.loaded_path = None
        self.archive_status.setText("Archive could not be read · No data was uploaded or changed.")
        self.overview_page.set_message(f"Could not load insights: {message}")

    def _overview_finished(self) -> None:
        """Restore controls after background overview loading."""
        self.overview_worker = None
        self._update_refresh_button()

    def _update_refresh_button(self) -> None:
        """Enable refresh only when an archive is ready and no read is active."""
        self.refresh_button.setEnabled(
            self.archive_path is not None
            and self.archive_path.is_file()
            and self.overview_worker is None
            and self.browse_worker is None
            and self.run_worker is None
            and self.changes_worker is None
        )

    def _archive_is_available(self) -> bool:
        """Detect a missing archive and replace stale content with an empty state."""
        if self.archive_path is not None and self.archive_path.is_file():
            return True
        self.set_archive_path(
            self.archive_path,
            collection_enabled=self.collection_enabled,
        )
        return False

    def shutdown(self) -> None:
        """Wait for local read workers before Qt destroys their objects."""
        workers = (
            self.overview_worker,
            self.browse_worker,
            self.run_worker,
            self.changes_worker,
        )
        for worker in workers:
            if worker is not None and worker.isRunning():
                worker.requestInterruption()
                worker.wait()
