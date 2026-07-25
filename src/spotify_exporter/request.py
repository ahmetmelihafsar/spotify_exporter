"""Shared typed export request used by every presentation layer."""

from dataclasses import dataclass
from typing import Literal

ExportFormat = Literal["csv", "json", "both"]
DataType = Literal[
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
TimeRange = Literal["short_term", "medium_term", "long_term"]
OutputMode = Literal["timestamped", "fail", "overwrite", "resume"]


@dataclass
class ExportRequest:
    """Parameters shared by every Spotify Exporter interface."""

    data_type: DataType
    format: ExportFormat
    time_range: TimeRange = "medium_term"
    out_dir: str = "exports"
    output_mode: OutputMode = "timestamped"
    archive_path: str | None = None
