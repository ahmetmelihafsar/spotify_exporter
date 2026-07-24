"""Consistent retry and quota handling for Spotify Web API calls."""

import time
from collections.abc import Callable
from typing import cast

from loguru import logger
from spotipy.exceptions import SpotifyException

from spotify_exporter.progress import CancellationToken

TRANSIENT_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_RETRY_DELAY_SECONDS = 60.0


class SpotifyQuotaExceeded(RuntimeError):
    """Raised when Spotify reports the developer account's shared quota is exhausted."""


class SpotifyRetryExhausted(RuntimeError):
    """Raised after bounded retries cannot recover a transient Spotify failure."""


def spotify_call[ResultT](
    operation: Callable[[], ResultT],
    *,
    cancellation_token: CancellationToken | None = None,
    max_attempts: int = 4,
    sleep: Callable[[float], None] = time.sleep,
) -> ResultT:
    """Run one Spotify request with bounded, observable transient retries.

    Args:
        operation: Zero-argument API operation.
        cancellation_token: Optional cooperative cancellation signal.
        max_attempts: Total attempts including the initial request.
        sleep: Injectable delay function used by unit tests.

    Returns:
        The successful operation result.

    Raises:
        SpotifyQuotaExceeded: If Spotify reports ``QUOTA_EXCEEDED``.
        SpotifyRetryExhausted: If transient retries are exhausted or would
            require an impractically long in-process wait.
        SpotifyException: For non-transient Spotify failures.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1.")

    for attempt in range(1, max_attempts + 1):
        if cancellation_token is not None:
            cancellation_token.checkpoint()
        try:
            return operation()
        except SpotifyException as exc:
            if _is_quota_exceeded(exc):
                raise SpotifyQuotaExceeded(
                    "Spotify's shared Development Mode quota is exhausted. "
                    "Wait for the quota window to reset, then resume the export."
                ) from exc
            if exc.http_status not in TRANSIENT_STATUSES:
                raise
            if attempt == max_attempts:
                raise SpotifyRetryExhausted(
                    f"Spotify request still failed with HTTP {exc.http_status} "
                    f"after {max_attempts} attempts."
                ) from exc

            delay = _retry_delay(exc, attempt)
            if delay > MAX_RETRY_DELAY_SECONDS:
                raise SpotifyRetryExhausted(
                    f"Spotify requested a {delay:g}-second retry delay. "
                    "Stop now and resume the export later."
                ) from exc
            logger.warning(
                f"Spotify returned HTTP {exc.http_status}; retrying in {delay:g} "
                f"seconds (attempt {attempt + 1}/{max_attempts})."
            )
            if cancellation_token is not None:
                cancellation_token.wait(delay)
            else:
                sleep(delay)

    raise AssertionError("The retry loop must return or raise.")


def _is_quota_exceeded(exc: SpotifyException) -> bool:
    """Return whether a Spotify error represents account-level quota exhaustion."""
    details = f"{exc.reason or ''} {exc.msg or ''}".upper()
    return exc.http_status == 429 and "QUOTA_EXCEEDED" in details


def _retry_delay(exc: SpotifyException, attempt: int) -> float:
    """Choose Retry-After when valid, otherwise exponential backoff."""
    retry_after = cast(object, exc.headers.get("Retry-After"))
    if isinstance(retry_after, (str, int, float)):
        try:
            return max(0.0, float(retry_after))
        except (TypeError, ValueError):
            pass
    return float(2 ** (attempt - 1))
