import os
import socket
from pathlib import Path
from unittest.mock import patch

import pytest

from spotify_exporter.auth import (
    DEFAULT_REDIRECT_URI,
    SpotifySetupError,
    clear_token_cache,
    configured_spotify_client_id,
    format_spotify_setup_guide,
    get_spotify_client,
    get_spotify_setup_steps,
    inspect_spotify_setup,
    load_spotify_setup,
    save_spotify_client_id,
)


@pytest.fixture(autouse=True)
def isolated_user_config(monkeypatch, tmp_path) -> None:
    """Keep per-user GUI settings outside authentication tests."""
    monkeypatch.setattr(
        "spotify_exporter.auth.spotify_config_path",
        lambda: tmp_path / "settings.env",
    )


def test_setup_guide_contains_required_dashboard_actions() -> None:
    steps = get_spotify_setup_steps()

    assert any("Web API" in step for step in steps)
    assert any(DEFAULT_REDIRECT_URI in step and "Add" in step and "Save" in step for step in steps)
    assert "Client Secret" in format_spotify_setup_guide()


@patch("spotify_exporter.auth.load_dotenv")
@patch.dict(os.environ, {}, clear=True)
def test_missing_client_id_has_actionable_error(mock_load_dotenv) -> None:
    with pytest.raises(SpotifySetupError, match="SPOTIPY_CLIENT_ID is missing"):
        load_spotify_setup()

    mock_load_dotenv.assert_called_once_with(
        dotenv_path=Path.cwd() / ".env",
        override=False,
    )


@pytest.mark.parametrize("placeholder", ["your_client_id", "YOUR_CLIENT_ID_HERE"])
def test_sample_client_id_is_rejected(monkeypatch, placeholder: str) -> None:
    monkeypatch.setenv("SPOTIPY_CLIENT_ID", placeholder)
    with pytest.raises(SpotifySetupError, match="Replace the SPOTIPY_CLIENT_ID placeholder"):
        inspect_spotify_setup()


