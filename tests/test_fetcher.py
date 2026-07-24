from unittest.mock import MagicMock

import pytest

from spotify_exporter.fetcher import (
    fetch_liked_songs,
    fetch_playlist_tracks,
    fetch_top_items,
)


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
                "track": _track("two", "Second"),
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

    tracks = fetch_playlist_tracks(spotify, playlists)

    assert [track["track_id"] for track in tracks] == ["one", "two"]
    assert [track["position"] for track in tracks] == [1, 3]
    assert tracks[1]["added_by"] == ""
    spotify.playlist_items.assert_called_once_with(
        "playlist-1",
        limit=50,
        additional_types=("track",),
    )
    spotify.next.assert_called_once_with(first_page)


def test_top_items_reject_unknown_item_type() -> None:
    with pytest.raises(ValueError, match="item_type"):
        fetch_top_items(MagicMock(), item_type="albums")
