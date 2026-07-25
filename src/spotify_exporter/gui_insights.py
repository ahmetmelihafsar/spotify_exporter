"""Accessible native workspace for private local Spotify insights."""

from pathlib import Path

from loguru import logger
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from spotify_exporter.core import SpotifyExporterCore
from spotify_exporter.gui_overview import OverviewPanel
from spotify_exporter.insight_models import ArchiveOverview


class OverviewWorker(QThread):
    """Load one archive overview without blocking the Qt event loop."""

    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, core: SpotifyExporterCore, archive_path: Path) -> None:
        """Store the shared core and local archive selected by the user."""
        super().__init__()
        self.core = core
        self.archive_path = archive_path

    def run(self) -> None:
        """Read typed overview data on a background thread."""
        try:
            overview = self.core.archive_overview(str(self.archive_path))
        except Exception as exc:
            logger.exception("Could not load the local insights overview")
            self.failed.emit(str(exc))
            return
        self.loaded.emit(overview)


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
        self.refresh_button.clicked.connect(self._request_refresh)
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
        self.browse_page, self.browse_message = self._empty_page(
            "Browse your archive",
            "Search and inspect normalized Spotify records locally.",
        )
        self.changes_page, self.changes_message = self._empty_page(
            "Export changes",
            "Compare archived runs and review additions, removals, and rank movement.",
        )
        self.section_tabs.addTab(self.overview_page, "Overview")
        self.section_tabs.addTab(self.browse_page, "Browse")
        self.section_tabs.addTab(self.changes_page, "Changes")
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

    def refresh_if_needed(self) -> None:
        """Load a newly selected archive once when Insights becomes visible."""
        if self.loaded_path != self.archive_path:
            self._request_refresh()

    def _request_refresh(self) -> None:
        """Request insight loading only for an existing local archive."""
        if (
            self.archive_path is None
            or not self.archive_path.is_file()
            or self.overview_worker is not None
        ):
            return
        self.refresh_button.setEnabled(False)
        self.overview_page.set_message("Loading the private local archive…")
        self.refresh_requested.emit(str(self.archive_path))
        self.overview_worker = OverviewWorker(self.core, self.archive_path)
        self.overview_worker.loaded.connect(self._show_overview)
        self.overview_worker.failed.connect(self._show_overview_error)
        self.overview_worker.finished.connect(self._overview_finished)
        self.overview_worker.start()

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
        self.refresh_button.setEnabled(
            self.archive_path is not None and self.archive_path.is_file()
        )
        self.overview_worker = None

    @staticmethod
    def _empty_page(title: str, message: str) -> tuple[QWidget, QLabel]:
        """Create one keyboard-neutral empty state with semantic text."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addStretch()
        heading = QLabel(title)
        heading.setObjectName("emptyStateTitle")
        body = QLabel(message)
        body.setObjectName("mutedText")
        body.setWordWrap(True)
        body.setAccessibleName(f"{title} status")
        layout.addWidget(heading)
        layout.addWidget(body)
        layout.addStretch()
        return page, body
