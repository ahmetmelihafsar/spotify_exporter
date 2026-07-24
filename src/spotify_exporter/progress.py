"""Structured export progress and cooperative cancellation primitives."""

from collections.abc import Callable
from dataclasses import dataclass
from threading import Event
from typing import Literal

ProgressStage = Literal[
    "authentication",
    "fetching",
    "writing",
    "warning",
    "completed",
    "cancelled",
]


class ExportCancelled(RuntimeError):
    """Raised when an export reaches a cooperative cancellation checkpoint."""


@dataclass(frozen=True)
class ExportProgress:
    """One interface-independent progress update."""

    stage: ProgressStage
    message: str
    dataset: str | None = None
    current: int | None = None
    total: int | None = None
    records: int | None = None


ProgressCallback = Callable[[ExportProgress], None]


class CancellationToken:
    """Thread-safe cooperative cancellation signal shared with fetch loops."""

    def __init__(self) -> None:
        self._event = Event()

    def cancel(self) -> None:
        """Request cancellation."""
        self._event.set()

    @property
    def is_cancelled(self) -> bool:
        """Return whether cancellation has been requested."""
        return self._event.is_set()

    def checkpoint(self) -> None:
        """Raise when cancellation has been requested."""
        if self.is_cancelled:
            raise ExportCancelled("Export cancelled by user.")

    def wait(self, seconds: float) -> None:
        """Wait for a retry delay while remaining immediately cancellable."""
        self._event.wait(max(0.0, seconds))
        self.checkpoint()


def emit_progress(
    callback: ProgressCallback | None,
    *,
    stage: ProgressStage,
    message: str,
    dataset: str | None = None,
    current: int | None = None,
    total: int | None = None,
    records: int | None = None,
) -> None:
    """Emit a structured progress event when a callback is configured."""
    if callback is not None:
        callback(
            ExportProgress(
                stage=stage,
                message=message,
                dataset=dataset,
                current=current,
                total=total,
                records=records,
            )
        )
