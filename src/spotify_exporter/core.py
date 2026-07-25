from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import spotipy
from loguru import logger

from spotify_exporter.archive import ArchiveRunStatus, ArchiveStore
from spotify_exporter.auth import SpotifySetupError, get_spotify_client
from spotify_exporter.exporter import export_records, load_export_records
from spotify_exporter.fetcher import (
    fetch_followed_artists,
    fetch_liked_songs,
    fetch_playlists,
    fetch_recently_played,
    fetch_saved_albums,
    fetch_saved_audiobooks,
    fetch_saved_episodes,
    fetch_saved_shows,
    fetch_top_items,
    iter_playlist_tracks,
)
from spotify_exporter.insight_models import (
    ArchiveOverview,
    ArchiveRecordPage,
    ExportRunPage,
    LinkFilter,
    RecordKind,
    RecordSort,
    RunChanges,
)
from spotify_exporter.insights import ArchiveInsights, generate_archive_reports
from spotify_exporter.manifest import ExportManifest
from spotify_exporter.progress import (
    CancellationToken,
    ExportCancelled,
    ProgressCallback,
    ProgressStage,
    emit_progress,
)
from spotify_exporter.request import ExportRequest
from spotify_exporter.resume import ResumeDataset, ResumeError, load_resume_state


class SpotifyAuthenticationError(RuntimeError):
    """Raised when a Spotify client cannot be authenticated."""