def test_client_id_can_be_saved_for_packaged_apps(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "config" / "settings.env"
    monkeypatch.setattr("spotify_exporter.auth.spotify_config_path", lambda: config_path)
    monkeypatch.delenv("SPOTIPY_CLIENT_ID", raising=False)
    monkeypatch.chdir(tmp_path)

    saved_path = save_spotify_client_id(" client-id ")
    monkeypatch.delenv("SPOTIPY_CLIENT_ID", raising=False)
    loaded_client_id = configured_spotify_client_id()

    assert saved_path == config_path
    assert config_path.read_text(encoding="utf-8") == "SPOTIPY_CLIENT_ID=client-id\n"
    if os.name != "nt":
        assert config_path.stat().st_mode & 0o777 == 0o600
    assert loaded_client_id == "client-id"


@pytest.mark.parametrize("client_id", ["", "line\nbreak", "invalid=value", "your_client_id_here"])
def test_invalid_gui_client_id_is_rejected(client_id) -> None:
    with pytest.raises(SpotifySetupError, match="valid Spotify Client ID"):
        save_spotify_client_id(client_id)


def test_client_uses_pkce_without_a_client_secret(monkeypatch, tmp_path) -> None:
    cache_path = tmp_path / "cache" / "spotify-token.json"
    monkeypatch.setenv("SPOTIPY_CLIENT_ID", "client-id")
    monkeypatch.setenv("SPOTIPY_REDIRECT_URI", DEFAULT_REDIRECT_URI)
    monkeypatch.setenv("SPOTIPY_CACHE_PATH", str(cache_path))
    monkeypatch.delenv("SPOTIPY_CLIENT_SECRET", raising=False)

    with (
        patch("spotify_exporter.auth.load_dotenv") as mock_load_dotenv,
        patch("spotify_exporter.auth.CacheFileHandler") as mock_cache_handler,
        patch("spotify_exporter.auth.SpotifyPKCE") as mock_pkce,
        patch("spotify_exporter.auth.spotipy.Spotify") as mock_spotify,
    ):
        client = get_spotify_client()

    mock_load_dotenv.assert_called_once_with(
        dotenv_path=Path.cwd() / ".env",
        override=False,
    )
    mock_cache_handler.assert_called_once_with(cache_path=str(cache_path))
    oauth_kwargs = mock_pkce.call_args.kwargs
    assert oauth_kwargs["client_id"] == "client-id"
    assert oauth_kwargs["redirect_uri"] == DEFAULT_REDIRECT_URI
    assert "user-library-read" in oauth_kwargs["scope"]
    assert "user-read-recently-played" in oauth_kwargs["scope"]
    assert "user-follow-read" in oauth_kwargs["scope"]
    assert len(oauth_kwargs["state"]) >= 32
    mock_pkce.return_value.get_access_token.assert_called_once_with()
    mock_spotify.assert_called_once_with(
        auth_manager=mock_pkce.return_value,
        requests_timeout=15,
        retries=0,
        status_retries=0,
    )
    assert client is mock_spotify.return_value


def test_setup_defaults_to_supported_loopback_redirect(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("SPOTIPY_CLIENT_ID", "client-id")
    monkeypatch.setenv("SPOTIPY_CACHE_PATH", str(tmp_path / "token.json"))
    monkeypatch.delenv("SPOTIPY_REDIRECT_URI", raising=False)

    with patch("spotify_exporter.auth.load_dotenv"):
        setup = load_spotify_setup()

    assert setup.redirect_uri == DEFAULT_REDIRECT_URI
    assert setup.callback_port == 8080


@pytest.mark.parametrize(
    "redirect_uri",
    [
        "http://localhost:8080/callback",
        "https://127.0.0.1:8080/callback",
        "https://www.google.com/callback",
        "http://127.0.0.1/callback",
        "http://127.0.0.1:8080/callback?source=test",
    ],
)
def test_nonautomatic_redirects_are_rejected(redirect_uri, monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("SPOTIPY_CLIENT_ID", "client-id")
    monkeypatch.setenv("SPOTIPY_REDIRECT_URI", redirect_uri)
    monkeypatch.setenv("SPOTIPY_CACHE_PATH", str(tmp_path / "token.json"))

    with (
        patch("spotify_exporter.auth.load_dotenv"),
        pytest.raises(SpotifySetupError),
    ):
        load_spotify_setup()


def test_setup_inspection_detects_an_occupied_callback_port(monkeypatch, tmp_path) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied_socket:
        occupied_socket.bind(("127.0.0.1", 0))
        occupied_port = occupied_socket.getsockname()[1]
        monkeypatch.setenv("SPOTIPY_CLIENT_ID", "client-id")
        monkeypatch.setenv(
            "SPOTIPY_REDIRECT_URI",
            f"http://127.0.0.1:{occupied_port}/callback",
        )
        monkeypatch.setenv("SPOTIPY_CACHE_PATH", str(tmp_path / "token.json"))

        with (
            patch("spotify_exporter.auth.load_dotenv"),
            pytest.raises(SpotifySetupError, match="unavailable"),
        ):
            inspect_spotify_setup()


def test_clear_token_cache_removes_only_the_configured_file(monkeypatch, tmp_path) -> None:
    cache_path = tmp_path / "spotify-token.json"
    unrelated_path = tmp_path / "keep.txt"
    cache_path.write_text("secret-token", encoding="utf-8")
    unrelated_path.write_text("keep", encoding="utf-8")
    monkeypatch.setenv("SPOTIPY_CACHE_PATH", str(cache_path))

    with patch("spotify_exporter.auth.load_dotenv"):
        removed = clear_token_cache()
        absent = clear_token_cache()

    assert removed == cache_path
    assert absent is None
    assert not cache_path.exists()
    assert unrelated_path.read_text() == "keep"
