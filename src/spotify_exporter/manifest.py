"""Export run manifests for traceability and partial-failure reporting."""

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Literal

from spotify_exporter.exporter import export_manifest

ManifestStatus = Literal["running", "completed", "partial", "failed", "cancelled"]


def utc_now() -> str:
    """Return a stable UTC timestamp for manifests and output paths."""
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def application_version() -> str:
    """Return the installed package version without failing in source checkouts."""
    try:
        return version("spotify-exporter")
    except PackageNotFoundError:
        return "0+unknown"


@dataclass
class DatasetManifest:
    """Manifest entry for one exported dataset."""

    records: int
    files: list[str]


@dataclass
class ExportManifest:
    """Mutable state written throughout one export run."""

    request: dict[str, Any]
    output_directory: str
    schema_version: int = 2
    application_version: str = field(default_factory=application_version)
    started_at: str = field(default_factory=utc_now)
    completed_at: str | None = None
    resumed_from: str | None = None
    status: ManifestStatus = "running"
    datasets: dict[str, DatasetManifest] = field(default_factory=dict)
    reports: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def record_dataset(self, name: str, records: int, files: list[str]) -> None:
        """Record one completed dataset."""
        self.datasets[name] = DatasetManifest(records=records, files=files)

    def complete(self) -> None:
        """Mark the run complete or partial according to collected errors."""
        self.status = "partial" if self.errors else "completed"
        self.completed_at = utc_now()

    def fail(self, message: str) -> None:
        """Record a fatal run error."""
        self.errors.append(message)
        self.status = "failed"
        self.completed_at = utc_now()

    def cancel(self, message: str) -> None:
        """Record a user-cancelled run without classifying it as a failure."""
        self.warnings.append(message)
        self.status = "cancelled"
        self.completed_at = utc_now()

    def write(self, path: Path) -> None:
        """Persist the current state atomically."""
        export_manifest(self.as_dict(), str(path))

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""
        return asdict(self)
