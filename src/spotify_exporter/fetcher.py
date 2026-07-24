from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import partial
from typing import Any, cast

import spotipy
from loguru import logger
from spotipy.exceptions import SpotifyException

from spotify_exporter.progress import CancellationToken, ProgressCallback, emit_progress
from spotify_exporter.spotify_api import spotify_call


@dataclass
class PlaylistTracksResult:
    """Playlist track records plus non-fatal access warnings."""

    records: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _nullable_int(data: dict[str, Any], key: str) -> int | None:
    """Return an integer field without inventing a value when Spotify omits it."""
    value = data.get(key)
    return value if isinstance(value, int) else None


def _nested_nullable_int(data: dict[str, Any], container: str, key: str) -> int | None:
    """Return an optional integer from a nested Spotify object."""
    nested = data.get(container)
    if not isinstance(nested, dict):
        return None
    value = nested.get(key)
    return value if isinstance(value, int) else None


def _join_names(items: object) -> str:
    """Join the names from a Spotify object list."""
    if not isinstance(items, list):
        return ""
    names: list[str] = []
    for item in cast(list[object], items):
        item_dict = _as_dict(item)
        if item_dict and item_dict.get("name"):
            names.append(str(item_dict["name"]))
    return ", ".join(names)


def _as_dict(value: object) -> dict[str, Any] | None:
    """Narrow an untyped API object to a string-keyed dictionary."""
    if not isinstance(value, dict):
        return None
    return cast(dict[str, Any], value)


def _collect_offset_pages(
    sp: spotipy.Spotify,
    first_page: dict[str, Any] | None,
    *,
    cancellation_token: CancellationToken | None = None,
) -> list[dict[str, Any]]:
    """Collect items from a standard Spotify paging object."""
    if not first_page:
        return []
    items = list(first_page.get("items") or [])
    page = first_page
    while page.get("next"):
        next_page = spotify_call(
            partial(sp.next, page),
            cancellation_token=cancellation_token,
        )
        if not next_page:
            break
        page = next_page
        items.extend(page.get("items") or [])
    return [item for item in items if isinstance(item, dict)]


def fetch_liked_songs(
    sp: spotipy.Spotify,
    *,
    cancellation_token: CancellationToken | None = None,
) -> list[dict[str, Any]]:
    """
    Fetches all liked songs (saved tracks) for the current user.

    Args:
        sp: Authenticated spotipy client.

    Returns:
        A list of dictionaries containing simplified track data.
    """
    logger.info("Fetching liked songs...")
    results = spotify_call(
        lambda: sp.current_user_saved_tracks(limit=50),
        cancellation_token=cancellation_token,
    )

    if not results:
        return []

    tracks = results.get("items", [])

    while results and results.get("next"):
        results = spotify_call(
            partial(sp.next, results),
            cancellation_token=cancellation_token,
        )
        if results:
            tracks.extend(results.get("items", []))
            logger.debug(f"Fetched {len(tracks)} liked songs so far...")

    logger.success(f"Successfully fetched {len(tracks)} liked songs.")

    processed_tracks = []
    for item in tracks:
        track = item.get("track") if item else None
        if not track:
            logger.warning("Skipping an unavailable saved track.")
            continue
        processed_tracks.append(
            {
                "added_at": item.get("added_at", ""),
                "id": track.get("id", ""),
                "name": track.get("name", ""),
                "artists": ", ".join(
                    [artist.get("name", "") for artist in track.get("artists", [])]
                ),
                "album": track.get("album", {}).get("name", ""),
                "duration_ms": track.get("duration_ms", 0),
                "popularity": _nullable_int(track, "popularity"),
                "url": track.get("external_urls", {}).get("spotify", ""),
            }
        )

    return processed_tracks


