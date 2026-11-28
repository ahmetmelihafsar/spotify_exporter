"""Spotify authentication and local OAuth setup validation."""

import os
import secrets
import socket
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from urllib.parse import urlparse

import spotipy
from dotenv import load_dotenv
from loguru import logger
from platformdirs import user_cache_path, user_config_path
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyPKCE

DEFAULT_REDIRECT_URI = "http://127.0.0.1:8080/callback"
SPOTIFY_DASHBOARD_URL = "https://developer.spotify.com/dashboard/"
SPOTIFY_SCOPES = (
    "user-library-read",
    "playlist-read-private",
    "playlist-read-collaborative",
    "user-top-read",
    "user-read-recently-played",
    "user-follow-read",
)

_AUTH_LOCK = Lock()
_PLACEHOLDER_CLIENT_IDS = {"your_client_id", "your_client_id_here"}


class SpotifySetupError(ValueError):
    """Raised when local Spotify OAuth settings cannot support authentication."""


@dataclass(frozen=True)
class SpotifySetup:
    """Validated, non-secret Spotify OAuth configuration."""

    client_id: str
    redirect_uri: str
    callback_port: int
    cache_path: Path


def get_spotify_setup_steps() -> tuple[str, ...]:
    """Return the canonical setup instructions shown by every interface."""
    return (
        f"Open {SPOTIFY_DASHBOARD_URL} with your Spotify Premium account.",
        "Create an app, select Web API, and accept the Developer Terms.",
        f"In Redirect URIs, enter {DEFAULT_REDIRECT_URI}; click Add, then Save.",
        "Paste the Client ID into the desktop app or set SPOTIPY_CLIENT_ID in .env; "
        "no Client Secret is needed.",
        "Run spotify-cli --check-setup, then start an export and approve browser access.",
    )


def format_spotify_setup_guide() -> str:
    """Return numbered setup instructions suitable for GUI and TUI text."""
    return "\n".join(
        f"{step_number}. {step}"
        for step_number, step in enumerate(get_spotify_setup_steps(), start=1)
    )


def load_spotify_setup() -> SpotifySetup:
    """Load and validate Spotify settings from the environment or ``.env``.

    Returns:
        Validated settings for the automatic PKCE loopback flow.

    Raises:
        SpotifySetupError: If required settings are missing or the redirect URI
            cannot be captured automatically by the local application.
    """
    _load_spotify_environment()

    client_id = os.getenv("SPOTIPY_CLIENT_ID", "").strip()
    redirect_uri = os.getenv("SPOTIPY_REDIRECT_URI", DEFAULT_REDIRECT_URI).strip()

    if not client_id:
        raise SpotifySetupError(
            "SPOTIPY_CLIENT_ID is missing. Create a Spotify Developer app, select "
            "Web API, then paste its Client ID into the desktop app or add it to .env."
        )

    if client_id.casefold() in _PLACEHOLDER_CLIENT_IDS:
        raise SpotifySetupError(
            "Replace the SPOTIPY_CLIENT_ID placeholder with your Spotify Developer app Client ID."
        )

    callback_port = _validate_loopback_redirect(redirect_uri)
    cache_path = _configured_cache_path()
    _prepare_cache_directory(cache_path)

    return SpotifySetup(
        client_id=client_id,
        redirect_uri=redirect_uri,
        callback_port=callback_port,
        cache_path=cache_path,
    )


def inspect_spotify_setup() -> SpotifySetup:
    """Validate configuration and confirm that the callback port is available."""
    setup = load_spotify_setup()

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as callback_socket:
            callback_socket.bind(("127.0.0.1", setup.callback_port))
    except OSError as exc:
        raise SpotifySetupError(
            f"Callback port {setup.callback_port} is unavailable. Stop the process using "
            "that port or configure the same free loopback port in both Spotify Dashboard "
            "and SPOTIPY_REDIRECT_URI."
        ) from exc

    return setup


def get_spotify_client() -> spotipy.Spotify:
    """Return an authenticated Spotipy client using PKCE and a local callback.

    The first call opens Spotify in the user's browser. Spotipy temporarily
    listens on the configured ``127.0.0.1`` port, captures the authorization
    code automatically, and stores the resulting refreshable token in the
    per-user cache directory.

    Returns:
        An authenticated Spotify client.

    Raises:
        SpotifySetupError: If local OAuth configuration is invalid or the
            callback listener cannot start.
    """
    setup = load_spotify_setup()
    cache_handler = CacheFileHandler(cache_path=str(setup.cache_path))
    auth_manager = SpotifyPKCE(
        client_id=setup.client_id,
        redirect_uri=setup.redirect_uri,
        scope=" ".join(SPOTIFY_SCOPES),
        state=secrets.token_urlsafe(32),
        open_browser=True,
        cache_handler=cache_handler,
    )

    logger.info("Authenticating with Spotify using PKCE and an automatic loopback callback...")
    try:
        with _AUTH_LOCK:
            auth_manager.get_access_token()
    except OSError as exc:
        raise SpotifySetupError(
            f"Could not start the callback listener on 127.0.0.1:{setup.callback_port}. "
            "Run 'spotify-cli --check-setup' and make sure the port is free."
        ) from exc

    client = spotipy.Spotify(
        auth_manager=auth_manager,
        requests_timeout=15,
        retries=0,
        status_retries=0,
    )
    logger.success("Spotify client authenticated successfully.")
    return client


