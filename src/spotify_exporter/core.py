from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import spotipy
from loguru import logger

from spotify_exporter.auth import SpotifySetupError, get_spotify_client
from spotify_exporter.exporter import export_to_csv, export_to_json
from spotify_exporter.fetcher import (
    PlaylistTracksResult,
    fetch_liked_songs,
    fetch_playlist_tracks,
    fetch_playlists,
    fetch_top_items,
)
from spotify_exporter.manifest import ExportManifest

ExportFormat = Literal["csv", "json", "both"]
DataType = Literal["liked_songs", "playlists", "top_tracks", "top_artists", "all"]
TimeRange = Literal["short_term", "medium_term", "long_term"]
OutputMode = Literal["timestamped", "fail", "overwrite"]


class SpotifyAuthenticationError(RuntimeError):
    """Raised when a Spotify client cannot be authenticated."""


@dataclass
class ExportRequest:
    """Parameters shared by every Spotify Exporter interface."""

    data_type: DataType
    format: ExportFormat
    time_range: TimeRange = "medium_term"
    out_dir: str = "exports"
    output_mode: OutputMode = "timestamped"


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
        """Execute an export and return user-facing result messages."""
        if not self.is_authenticated():
            self.authenticate()

        sp = self.sp
        assert sp is not None
        output_directory = self._prepare_output_directory(req)
        manifest_path = output_directory / "manifest.json"
        manifest = ExportManifest(
            request=asdict(req),
            output_directory=str(output_directory),
        )
        manifest.write(manifest_path)
        messages = [f"Export directory: {output_directory}"]

        try:
            if req.data_type in ["liked_songs", "all"]:
                self._attempt_dataset(
                    "liked_songs",
                    lambda: fetch_liked_songs(sp),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )

            if req.data_type in ["playlists", "all"]:
                playlists = self._attempt_dataset(
                    "playlists",
                    lambda: fetch_playlists(sp),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )
                if playlists is not None:
                    self._attempt_playlist_tracks(
                        sp,
                        playlists,
                        req,
                        output_directory,
                        manifest,
                        manifest_path,
                        messages,
                    )

            if req.data_type in ["top_tracks", "all"]:
                self._attempt_dataset(
                    f"top_tracks_{req.time_range}",
                    lambda: fetch_top_items(
                        sp,
                        item_type="tracks",
                        time_range=req.time_range,
                    ),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )

            if req.data_type in ["top_artists", "all"]:
                self._attempt_dataset(
                    f"top_artists_{req.time_range}",
                    lambda: fetch_top_items(
                        sp,
                        item_type="artists",
                        time_range=req.time_range,
                    ),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )
        except Exception as exc:
            manifest.fail(f"{type(exc).__name__}: {exc}")
            manifest.write(manifest_path)
            raise

        manifest.complete()
        manifest.write(manifest_path)
        messages.append(f"Manifest written to {manifest_path}")
        if manifest.status == "partial":
            messages.append("Export completed with errors; see the manifest for details.")
        else:
            messages.append("Export completed successfully!")
        return messages

    def _attempt_dataset(
        self,
        name: str,
        fetch: Callable[[], list[dict[str, Any]]],
        req: ExportRequest,
        output_directory: Path,
        manifest: ExportManifest,
        manifest_path: Path,
        messages: list[str],
    ) -> list[dict[str, Any]] | None:
        """Fetch and export one dataset, isolating failures during ``all`` runs."""
        try:
            data = fetch()
            self._export_dataset(
                name,
                data,
                req,
                output_directory,
                manifest,
                manifest_path,
                messages,
            )
            return data
        except Exception as exc:
            if req.data_type != "all":
                raise
            message = f"{name} failed: {type(exc).__name__}: {exc}"
            manifest.errors.append(message)
            manifest.write(manifest_path)
            messages.append(message)
            logger.exception(f"Continuing all export after {name} failed")
            return None

    def _attempt_playlist_tracks(
        self,
        sp: spotipy.Spotify,
        playlists: list[dict[str, Any]],
        req: ExportRequest,
        output_directory: Path,
        manifest: ExportManifest,
        manifest_path: Path,
        messages: list[str],
    ) -> None:
        """Fetch playlist tracks while preserving non-fatal access warnings."""
        try:
            result: PlaylistTracksResult = fetch_playlist_tracks(sp, playlists)
            manifest.warnings.extend(result.warnings)
            messages.extend(result.warnings)
            self._export_dataset(
                "playlist_tracks",
                result.records,
                req,
                output_directory,
                manifest,
                manifest_path,
                messages,
            )
        except Exception as exc:
            if req.data_type != "all":
                raise
            message = f"playlist_tracks failed: {type(exc).__name__}: {exc}"
            manifest.errors.append(message)
            manifest.write(manifest_path)
            messages.append(message)
            logger.exception("Continuing all export after playlist_tracks failed")

    @staticmethod
    def _export_dataset(
        name: str,
        data: list[dict[str, Any]],
        req: ExportRequest,
        output_directory: Path,
        manifest: ExportManifest,
        manifest_path: Path,
        messages: list[str],
    ) -> None:
        """Export one fetched dataset before moving on to the next one."""
        if not data:
            messages.append(f"No data returned for {name}, skipping.")
            manifest.record_dataset(name, 0, [])
            manifest.write(manifest_path)
            return

        overwrite = req.output_mode == "overwrite"
        files: list[str] = []

        if req.format in ["csv", "both"]:
            csv_file = str(output_directory / f"{name}.csv")
            export_to_csv(data, csv_file, overwrite=overwrite)
            files.append(csv_file)
            messages.append(f"Exported {name} to {csv_file}")

        if req.format in ["json", "both"]:
            json_file = str(output_directory / f"{name}.json")
            export_to_json(data, json_file, overwrite=overwrite)
            files.append(json_file)
            messages.append(f"Exported {name} to {json_file}")

        manifest.record_dataset(name, len(data), files)
        manifest.write(manifest_path)

    @staticmethod
    def _prepare_output_directory(req: ExportRequest) -> Path:
        """Create the requested safe output directory."""
        root = Path(req.out_dir).expanduser()

        if req.output_mode == "timestamped":
            run_name = datetime.now(UTC).strftime("spotify-export-%Y%m%dT%H%M%S.%fZ")
            output_directory = root / run_name
            output_directory.mkdir(parents=True, exist_ok=False)
            return output_directory

        if req.output_mode == "fail" and root.exists() and any(root.iterdir()):
            raise FileExistsError(
                f"Output directory is not empty: {root}. "
                "Choose timestamped or overwrite output mode."
            )

        root.mkdir(parents=True, exist_ok=True)
        return root