def fetch_playlists(
    sp: spotipy.Spotify,
    *,
    cancellation_token: CancellationToken | None = None,
) -> list[dict[str, Any]]:
    """
    Fetches all playlists for the current user.

    Args:
        sp: Authenticated spotipy client.

    Returns:
        A list of dictionaries containing simplified playlist data.
    """
    logger.info("Fetching playlists...")
    results = spotify_call(
        lambda: sp.current_user_playlists(limit=50),
        cancellation_token=cancellation_token,
    )

    if not results:
        return []

    playlists = results.get("items", [])

    while results and results.get("next"):
        results = spotify_call(
            partial(sp.next, results),
            cancellation_token=cancellation_token,
        )
        if results:
            playlists.extend(results.get("items", []))
            logger.debug(f"Fetched {len(playlists)} playlists so far...")

    logger.success(f"Successfully fetched {len(playlists)} playlists.")

    processed_playlists = []
    for pl in playlists:
        if pl is None:
            continue
        owner = pl.get("owner") or {}
        items_summary = pl.get("items") or pl.get("tracks") or {}
        processed_playlists.append(
            {
                "id": pl.get("id", ""),
                "name": pl.get("name", ""),
                "owner": owner.get("display_name", ""),
                "owner_id": owner.get("id", ""),
                "collaborative": pl.get("collaborative", False),
                "tracks_total": items_summary.get("total", 0),
                "public": pl.get("public", False),
                "url": pl.get("external_urls", {}).get("spotify", ""),
            }
        )

    return processed_playlists


def fetch_playlist_tracks(
    sp: spotipy.Spotify, playlists: list[dict[str, Any]]
) -> PlaylistTracksResult:
    """Collect playlist tracks for callers that require an in-memory list."""
    warnings: list[str] = []
    records = list(iter_playlist_tracks(sp, playlists, warnings=warnings))
    return PlaylistTracksResult(records=records, warnings=warnings)


def iter_playlist_tracks(
    sp: spotipy.Spotify,
    playlists: list[dict[str, Any]],
    *,
    warnings: list[str] | None = None,
    progress_callback: ProgressCallback | None = None,
    cancellation_token: CancellationToken | None = None,
) -> Iterator[dict[str, Any]]:
    """Yield playlist tracks without retaining the complete result in memory.

    Args:
        sp: Authenticated Spotipy client.
        playlists: Simplified playlist records returned by :func:`fetch_playlists`.
        warnings: Optional list populated with non-fatal access warnings.
        progress_callback: Optional structured progress receiver.
        cancellation_token: Optional cooperative cancellation signal.

    Yields:
        Flattened playlist track records. Unavailable and non-track items are skipped.
    """
    warning_list = warnings if warnings is not None else []
    processed_count = 0
    total_playlists = len(playlists)

    for playlist_number, playlist in enumerate(playlists, start=1):
        if cancellation_token is not None:
            cancellation_token.checkpoint()
        playlist_id = str(playlist.get("id", ""))
        if not playlist_id:
            logger.warning("Skipping a playlist without an id.")
            continue

        if playlist.get("tracks_total") == 0:
            logger.debug(f"Skipping empty playlist: {playlist.get('name', playlist_id)}")
            continue

        playlist_name = str(playlist.get("name", playlist_id))
        emit_progress(
            progress_callback,
            stage="fetching",
            dataset="playlist_tracks",
            message=f"Fetching playlist {playlist_number}/{total_playlists}: {playlist_name}",
            current=playlist_number,
            total=total_playlists,
            records=processed_count,
        )
        logger.info(f"Fetching tracks for playlist: {playlist.get('name', playlist_id)}")
        position = 0

        try:
            results = spotify_call(
                partial(
                    sp.playlist_items,
                    playlist_id,
                    limit=50,
                    additional_types=("track",),
                ),
                cancellation_token=cancellation_token,
            )

            while results:
                if cancellation_token is not None:
                    cancellation_token.checkpoint()
                for item in results.get("items", []):
                    if cancellation_token is not None:
                        cancellation_token.checkpoint()
                    position += 1
                    track = (item.get("item") or item.get("track")) if item else None
                    if not track or track.get("type") not in (None, "track"):
                        logger.debug(
                            f"Skipping unavailable playlist item at position {position} "
                            f"in {playlist_id}."
                        )
                        continue

                    processed_count += 1
                    yield {
                        "playlist_id": playlist_id,
                        "playlist_name": playlist.get("name", ""),
                        "playlist_owner": playlist.get("owner", ""),
                        "playlist_url": playlist.get("url", ""),
                        "position": position,
                        "added_at": item.get("added_at", ""),
                        "added_by": (item.get("added_by") or {}).get("id", ""),
                        "track_id": track.get("id", ""),
                        "track_name": track.get("name", ""),
                        "artists": ", ".join(
                            artist.get("name", "") for artist in track.get("artists", [])
                        ),
                        "album": (track.get("album") or {}).get("name", ""),
                        "duration_ms": track.get("duration_ms", 0),
                        "is_local": item.get("is_local", False),
                        "track_url": (track.get("external_urls") or {}).get("spotify", ""),
                    }

                if not results.get("next"):
                    break
                results = spotify_call(
                    partial(sp.next, results),
                    cancellation_token=cancellation_token,
                )
        except SpotifyException as exc:
            if exc.http_status not in {403, 404}:
                raise
            warning = (
                f"Skipped inaccessible playlist '{playlist.get('name', playlist_id)}' "
                f"({playlist_id}); Spotify returned HTTP {exc.http_status}."
            )
            warning_list.append(warning)
            logger.warning(warning)
            emit_progress(
                progress_callback,
                stage="warning",
                dataset="playlist_tracks",
                message=warning,
                current=playlist_number,
                total=total_playlists,
                records=processed_count,
            )
            continue

        logger.debug(f"Fetched {position} playlist items from {playlist.get('name', playlist_id)}.")

    logger.success(f"Successfully fetched {processed_count} playlist tracks.")


