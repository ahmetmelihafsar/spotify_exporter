import os

import spotipy
from dotenv import load_dotenv
from loguru import logger
from spotipy.oauth2 import SpotifyOAuth


def get_spotify_client() -> spotipy.Spotify:
    """
    Initializes and returns a Spotipy client using OAuth.

    Requires SPOTIPY_CLIENT_ID, SPOTIPY_CLIENT_SECRET, and SPOTIPY_REDIRECT_URI
    to be set in the environment or a .env file.

    Returns:
        spotipy.Spotify: An authenticated Spotify client instance.

    Raises:
        ValueError: If client credentials are not found in the environment.
    """
    load_dotenv()

    client_id = os.getenv("SPOTIPY_CLIENT_ID")
    client_secret = os.getenv("SPOTIPY_CLIENT_SECRET")
    redirect_uri = os.getenv("SPOTIPY_REDIRECT_URI", "http://localhost:8080/callback")

    if not client_id or not client_secret:
        logger.error("Spotify API credentials not found. Please check your .env file.")
        raise ValueError("Missing SPOTIPY_CLIENT_ID or SPOTIPY_CLIENT_SECRET")

    scopes = [
        "user-library-read",  # Liked songs
        "playlist-read-private",  # Private playlists
        "playlist-read-collaborative",  # Collaborative playlists
        "user-top-read",  # Top artists and tracks
    ]

    logger.info("Initializing Spotify client and starting OAuth flow...")
    auth_manager = SpotifyOAuth(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
        scope=" ".join(scopes),
        open_browser=True,
    )

    sp = spotipy.Spotify(auth_manager=auth_manager)
    logger.success("Spotify client initialized successfully.")
    return sp


if __name__ == "__main__":
    # Test the authentication
    try:
        test_sp = get_spotify_client()
        user_info = test_sp.current_user()
        if user_info:
            display_name = user_info.get("display_name", user_info.get("id"))
            logger.info(f"Authenticated as: {display_name}")
    except Exception:
        logger.exception("Authentication failed")
