"""Typed read models for local archive insights and browsing."""

from dataclasses import dataclass
from typing import Any, Literal

RecordSort = Literal["newest", "oldest", "dataset"]
RecordKind = Literal[
    "track",
    "artist",
    "album",
    "playlist",
    "show",
    "episode",
    "audiobook",
    "other",
]
LinkFilter = Literal["any", "available", "missing"]


@dataclass(frozen=True, slots=True)
class DatasetCount:
    """Count of retained records for one normalized dataset."""

    dataset: str
    records: int


@dataclass(frozen=True, slots=True)
class RankedPlay:
    """Named track or artist with an archived play count."""

    name: str
    plays: int


@dataclass(frozen=True, slots=True)
class TimeBucket:
    """One labeled listening-time bucket."""

    label: str
    plays: int


@dataclass(frozen=True, slots=True)
class ListeningOverview:
    """Typed listening metrics derived from archived recent plays."""

    total_plays: int
    unique_tracks: int
    first_played_at: str | None
    latest_played_at: str | None
    repeat_ratio: float
    estimated_listening_hours: float
    top_tracks: tuple[RankedPlay, ...]
    top_artists: tuple[RankedPlay, ...]
    plays_by_hour: tuple[TimeBucket, ...]
    plays_by_weekday: tuple[TimeBucket, ...]


@dataclass(frozen=True, slots=True)
class ArchiveOverview:
    """Typed high-level statistics for one local archive."""

    generated_at: str
    archive_path: str
    dataset_counts: tuple[DatasetCount, ...]
    listening: ListeningOverview


@dataclass(frozen=True, slots=True)
class ArchiveRecordItem:
    """One current normalized record retained in the archive."""

    dataset: str
    record_key: str
    record: dict[str, Any]
    first_seen_at: str
    last_seen_at: str
    last_run_id: str


@dataclass(frozen=True, slots=True)
class ArchiveRecordPage:
    """Bounded page of current archive records."""

    items: tuple[ArchiveRecordItem, ...]
    total: int
    offset: int
    limit: int
    datasets: tuple[str, ...]

    @property
    def has_next(self) -> bool:
        """Return whether another page follows this one."""
        return self.offset + len(self.items) < self.total


@dataclass(frozen=True, slots=True)
class ExportRunItem:
    """One export run recorded by the local archive."""

    run_id: str
    started_at: str
    completed_at: str | None
    status: str
    output_directory: str
    request: dict[str, Any]
    datasets: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ExportRunPage:
    """Bounded chronological page of archived export runs."""

    items: tuple[ExportRunItem, ...]
    total: int
    offset: int
    limit: int

    @property
    def has_next(self) -> bool:
        """Return whether another run page follows this one."""
        return self.offset + len(self.items) < self.total


@dataclass(frozen=True, slots=True)
class RankingChange:
    """Rank movement for one track or artist."""

    item_id: str | None
    name: str | None
    before: int | None
    after: int | None


@dataclass(frozen=True, slots=True)
class DatasetChanges:
    """Typed change details for one dataset in an export run."""

    dataset: str
    previous_run_id: str | None
    added_count: int
    removed_count: int
    updated_count: int
    ranking_change_count: int
    added: tuple[dict[str, Any], ...]
    removed: tuple[dict[str, Any], ...]
    updated: tuple[dict[str, Any], ...]
    ranking_changes: tuple[RankingChange, ...]


@dataclass(frozen=True, slots=True)
class RunChanges:
    """Typed comparison between one run and prior dataset snapshots."""

    run_id: str
    run_started_at: str
    run_status: str
    datasets: tuple[DatasetChanges, ...]