def fetch_top_items(
    sp: spotipy.Spotify,
    item_type: str = "tracks",
    time_range: str = "medium_term",
    *,
    cancellation_token: CancellationToken | None = None,
) -> list[dict[str, Any]]:
    """
    Fetches top artists or tracks for the current user.

    Args:
        sp: Authenticated spotipy client.
        item_type: 'artists' or 'tracks'.
        time_range: 'short_term', 'medium_term', 'long_term'.

    Returns:
        A list of dictionaries containing simplified item data.
    """
    logger.info(f"Fetching top {item_type} ({time_range})...")

    if item_type not in ["artists", "tracks"]:
        raise ValueError("item_type must be 'artists' or 'tracks'")

    if item_type == "tracks":
        results = spotify_call(
            lambda: sp.current_user_top_tracks(limit=50, time_range=time_range),
            cancellation_token=cancellation_token,
        )
    else:
        results = spotify_call(
            lambda: sp.current_user_top_artists(limit=50, time_range=time_range),
            cancellation_token=cancellation_token,
        )

    if not results:
        return []

    items = results.get("items", [])

    while results and results.get("next"):
        results = spotify_call(
            partial(sp.next, results),
            cancellation_token=cancellation_token,
        )
        if results:
            items.extend(results.get("items", []))
            logger.debug(f"Fetched {len(items)} top {item_type} so far...")

    logger.success(f"Successfully fetched {len(items)} top {item_type}.")

    processed_items = []
    for rank, item in enumerate(items, start=1):
        if item_type == "tracks":
            processed_items.append(
                {
                    "rank": rank,
                    "id": item.get("id", ""),
                    "name": item.get("name", ""),
                    "artists": ", ".join(
                        [artist.get("name", "") for artist in item.get("artists", [])]
                    ),
                    "album": item.get("album", {}).get("name", ""),
                    "popularity": _nullable_int(item, "popularity"),
                    "url": item.get("external_urls", {}).get("spotify", ""),
                }
            )
        else:
            processed_items.append(
                {
                    "rank": rank,
                    "id": item.get("id", ""),
                    "name": item.get("name", ""),
                    "genres": ", ".join(item.get("genres", [])),
                    "popularity": _nullable_int(item, "popularity"),
                    "followers": _nested_nullable_int(item, "followers", "total"),
                    "url": item.get("external_urls", {}).get("spotify", ""),
                }
            )

    return processed_items