class SpotifyExporterCore:
    """Core business logic for exporting Spotify data. Used by all interfaces."""

    def __init__(
        self,
        *,
        progress_callback: ProgressCallback | None = None,
        cancellation_token: CancellationToken | None = None,
    ) -> None:
        """Initialize an isolated exporter with optional interface controls."""
        self.sp: spotipy.Spotify | None = None
        self.progress_callback = progress_callback
        self.cancellation_token = cancellation_token or CancellationToken()
        self.archive: ArchiveStore | None = None
        self.archive_run_id: str | None = None
        self.resume_datasets: dict[str, ResumeDataset] = {}

    def authenticate(self) -> None:
        """Initialize the Spotify client.

        Raises:
            SpotifyAuthenticationError: If Spotify authentication fails.
        """
        self._checkpoint()
        self._emit("authentication", "Authenticating with Spotify.")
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
        self._emit("authentication", "Spotify authentication completed.")

    def is_authenticated(self) -> bool:
        """Return whether this core instance has an authenticated client."""
        return self.sp is not None

    def archive_overview(self, archive_path: str) -> ArchiveOverview:
        """Return typed local insights without contacting Spotify."""
        with ArchiveInsights(Path(archive_path)) as insights:
            return insights.overview()

    def archive_records(
        self,
        archive_path: str,
        *,
        query: str = "",
        dataset: str | None = None,
        kind: RecordKind | None = None,
        link: LinkFilter = "any",
        limit: int = 50,
        offset: int = 0,
        sort: RecordSort = "newest",
    ) -> ArchiveRecordPage:
        """Return one bounded page of local archive records."""
        with ArchiveInsights(Path(archive_path)) as insights:
            return insights.record_page(
                query=query,
                dataset=dataset,
                kind=kind,
                link=link,
                limit=limit,
                offset=offset,
                sort=sort,
            )

    def archive_runs(self, archive_path: str, *, limit: int = 25, offset: int = 0) -> ExportRunPage:
        """Return one bounded page of local export history."""
        with ArchiveInsights(Path(archive_path)) as insights:
            return insights.run_page(limit=limit, offset=offset)

    def archive_run_changes(self, archive_path: str, run_id: str) -> RunChanges:
        """Return typed changes for one local export run."""
        with ArchiveInsights(Path(archive_path)) as insights:
            return insights.run_changes(run_id)

    def execute_export(self, req: ExportRequest) -> list[str]:
        """Execute an export and return user-facing result messages."""
        if not self.is_authenticated():
            self.authenticate()

        sp = self.sp
        assert sp is not None
        output_directory = self._prepare_output_directory(req)
        manifest_path = output_directory / "manifest.json"
        self.resume_datasets = {}
        resumed_from: str | None = None
        if req.output_mode == "resume":
            resume_state = load_resume_state(manifest_path, asdict(req))
            self.resume_datasets = resume_state.datasets
            resumed_from = resume_state.started_at
        manifest = ExportManifest(
            request=asdict(req),
            output_directory=str(output_directory),
            resumed_from=resumed_from,
        )
        manifest.write(manifest_path)
        messages = [f"Export directory: {output_directory}"]
        if resumed_from is not None:
            messages.append(f"Resuming export started at {resumed_from}.")

        try:
            self._start_archive(req, output_directory, messages)
            if req.data_type in ["liked_songs", "all"]:
                self._attempt_dataset(
                    "liked_songs",
                    lambda: fetch_liked_songs(
                        sp,
                        cancellation_token=self.cancellation_token,
                    ),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )

            if req.data_type in ["playlists", "all"]:
                playlists = self._attempt_dataset(
                    "playlists",
                    lambda: fetch_playlists(
                        sp,
                        cancellation_token=self.cancellation_token,
                    ),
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
                        cancellation_token=self.cancellation_token,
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
                        cancellation_token=self.cancellation_token,
                    ),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )

            if req.data_type in ["recently_played", "all"]:
                self._attempt_dataset(
                    "recently_played",
                    lambda: fetch_recently_played(
                        sp,
                        after_ms=(
                            self.archive.recent_played_after_ms()
                            if self.archive is not None
                            else None
                        ),
                        cancellation_token=self.cancellation_token,
                    ),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )

            if req.data_type in ["saved_albums", "all"]:
                self._attempt_dataset(
                    "saved_albums",
                    lambda: fetch_saved_albums(
                        sp,
                        cancellation_token=self.cancellation_token,
                    ),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )

            if req.data_type in ["followed_artists", "all"]:
                self._attempt_dataset(
                    "followed_artists",
                    lambda: fetch_followed_artists(
                        sp,
                        cancellation_token=self.cancellation_token,
                    ),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )

            if req.data_type in ["saved_shows", "all"]:
                self._attempt_dataset(
                    "saved_shows",
                    lambda: fetch_saved_shows(
                        sp,
                        cancellation_token=self.cancellation_token,
                    ),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )

            if req.data_type in ["saved_episodes", "all"]:
                self._attempt_dataset(
                    "saved_episodes",
                    lambda: fetch_saved_episodes(
                        sp,
                        cancellation_token=self.cancellation_token,
                    ),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )

            if req.data_type in ["saved_audiobooks", "all"]:
                self._attempt_dataset(
                    "saved_audiobooks",
                    lambda: fetch_saved_audiobooks(
                        sp,
                        cancellation_token=self.cancellation_token,
                    ),
                    req,
                    output_directory,
                    manifest,
                    manifest_path,
                    messages,
                )
        except (ExportCancelled, KeyboardInterrupt):
            message = "Export cancelled by user."
            manifest.cancel(message)
            manifest.write(manifest_path)
            self._emit("cancelled", message)
            try:
                self._finish_archive("cancelled")
            finally:
                self._close_archive()
            raise
        except Exception as exc:
            manifest.fail(f"{type(exc).__name__}: {exc}")
            manifest.write(manifest_path)
            try:
                self._finish_archive("failed")
            finally:
                self._close_archive()
            raise

        manifest.complete()
        self._finish_archive(manifest.status)
        self._write_archive_reports(output_directory, manifest, messages)
        manifest.write(manifest_path)
        messages.append(f"Manifest written to {manifest_path}")
        if manifest.status == "partial":
            messages.append("Export completed with errors; see the manifest for details.")
        else:
            messages.append("Export completed successfully!")
        self._emit("completed", messages[-1])
        self._close_archive()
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
        resumed = self._restore_dataset(
            name,
            manifest,
            manifest_path,
            messages,
        )
        if resumed is not None:
            return resumed
        try:
            self._checkpoint()
            self._emit("fetching", f"Fetching {name}.", dataset=name)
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
        except ExportCancelled:
            raise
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
        if (
            self._restore_dataset(
                "playlist_tracks",
                manifest,
                manifest_path,
                messages,
            )
            is not None
        ):
            return
        warnings: list[str] = []
        try:
            records = iter_playlist_tracks(
                sp,
                playlists,
                warnings=warnings,
                progress_callback=self.progress_callback,
                cancellation_token=self.cancellation_token,
            )
            self._export_dataset(
                "playlist_tracks",
                records,
                req,
                output_directory,
                manifest,
                manifest_path,
                messages,
            )
            manifest.warnings.extend(warnings)
            messages.extend(warnings)
            manifest.write(manifest_path)
        except ExportCancelled:
            raise
        except Exception as exc:
            if req.data_type != "all":
                raise
            message = f"playlist_tracks failed: {type(exc).__name__}: {exc}"
            manifest.errors.append(message)
            manifest.write(manifest_path)
            messages.append(message)
            logger.exception("Continuing all export after playlist_tracks failed")

    def _export_dataset(
        self,
        name: str,
        data: Iterable[dict[str, Any]],
        req: ExportRequest,
        output_directory: Path,
        manifest: ExportManifest,
        manifest_path: Path,
        messages: list[str],
    ) -> None:
        """Export one fetched dataset before moving on to the next one."""
        self._checkpoint()
        self._emit("writing", f"Writing {name}.", dataset=name)
        records = data
        if self.archive is not None and self.archive_run_id is not None:
            records = self.archive.capture_dataset(self.archive_run_id, name, records)
        result = export_records(
            records,
            output_directory / name,
            include_csv=req.format in ["csv", "both"],
            include_json=req.format in ["json", "both"],
            overwrite=req.output_mode == "overwrite",
        )

        if result.records == 0:
            messages.append(f"No data returned for {name}, skipping.")
            manifest.record_dataset(name, 0, [])
            manifest.write(manifest_path)
            self._emit(
                "completed",
                f"No data returned for {name}.",
                dataset=name,
                records=0,
            )
            return

        for output_file in result.files:
            messages.append(f"Exported {name} to {output_file}")

        manifest.record_dataset(name, result.records, result.files)
        manifest.write(manifest_path)
        self._emit(
            "completed",
            f"Exported {result.records} records for {name}.",
            dataset=name,
            records=result.records,
        )

    def _checkpoint(self) -> None:
        """Stop at a safe boundary when cancellation has been requested."""
        self.cancellation_token.checkpoint()

    def _emit(
        self,
        stage: ProgressStage,
        message: str,
        *,
        dataset: str | None = None,
        records: int | None = None,
    ) -> None:
        """Send one structured update to the active presentation layer."""
        emit_progress(
            self.progress_callback,
            stage=stage,
            message=message,
            dataset=dataset,
            records=records,
        )

    def _start_archive(
        self,
        req: ExportRequest,
        output_directory: Path,
        messages: list[str],
    ) -> None:
        """Open the optional persistent archive and start a run."""
        if req.archive_path is None:
            return
        archive = ArchiveStore(Path(req.archive_path))
        self.archive = archive
        self.archive_run_id = archive.begin_run(asdict(req), str(output_directory))
        messages.append(f"SQLite archive: {archive.path}")

    def _finish_archive(self, status: ArchiveRunStatus) -> None:
        """Finish the active archive run if one exists."""
        if self.archive is not None and self.archive_run_id is not None:
            self.archive.finish_run(self.archive_run_id, status)

    def _close_archive(self) -> None:
        """Close and forget the active archive connection."""
        if self.archive is not None:
            self.archive.close()
        self.archive = None
        self.archive_run_id = None

    def _write_archive_reports(
        self,
        output_directory: Path,
        manifest: ExportManifest,
        messages: list[str],
    ) -> None:
        """Create local comparison and insight artifacts for an archived run."""
        if self.archive is None or self.archive_run_id is None:
            return
        try:
            reports = generate_archive_reports(
                self.archive.path,
                output_directory,
                self.archive_run_id,
                list(manifest.datasets),
            )
        except Exception as exc:
            warning = f"Archive reports could not be generated: {type(exc).__name__}: {exc}"
            manifest.warnings.append(warning)
            messages.append(warning)
            logger.exception(warning)
            return
        manifest.reports.extend(reports)
        messages.extend(f"Generated local report: {report}" for report in reports)

    def _restore_dataset(
        self,
        name: str,
        manifest: ExportManifest,
        manifest_path: Path,
        messages: list[str],
    ) -> list[dict[str, Any]] | None:
        """Restore one completed dataset from a validated resume checkpoint."""
        checkpoint = self.resume_datasets.get(name)
        if checkpoint is None:
            return None
        records = load_export_records(checkpoint.files)
        if len(records) != checkpoint.records:
            raise ResumeError(
                f"Cannot resume {name}: expected {checkpoint.records} records "
                f"but loaded {len(records)}."
            )
        if self.archive is not None and self.archive_run_id is not None:
            records = list(
                self.archive.capture_dataset(
                    self.archive_run_id,
                    name,
                    records,
                )
            )
        manifest.record_dataset(name, checkpoint.records, checkpoint.files)
        manifest.write(manifest_path)
        message = f"Resumed completed dataset {name} ({checkpoint.records} records)."
        messages.append(message)
        self._emit(
            "completed",
            message,
            dataset=name,
            records=checkpoint.records,
        )
        return records

    @staticmethod
    def _prepare_output_directory(req: ExportRequest) -> Path:
        """Create the requested safe output directory."""
        root = Path(req.out_dir).expanduser()

        if req.output_mode == "resume":
            if not root.is_dir():
                raise FileNotFoundError(f"Resume output directory does not exist: {root}.")
            return root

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
