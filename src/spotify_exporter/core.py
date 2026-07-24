from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import spotipy
from loguru import logger

from spotify_exporter.auth import SpotifySetupError, get_spotify_client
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


class SpotifyAuthenticationError(RuntimeError):
    """Raised when a Spotify client cannot be authenticated."""


@dataclass
class ExportRequest:
    """Parameters shared by every Spotify Exporter interface."""

    data_type: DataType
    format: ExportFormat
    time_range: TimeRange = "medium_term"
    out_dir: str = "exports"


class SpotifyExporterCore:
    """Core business logic for exporting Spotify data. Used by all interfaces."""

    def __init__(self) -> None:
        self.sp: spotipy.Spotify | None = None

    def authenticate(self) -> None:
        """Initialize the Spotify client.

        Raises:
            SpotifyAuthenticationError: If Spotify authentication fails.
        """
        try:
            self.sp = get_spotify_client()
        except SpotifySetupError as exc:
            logger.error(f"Spotify setup is invalid: {exc}")
            raise SpotifyAuthenticationError(str(exc)) from exc
        except Exception as exc:
            logger.error(f"Authentication failed: {exc}")
            raise SpotifyAuthenticationError(
                "Could not authenticate with Spotify. Check your credentials and OAuth setup."
            ) from exc

    def is_authenticated(self) -> bool:
        """Return whether this core instance has an authenticated client."""
        return self.sp is not None

    def execute_export(self, req: ExportRequest) -> list[str]:
        """
        Executes the export logic based on the request parameters.
        Returns a list of messages (strings) summarizing the result.
        """
        if not self.is_authenticated():
            self.authenticate()

        sp = self.sp
        assert sp is not None
        messages: list[str] = []

        if req.data_type in ["liked_songs", "all"]:
            self._export_dataset("liked_songs", fetch_liked_songs(sp), req, messages)

        if req.data_type in ["playlists", "all"]:
            playlists = fetch_playlists(sp)
            self._export_dataset("playlists", playlists, req, messages)
            self._export_dataset(
                "playlist_tracks",
                fetch_playlist_tracks(sp, playlists),
                req,
                messages,
            )

        if req.data_type in ["top_tracks", "all"]:
            self._export_dataset(
                f"top_tracks_{req.time_range}",
                fetch_top_items(sp, item_type="tracks", time_range=req.time_range),
                req,
                messages,
            )

        if req.data_type in ["top_artists", "all"]:
            self._export_dataset(
                f"top_artists_{req.time_range}",
                fetch_top_items(sp, item_type="artists", time_range=req.time_range),
                req,
                messages,
            )

        if not messages:
            return ["No tasks to run."]

        messages.append("Export completed successfully!")
        return messages

    @staticmethod
    def _export_dataset(
        name: str,
        data: list[dict[str, Any]],
        req: ExportRequest,
        messages: list[str],
    ) -> None:
        """Export one fetched dataset before moving on to the next one."""
        if not data:
            messages.append(f"No data returned for {name}, skipping.")
            return

        out_path = Path(req.out_dir)

        if req.format in ["csv", "both"]:
            csv_file = str(out_path / f"{name}.csv")
            export_to_csv(data, csv_file)
            messages.append(f"Exported {name} to {csv_file}")

        if req.format in ["json", "both"]:
            json_file = str(out_path / f"{name}.json")
            export_to_json(data, json_file)
            messages.append(f"Exported {name} to {json_file}")