def fetch_recently_played(
    sp: spotipy.Spotify,
    *,
    after_ms: int | None = None,
    cancellation_token: CancellationToken | None = None,
) -> list[dict[str, Any]]:
    """Fetch the user's available recent listening history.

    Args:
        sp: Authenticated Spotipy client.
        after_ms: Optional Unix timestamp in milliseconds for incremental reads.

    Returns:
        Flattened play events ordered as returned by Spotify.
    """
    kwargs: dict[str, int] = {"limit": 50}
    if after_ms is not None:
        kwargs["after"] = after_ms
    page = spotify_call(
        lambda: sp.current_user_recently_played(**kwargs),
        cancellation_token=cancellation_token,
    )
    items = _collect_offset_pages(sp, page, cancellation_token=cancellation_token)
    records: list[dict[str, Any]] = []
    for item in items:
        track = _as_dict(item.get("track"))
        if track is None:
            continue
        context = _as_dict(item.get("context"))
        album = _as_dict(track.get("album")) or {}
        external_urls = _as_dict(track.get("external_urls")) or {}
        records.append(
            {
                "played_at": item.get("played_at", ""),
                "context_uri": context.get("uri", "") if context else "",
                "track_id": track.get("id", ""),
                "track_name": track.get("name", ""),
                "artists": _join_names(track.get("artists")),
                "album": album.get("name", ""),
                "duration_ms": _nullable_int(track, "duration_ms"),
                "popularity": _nullable_int(track, "popularity"),
                "track_url": external_urls.get("spotify", ""),
            }
        )
    logger.success(f"Successfully fetched {len(records)} recent play events.")
    return records


def fetch_saved_albums(
    sp: spotipy.Spotify,
    *,
    cancellation_token: CancellationToken | None = None,
) -> list[dict[str, Any]]:
    """Fetch and flatten every album saved by the current user."""
    first_page = spotify_call(
        lambda: sp.current_user_saved_albums(limit=50),
        cancellation_token=cancellation_token,
    )
    items = _collect_offset_pages(sp, first_page, cancellation_token=cancellation_token)
    records: list[dict[str, Any]] = []
    for item in items:
        album = _as_dict(item.get("album"))
        if album is None:
            continue
        external_urls = _as_dict(album.get("external_urls")) or {}
        records.append(
            {
                "added_at": item.get("added_at", ""),
                "id": album.get("id", ""),
                "name": album.get("name", ""),
                "artists": _join_names(album.get("artists")),
                "album_type": album.get("album_type", ""),
                "total_tracks": _nullable_int(album, "total_tracks"),
                "release_date": album.get("release_date", ""),
                "label": album.get("label", ""),
                "popularity": _nullable_int(album, "popularity"),
                "url": external_urls.get("spotify", ""),
            }
        )
    logger.success(f"Successfully fetched {len(records)} saved albums.")
    return records


def fetch_followed_artists(
    sp: spotipy.Spotify,
    *,
    cancellation_token: CancellationToken | None = None,
) -> list[dict[str, Any]]:
    """Fetch and flatten every artist followed by the current user."""
    response = spotify_call(
        lambda: sp.current_user_followed_artists(limit=50),
        cancellation_token=cancellation_token,
    )
    page = response.get("artists") if response else None
    items = _collect_offset_pages(sp, page, cancellation_token=cancellation_token)
    records: list[dict[str, Any]] = []
    for artist in items:
        external_urls = _as_dict(artist.get("external_urls")) or {}
        genres = artist.get("genres")
        records.append(
            {
                "id": artist.get("id", ""),
                "name": artist.get("name", ""),
                "genres": (
                    ", ".join(str(genre) for genre in cast(list[object], genres))
                    if isinstance(genres, list)
                    else ""
                ),
                "popularity": _nullable_int(artist, "popularity"),
                "followers": _nested_nullable_int(artist, "followers", "total"),
                "url": external_urls.get("spotify", ""),
            }
        )
    logger.success(f"Successfully fetched {len(records)} followed artists.")
    return records


