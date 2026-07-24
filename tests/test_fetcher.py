from unittest.mock import MagicMock

import pytest
from spotipy.exceptions import SpotifyException

from spotify_exporter.fetcher import (
    fetch_liked_songs,
    fetch_playlist_tracks,
    fetch_playlists,
    fetch_top_items,
    iter_playlist_tracks,
)
from spotify_exporter.progress import CancellationToken, ExportCancelled


def _track(track_id: str, name: str) -> dict[str, object]:
    return {
        "id": track_id,
        "name": name,
        "type": "track",
        "artists": [{"name": "Artist"}],
        "album": {"name": "Album"},
        "duration_ms": 123,
        "popularity": 42,
        "external_urls": {"spotify": f"https://open.spotify.com/track/{track_id}"},
    }


def test_liked_songs_are_paginated_and_simplified() -> None:
    first_page = {
        "items": [{"added_at": "2026-01-01", "track": _track("one", "First")}],
        "next": "next-page",
    }
    second_page = {
        "items": [{"added_at": "2026-01-02", "track": _track("two", "Second")}],
        "next": None,
    }
    spotify = MagicMock()
    spotify.current_user_saved_tracks.return_value = first_page
    spotify.next.return_value = second_page

    tracks = fetch_liked_songs(spotify)

    assert [track["id"] for track in tracks] == ["one", "two"]
    assert tracks[0]["artists"] == "Artist"
    spotify.current_user_saved_tracks.assert_called_once_with(limit=50)
    spotify.next.assert_called_once_with(first_page)


def test_playlist_tracks_preserve_positions_across_pages() -> None:
    first_page = {
        "items": [
            {
                "added_at": "2026-01-01",
                "added_by": {"id": "user-1"},
                "is_local": False,
                "track": _track("one", "First"),
            },
            {"track": None},
        ],
        "next": "next-page",
    }
    second_page = {
        "items": [
            {
                "added_at": "2026-01-03",
                "added_by": None,
                "is_local": True,
                "item": _track("two", "Second"),
            }
        ],
        "next": None,
    }
    spotify = MagicMock()
    spotify.playlist_items.return_value = first_page
    spotify.next.return_value = second_page
    playlists = [
        {
            "id": "playlist-1",
            "name": "Road Trip",
            "owner": "Ada",
            "url": "https://open.spotify.com/playlist/playlist-1",
        }
    ]

    result = fetch_playlist_tracks(spotify, playlists)
    tracks = result.records

    assert [track["track_id"] for track in tracks] == ["one", "two"]
    assert [track["position"] for track in tracks] == [1, 3]
    assert tracks[1]["added_by"] == ""
    spotify.playlist_items.assert_called_once_with(
        "playlist-1",
        limit=50,
        additional_types=("track",),
    )
    spotify.next.assert_called_once_with(first_page)
    assert result.warnings == []


def test_playlists_support_current_items_summary_shape() -> None:
    spotify = MagicMock()
    spotify.current_user_playlists.return_value = {
        "items": [
            {
                "id": "playlist-1",
                "name": "Owned",
                "owner": {"id": "user-1", "display_name": "Ada"},
                "items": {"total": 12},
                "collaborative": True,
                "public": False,
                "external_urls": {"spotify": "https://open.spotify.com/playlist/playlist-1"},
            }
        ],
        "next": None,
    }

    playlists = fetch_playlists(spotify)

    assert playlists[0]["tracks_total"] == 12
    assert playlists[0]["owner_id"] == "user-1"
    assert playlists[0]["collaborative"] is True


def test_playlist_tracks_skip_inaccessible_playlist_and_continue() -> None:
    spotify = MagicMock()
    spotify.playlist_items.side_effect = [
        SpotifyException(403, -1, "Forbidden"),
        {"items": [{"track": _track("two", "Second")}], "next": None},
    ]
    playlists = [
        {"id": "blocked", "name": "Blocked", "tracks_total": 1},
        {"id": "available", "name": "Available", "tracks_total": 1},
    ]

    result = fetch_playlist_tracks(spotify, playlists)

    assert [track["track_id"] for track in result.records] == ["two"]
    assert len(result.warnings) == 1
    assert "Blocked" in result.warnings[0]
    assert "HTTP 403" in result.warnings[0]


def test_playlist_track_stream_honors_cancellation() -> None:
    spotify = MagicMock()
    spotify.playlist_items.return_value = {
        "items": [{"track": _track("one", "First")}, {"track": _track("two", "Second")}],
        "next": None,
    }
    token = CancellationToken()
    stream = iter_playlist_tracks(
        spotify,
        [{"id": "playlist-1", "name": "Owned", "tracks_total": 2}],
        cancellation_token=token,
    )

    assert next(stream)["track_id"] == "one"
    token.cancel()

    with pytest.raises(ExportCancelled):
        next(stream)


def test_top_items_reject_unknown_item_type() -> None:
    with pytest.raises(ValueError, match="item_type"):
        fetch_top_items(MagicMock(), item_type="albums")
