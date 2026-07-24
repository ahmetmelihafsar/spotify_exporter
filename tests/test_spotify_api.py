from unittest.mock import MagicMock

import pytest
from spotipy.exceptions import SpotifyException

from spotify_exporter.progress import CancellationToken, ExportCancelled
from spotify_exporter.spotify_api import (
    SpotifyQuotaExceeded,
    SpotifyRetryExhausted,
    spotify_call,
)


def test_rate_limit_uses_retry_after_then_succeeds() -> None:
    operation = MagicMock(
        side_effect=[
            SpotifyException(
                429,
                -1,
                "Too many requests",
                headers={"Retry-After": "2"},
            ),
            {"items": []},
        ]
    )
    delays: list[float] = []

    result = spotify_call(operation, sleep=delays.append)

    assert result == {"items": []}
    assert delays == [2.0]
    assert operation.call_count == 2


def test_account_quota_exhaustion_is_not_retried() -> None:
    operation = MagicMock(
        side_effect=SpotifyException(
            429,
            -1,
            '{"reason":"QUOTA_EXCEEDED"}',
        )
    )

    with pytest.raises(SpotifyQuotaExceeded, match="shared Development Mode quota"):
        spotify_call(operation, sleep=lambda _delay: None)

    operation.assert_called_once_with()


def test_impractically_long_retry_after_returns_resumable_error() -> None:
    operation = MagicMock(
        side_effect=SpotifyException(
            429,
            -1,
            "Too many requests",
            headers={"Retry-After": "300"},
        )
    )

    with pytest.raises(SpotifyRetryExhausted, match="resume the export later"):
        spotify_call(operation, sleep=lambda _delay: None)


def test_transient_server_errors_use_bounded_exponential_backoff() -> None:
    operation = MagicMock(side_effect=SpotifyException(503, -1, "Unavailable"))
    delays: list[float] = []

    with pytest.raises(SpotifyRetryExhausted, match="after 4 attempts"):
        spotify_call(operation, sleep=delays.append)

    assert delays == [1.0, 2.0, 4.0]
    assert operation.call_count == 4


def test_retry_wait_is_immediately_cancellable() -> None:
    token = CancellationToken()
    token.cancel()

    with pytest.raises(ExportCancelled):
        spotify_call(lambda: {"items": []}, cancellation_token=token)

    with pytest.raises(ExportCancelled):
        token.wait(60)
