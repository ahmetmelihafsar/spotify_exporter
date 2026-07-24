from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import spotipy
from loguru import logger

from spotify_exporter.auth import get_spotify_client
from spotify_exporter.exporter import export_to_csv, export_to_json
from spotify_exporter.fetcher import (
    fetch_liked_songs,
    fetch_playlist_tracks,
    fetch_playlists,
    fetch_top_items,
)

ExportFormat = Literal["csv", "json", "both"]
DataType = Literal["liked_songs", "playlists", "top_tracks", "top_artists", "all"]
TimeRange = Literal["short_term", "medium_term", "long_term"]


@dataclass
class ExportRequest:
    data_type: DataType
    format: ExportFormat
    time_range: TimeRange = "medium_term"
    out_dir: str = "exports"


class SpotifyExporterCore:
    """Core business logic for exporting Spotify data. Used by all interfaces."""

    def __init__(self) -> None:
        self.sp: spotipy.Spotify | None = None

    def authenticate(self) -> bool:
        """Initializes the Spotify client. Returns True if successful."""
        try:
            self.sp = get_spotify_client()
            return True
        except Exception as e:
            logger.error(f"Authentication failed: {e}")
            return False

    def is_authenticated(self) -> bool:
        return self.sp is not None

    def execute_export(self, req: ExportRequest) -> list[str]:
        """
        Executes the export logic based on the request parameters.
        Returns a list of messages (strings) summarizing the result.
        """
        if not self.is_authenticated():
            if not self.authenticate():
                return ["Error: Could not authenticate with Spotify."]

        # Make type checker happy
        sp: spotipy.Spotify = self.sp  # type: ignore

        tasks: list[tuple[str, list[dict[str, Any]]]] = []
        messages: list[str] = []

        if req.data_type in ["liked_songs", "all"]:
            tasks.append(("liked_songs", fetch_liked_songs(sp)))

        if req.data_type in ["playlists", "all"]:
            playlists = fetch_playlists(sp)
            tasks.append(("playlists", playlists))
            tasks.append(("playlist_tracks", fetch_playlist_tracks(sp, playlists)))

        if req.data_type in ["top_tracks", "all"]:
            tasks.append(
                (
                    f"top_tracks_{req.time_range}",
                    fetch_top_items(sp, item_type="tracks", time_range=req.time_range),
                )
            )

        if req.data_type in ["top_artists", "all"]:
            tasks.append(
                (
                    f"top_artists_{req.time_range}",
                    fetch_top_items(sp, item_type="artists", time_range=req.time_range),
                )
            )

        if not tasks:
            return ["No tasks to run."]

        for name, data in tasks:
            if not data:
                messages.append(f"No data returned for {name}, skipping.")
                continue

            out_path = Path(req.out_dir)

            if req.format in ["csv", "both"]:
                csv_file = str(out_path / f"{name}.csv")
                export_to_csv(data, csv_file)
                messages.append(f"Exported {name} to {csv_file}")

            if req.format in ["json", "both"]:
                json_file = str(out_path / f"{name}.json")
                export_to_json(data, json_file)
                messages.append(f"Exported {name} to {json_file}")

        messages.append("Export completed successfully!")
        return messages
