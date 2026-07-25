"""Background Qt workers for read-only local insight queries."""

from dataclasses import dataclass
from pathlib import Path

from loguru import logger
from PySide6.QtCore import QThread, Signal

from spotify_exporter.core import SpotifyExporterCore
from spotify_exporter.insight_models import LinkFilter, RecordKind, RecordSort


@dataclass(frozen=True, slots=True)
class RecordPageRequest:
    """One bounded archive-browser request."""

    query: str = ""
    dataset: str | None = None
    kind: RecordKind | None = None
    link: LinkFilter = "any"
    limit: int = 25
    offset: int = 0
    sort: RecordSort = "newest"


@dataclass(frozen=True, slots=True)
class RunPageRequest:
    """One bounded export-history request."""

    limit: int = 25
    offset: int = 0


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
            logger.warning(
                "Local insights overview failed ({error_type})",
                error_type=type(exc).__name__,
            )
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
                kind=self.request.kind,
                link=self.request.link,
                limit=self.request.limit,
                offset=self.request.offset,
                sort=self.request.sort,
            )
        except Exception as exc:
            logger.warning(
                "Local archive browser failed ({error_type})",
                error_type=type(exc).__name__,
            )
            self.failed.emit(str(exc))
            return
        self.loaded.emit(page)


class RunPageWorker(QThread):
    """Load one bounded export-run page without blocking Qt."""

    loaded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        core: SpotifyExporterCore,
        archive_path: Path,
        request: RunPageRequest,
    ) -> None:
        """Store the common-core history query."""
        super().__init__()
        self.core = core
        self.archive_path = archive_path
        self.request = request

    def run(self) -> None:
        """Read a typed run page on a background thread."""
        try:
            page = self.core.archive_runs(
                str(self.archive_path),
                limit=self.request.limit,
                offset=self.request.offset,
            )
        except Exception as exc:
            logger.warning(
                "Local export history failed ({error_type})",
                error_type=type(exc).__name__,
            )
            self.failed.emit(str(exc))
            return
        self.loaded.emit(page)


class RunChangesWorker(QThread):
    """Load typed changes for one archived export run."""

    loaded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        core: SpotifyExporterCore,
        archive_path: Path,
        run_id: str,
    ) -> None:
        """Store the common-core comparison query."""
        super().__init__()
        self.core = core
        self.archive_path = archive_path
        self.run_id = run_id

    def run(self) -> None:
        """Compare one run with preceding local snapshots."""
        try:
            changes = self.core.archive_run_changes(
                str(self.archive_path),
                self.run_id,
            )
        except Exception as exc:
            logger.warning(
                "Local export changes failed ({error_type})",
                error_type=type(exc).__name__,
            )
            self.failed.emit(str(exc))
            return
        self.loaded.emit(changes)
