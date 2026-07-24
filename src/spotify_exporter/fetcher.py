from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import spotipy
from loguru import logger
from spotipy.exceptions import SpotifyException

from spotify_exporter.progress import CancellationToken, ProgressCallback, emit_progress


@dataclass
class PlaylistTracksResult:
    """Playlist track records plus non-fatal access warnings."""

    records: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def fetch_liked_songs(sp: spotipy.Spotify) -> list[dict[str, Any]]:
    """
    Fetches all liked songs (saved tracks) for the current user.

    Args:
        sp: Authenticated spotipy client.

    Returns:
        A list of dictionaries containing simplified track data.
    """
    logger.info("Fetching liked songs...")
    results = sp.current_user_saved_tracks(limit=50)

    if not results:
        return []

    tracks = results.get("items", [])

    while results and results.get("next"):
        results = sp.next(results)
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
                "popularity": track.get("popularity", 0),
                "url": track.get("external_urls", {}).get("spotify", ""),
            }
        )

    return processed_tracks


def fetch_playlists(sp: spotipy.Spotify) -> list[dict[str, Any]]:
    """
    Fetches all playlists for the current user.

    Args:
        sp: Authenticated spotipy client.

    Returns:
        A list of dictionaries containing simplified playlist data.
    """
    logger.info("Fetching playlists...")
    results = sp.current_user_playlists(limit=50)

    if not results:
        return []

    playlists = results.get("items", [])

    while results and results.get("next"):
        results = sp.next(results)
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
            results = sp.playlist_items(
                playlist_id,
                limit=50,
                additional_types=("track",),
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
                results = sp.next(results)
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
    sp: spotipy.Spotify, item_type: str = "tracks", time_range: str = "medium_term"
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
        results = sp.current_user_top_tracks(limit=50, time_range=time_range)
    else:
        results = sp.current_user_top_artists(limit=50, time_range=time_range)

    if not results:
        return []

    items = results.get("items", [])

    while results and results.get("next"):
        results = sp.next(results)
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
                    "popularity": item.get("popularity", 0),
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
                    "popularity": item.get("popularity", 0),
                    "followers": item.get("followers", {}).get("total", 0),
                    "url": item.get("external_urls", {}).get("spotify", ""),
                }
            )

    return processed_items