def clear_token_cache() -> Path | None:
    """Remove only Spotify Exporter's configured OAuth token cache.

    Returns:
        The removed cache path, or ``None`` when no cached login existed.
    """
    _load_spotify_environment()
    cache_path = _configured_cache_path()
    if not cache_path.is_file():
        return None
    cache_path.unlink()
    return cache_path


def configured_spotify_client_id() -> str:
    """Return the configured non-secret Client ID, if one is available."""
    _load_spotify_environment()
    return os.getenv("SPOTIPY_CLIENT_ID", "").strip()


def save_spotify_client_id(client_id: str) -> Path:
    """Persist a Client ID in the per-user application configuration.

    Environment variables and a project ``.env`` file retain precedence over
    this GUI-friendly configuration file.

    Args:
        client_id: Spotify Developer application Client ID.

    Returns:
        Path to the private per-user configuration file.

    Raises:
        SpotifySetupError: If the Client ID cannot be represented safely.
    """
    normalized_client_id = client_id.strip()
    if (
        not normalized_client_id
        or normalized_client_id.casefold() in _PLACEHOLDER_CLIENT_IDS
        or len(normalized_client_id) > 256
        or any(character in normalized_client_id for character in "\r\n=")
    ):
        raise SpotifySetupError("Enter a valid Spotify Client ID.")

    config_path = spotify_config_path()
    config_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary_path = config_path.with_suffix(".tmp")
    temporary_path.write_text(
        f"SPOTIPY_CLIENT_ID={normalized_client_id}\n",
        encoding="utf-8",
    )
    temporary_path.chmod(0o600)
    temporary_path.replace(config_path)
    os.environ["SPOTIPY_CLIENT_ID"] = normalized_client_id
    return config_path


def spotify_config_path() -> Path:
    """Return the per-user configuration path used by packaged applications."""
    return user_config_path("spotify-exporter") / "settings.env"


def _validate_loopback_redirect(redirect_uri: str) -> int:
    """Return the port from a redirect URI supported by Spotipy auto-capture."""
    try:
        parsed = urlparse(redirect_uri)
        port = parsed.port
    except ValueError as exc:
        raise SpotifySetupError(
            f"SPOTIPY_REDIRECT_URI has an invalid port: {redirect_uri}"
        ) from exc

    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or port is None:
        raise SpotifySetupError(
            "SPOTIPY_REDIRECT_URI must use an automatic local callback such as "
            f"{DEFAULT_REDIRECT_URI}. Use plain http, the literal 127.0.0.1 address, "
            "and an explicit port; do not use localhost, https, Google, or another website."
        )

    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise SpotifySetupError(
            "SPOTIPY_REDIRECT_URI cannot contain credentials, a query string, or a fragment."
        )

    return port


def _prepare_cache_directory(cache_path: Path) -> None:
    """Create the private parent directory used for the OAuth token cache."""
    cache_directory = cache_path.parent
    cache_directory.mkdir(mode=0o700, parents=True, exist_ok=True)


def _load_spotify_environment() -> None:
    """Load project and per-user settings without overriding explicit values."""
    load_dotenv(dotenv_path=Path.cwd() / ".env", override=False)
    config_path = spotify_config_path()
    if config_path.is_file():
        load_dotenv(dotenv_path=config_path, override=False)


def _configured_cache_path() -> Path:
    """Resolve the token path without requiring a configured Client ID."""
    configured_cache_path = os.getenv("SPOTIPY_CACHE_PATH", "").strip()
    return (
        Path(configured_cache_path).expanduser()
        if configured_cache_path
        else user_cache_path("spotify-exporter") / "spotify-token.json"
    )


if __name__ == "__main__":
    try:
        spotify_client = get_spotify_client()
        user_info = spotify_client.current_user()
        if user_info:
            display_name = user_info.get("display_name", user_info.get("id"))
            logger.info(f"Authenticated as: {display_name}")
    except Exception:
        logger.exception("Authentication failed")
