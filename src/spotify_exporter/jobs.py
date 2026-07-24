"""Thread-safe background export jobs with progress history and cancellation."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock, Semaphore, Thread
from typing import Any, Literal
from uuid import uuid4

from spotify_exporter.core import ExportRequest, SpotifyExporterCore
from spotify_exporter.progress import (
    CancellationToken,
    ExportCancelled,
    ExportProgress,
    ProgressCallback,
)

JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
TERMINAL_JOB_STATUSES = frozenset({"completed", "failed", "cancelled"})
CoreFactory = Callable[[ProgressCallback, CancellationToken], SpotifyExporterCore]


@dataclass(frozen=True)
class JobEvent:
    """One sequenced progress event retained for polling or SSE replay."""

    sequence: int
    timestamp: str
    stage: str
    message: str
    dataset: str | None
    current: int | None
    total: int | None
    records: int | None


@dataclass
class ExportJob:
    """Mutable internal state for one background export."""

    job_id: str
    request: ExportRequest
    cancellation_token: CancellationToken
    status: JobStatus = "queued"
    created_at: str = field(default_factory=lambda: _utc_now())
    started_at: str | None = None
    completed_at: str | None = None
    messages: list[str] = field(default_factory=list)
    error: str | None = None
    events: list[JobEvent] = field(default_factory=list)


class ExportJobManager:
    """Run isolated exporter cores in bounded daemon workers."""

    def __init__(
        self,
        *,
        max_concurrent_jobs: int = 2,
        core_factory: CoreFactory | None = None,
    ) -> None:
        """Initialize a job registry and concurrency boundary."""
        if max_concurrent_jobs < 1:
            raise ValueError("max_concurrent_jobs must be at least 1.")
        self._lock = Lock()
        self._slots = Semaphore(max_concurrent_jobs)
        self._jobs: dict[str, ExportJob] = {}
        self._core_factory = core_factory or _default_core_factory

    def create(self, request: ExportRequest) -> dict[str, Any]:
        """Queue an export and return its initial public snapshot."""
        job = ExportJob(
            job_id=uuid4().hex,
            request=request,
            cancellation_token=CancellationToken(),
        )
        with self._lock:
            self._jobs[job.job_id] = job
        Thread(
            target=self._run,
            args=(job.job_id,),
            name=f"spotify-export-{job.job_id[:8]}",
            daemon=True,
        ).start()
        return self.snapshot(job.job_id)

    def snapshot(self, job_id: str) -> dict[str, Any]:
        """Return a serializable, immutable view of current job state."""
        with self._lock:
            job = self._require(job_id)
            return {
                "job_id": job.job_id,
                "status": job.status,
                "created_at": job.created_at,
                "started_at": job.started_at,
                "completed_at": job.completed_at,
                "request": asdict(job.request),
                "messages": list(job.messages),
                "error": job.error,
                "last_event_sequence": len(job.events),
            }

    def cancel(self, job_id: str) -> dict[str, Any]:
        """Request cooperative cancellation and return updated state."""
        with self._lock:
            job = self._require(job_id)
            if job.status not in TERMINAL_JOB_STATUSES:
                job.cancellation_token.cancel()
                if job.status == "queued":
                    job.status = "cancelled"
                    job.completed_at = _utc_now()
                    self._append_event_locked(
                        job,
                        stage="cancelled",
                        message="Export cancelled before it started.",
                    )
        return self.snapshot(job_id)

    def events_since(self, job_id: str, after: int) -> tuple[list[JobEvent], bool]:
        """Return progress events after a sequence and whether the job is terminal."""
        with self._lock:
            job = self._require(job_id)
            events = [event for event in job.events if event.sequence > max(0, after)]
            return events, job.status in TERMINAL_JOB_STATUSES

    def has_active_jobs(self, *, archive_path: str | None = None) -> bool:
        """Return whether any active job optionally targets an archive path."""
        normalized_archive = (
            Path(archive_path).expanduser().resolve() if archive_path is not None else None
        )
        with self._lock:
            return any(
                job.status not in TERMINAL_JOB_STATUSES
                and (
                    normalized_archive is None
                    or (
                        job.request.archive_path is not None
                        and Path(job.request.archive_path).expanduser().resolve()
                        == normalized_archive
                    )
                )
                for job in self._jobs.values()
            )

    def _run(self, job_id: str) -> None:
        """Execute one queued job after acquiring a bounded worker slot."""
        with self._slots:
            with self._lock:
                job = self._require(job_id)
                if job.status == "cancelled":
                    return
                job.status = "running"
                job.started_at = _utc_now()
            core = self._core_factory(
                lambda progress: self._record_progress(job_id, progress),
                job.cancellation_token,
            )
            try:
                messages = core.execute_export(job.request)
            except ExportCancelled:
                self._finish(job_id, "cancelled", messages=["Export cancelled."])
            except Exception as exc:
                self._finish(
                    job_id,
                    "failed",
                    error=f"{type(exc).__name__}: {exc}",
                )
            else:
                self._finish(job_id, "completed", messages=messages)

    def _record_progress(self, job_id: str, progress: ExportProgress) -> None:
        """Store one core progress callback."""
        with self._lock:
            job = self._require(job_id)
            self._append_event_locked(
                job,
                stage=progress.stage,
                message=progress.message,
                dataset=progress.dataset,
                current=progress.current,
                total=progress.total,
                records=progress.records,
            )

    def _finish(
        self,
        job_id: str,
        status: JobStatus,
        *,
        messages: list[str] | None = None,
        error: str | None = None,
    ) -> None:
        """Set a terminal state exactly once."""
        with self._lock:
            job = self._require(job_id)
            job.status = status
            job.completed_at = _utc_now()
            job.messages = list(messages or [])
            job.error = error
            if error is not None:
                self._append_event_locked(job, stage="failed", message=error)

    def _append_event_locked(
        self,
        job: ExportJob,
        *,
        stage: str,
        message: str,
        dataset: str | None = None,
        current: int | None = None,
        total: int | None = None,
        records: int | None = None,
    ) -> None:
        """Append an event while the registry lock is held."""
        job.events.append(
            JobEvent(
                sequence=len(job.events) + 1,
                timestamp=_utc_now(),
                stage=stage,
                message=message,
                dataset=dataset,
                current=current,
                total=total,
                records=records,
            )
        )

    def _require(self, job_id: str) -> ExportJob:
        """Return a job or raise a stable lookup error."""
        try:
            return self._jobs[job_id]
        except KeyError as exc:
            raise KeyError(f"Unknown export job: {job_id}") from exc


def _default_core_factory(
    progress_callback: ProgressCallback,
    cancellation_token: CancellationToken,
) -> SpotifyExporterCore:
    """Create the production core used by background jobs."""
    return SpotifyExporterCore(
        progress_callback=progress_callback,
        cancellation_token=cancellation_token,
    )


def _utc_now() -> str:
    """Return a stable UTC timestamp."""
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
