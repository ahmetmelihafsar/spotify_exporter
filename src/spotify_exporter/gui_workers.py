"""Background Qt workers for read-only local insight queries."""

from dataclasses import dataclass
from pathlib import Path

from loguru import logger
from PySide6.QtCore import QThread, Signal

from spotify_exporter.core import SpotifyExporterCore
from spotify_exporter.insight_models import RecordSort


@dataclass(frozen=True, slots=True)
class RecordPageRequest:
    """One bounded archive-browser request."""

    query: str = ""
    dataset: str | None = None
    limit: int = 25
    offset: int = 0
    sort: RecordSort = "newest"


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


class RecordPageWorker(QThread):
    """Load one bounded archive page without blocking Qt."""

    loaded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        core: SpotifyExporterCore,
        archive_path: Path,
        request: RecordPageRequest,
    ) -> None:
        """Store the common-core query and selected local archive."""
        super().__init__()
        self.core = core
        self.archive_path = archive_path
        self.request = request

    def run(self) -> None:
        """Read a typed record page on a background thread."""
        try:
            page = self.core.archive_records(
                str(self.archive_path),
                query=self.request.query,
                dataset=self.request.dataset,
                limit=self.request.limit,
                offset=self.request.offset,
                sort=self.request.sort,
            )
        except Exception as exc:
            logger.exception("Could not load the local archive browser")
            self.failed.emit(str(exc))
            return
        self.loaded.emit(page)
