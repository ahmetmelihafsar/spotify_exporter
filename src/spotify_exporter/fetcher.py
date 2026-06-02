from typing import Any

import spotipy
from loguru import logger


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
        track = item.get("track", {})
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
        processed_playlists.append(
            {
                "id": pl.get("id", ""),
                "name": pl.get("name", ""),
                "owner": pl.get("owner", {}).get("display_name", ""),
                "tracks_total": pl.get("tracks", {}).get("total", 0),
                "public": pl.get("public", False),
                "url": pl.get("external_urls", {}).get("spotify", ""),
            }
        )

    return processed_playlists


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