def fetch_saved_shows(
    sp: spotipy.Spotify,
    *,
    cancellation_token: CancellationToken | None = None,
) -> list[dict[str, Any]]:
    """Fetch and flatten every podcast show saved by the current user."""
    first_page = spotify_call(
        lambda: sp.current_user_saved_shows(limit=50),
        cancellation_token=cancellation_token,
    )
    items = _collect_offset_pages(sp, first_page, cancellation_token=cancellation_token)
    records: list[dict[str, Any]] = []
    for item in items:
        show = _as_dict(item.get("show"))
        if show is None:
            continue
        external_urls = _as_dict(show.get("external_urls")) or {}
        records.append(
            {
                "added_at": item.get("added_at", ""),
                "id": show.get("id", ""),
                "name": show.get("name", ""),
                "publisher": show.get("publisher", ""),
                "total_episodes": _nullable_int(show, "total_episodes"),
                "explicit": show.get("explicit"),
                "description": show.get("description", ""),
                "url": external_urls.get("spotify", ""),
            }
        )
    logger.success(f"Successfully fetched {len(records)} saved shows.")
    return records


def fetch_saved_episodes(
    sp: spotipy.Spotify,
    *,
    cancellation_token: CancellationToken | None = None,
) -> list[dict[str, Any]]:
    """Fetch and flatten every podcast episode saved by the current user."""
    first_page = spotify_call(
        lambda: sp.current_user_saved_episodes(limit=50),
        cancellation_token=cancellation_token,
    )
    items = _collect_offset_pages(sp, first_page, cancellation_token=cancellation_token)
    records: list[dict[str, Any]] = []
    for item in items:
        episode = _as_dict(item.get("episode"))
        if episode is None:
            continue
        show = _as_dict(episode.get("show"))
        external_urls = _as_dict(episode.get("external_urls")) or {}
        records.append(
            {
                "added_at": item.get("added_at", ""),
                "id": episode.get("id", ""),
                "name": episode.get("name", ""),
                "show": show.get("name", "") if show else "",
                "release_date": episode.get("release_date", ""),
                "duration_ms": _nullable_int(episode, "duration_ms"),
                "explicit": episode.get("explicit"),
                "description": episode.get("description", ""),
                "url": external_urls.get("spotify", ""),
            }
        )
    logger.success(f"Successfully fetched {len(records)} saved episodes.")
    return records


def fetch_saved_audiobooks(
    sp: spotipy.Spotify,
    *,
    cancellation_token: CancellationToken | None = None,
) -> list[dict[str, Any]]:
    """Fetch and flatten every audiobook saved by the current user.

    Spotipy 2.25 does not expose a convenience wrapper for ``/me/audiobooks``,
    so this uses its standard authenticated GET transport.
    """
    authenticated_get = cast(
        Callable[..., dict[str, Any]],
        sp._get,  # pyright: ignore[reportPrivateUsage]
    )
    first_page = spotify_call(
        lambda: authenticated_get("me/audiobooks", limit=50),
        cancellation_token=cancellation_token,
    )
    items = _collect_offset_pages(sp, first_page, cancellation_token=cancellation_token)
    records: list[dict[str, Any]] = []
    for audiobook in items:
        external_urls = _as_dict(audiobook.get("external_urls")) or {}
        records.append(
            {
                "id": audiobook.get("id", ""),
                "name": audiobook.get("name", ""),
                "authors": _join_names(audiobook.get("authors")),
                "narrators": _join_names(audiobook.get("narrators")),
                "publisher": audiobook.get("publisher", ""),
                "total_chapters": _nullable_int(audiobook, "total_chapters"),
                "description": audiobook.get("description", ""),
                "url": external_urls.get("spotify", ""),
            }
        )
    logger.success(f"Successfully fetched {len(records)} saved audiobooks.")
    return records
