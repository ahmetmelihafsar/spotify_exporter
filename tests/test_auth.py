import os
from unittest.mock import patch

import pytest

from spotify_exporter.auth import get_spotify_client


@patch("spotify_exporter.auth.load_dotenv")
@patch.dict(os.environ, {}, clear=True)
def test_missing_credentials_raise_value_error(mock_load_dotenv) -> None:
    with pytest.raises(ValueError, match="Missing SPOTIPY_CLIENT_ID"):
        get_spotify_client()

    mock_load_dotenv.assert_called_once_with()


@patch("spotify_exporter.auth.spotipy.Spotify")
@patch("spotify_exporter.auth.SpotifyOAuth")
@patch("spotify_exporter.auth.load_dotenv")
@patch.dict(
    os.environ,
    {
        "SPOTIPY_CLIENT_ID": "client-id",
        "SPOTIPY_CLIENT_SECRET": "client-secret",
        "SPOTIPY_REDIRECT_URI": "https://example.test/callback",
    },
    clear=True,
)
def test_client_uses_configured_oauth(
    mock_load_dotenv,
    mock_oauth,
    mock_spotify,
) -> None:
    client = get_spotify_client()

    mock_load_dotenv.assert_called_once_with()
    mock_oauth.assert_called_once()
    oauth_kwargs = mock_oauth.call_args.kwargs
    assert oauth_kwargs["client_id"] == "client-id"
    assert oauth_kwargs["redirect_uri"] == "https://example.test/callback"
    assert "user-library-read" in oauth_kwargs["scope"]
    mock_spotify.assert_called_once_with(auth_manager=mock_oauth.return_value)
    assert client is mock_spotify.return_value


@patch("spotify_exporter.auth.spotipy.Spotify")
@patch("spotify_exporter.auth.SpotifyOAuth")
@patch("spotify_exporter.auth.load_dotenv")
@patch.dict(
    os.environ,
    {
        "SPOTIPY_CLIENT_ID": "client-id",
        "SPOTIPY_CLIENT_SECRET": "client-secret",
    },
    clear=True,
)
def test_client_defaults_to_supported_loopback_redirect(
    mock_load_dotenv,
    mock_oauth,
    mock_spotify,
) -> None:
    get_spotify_client()

    assert mock_oauth.call_args.kwargs["redirect_uri"] == "http://127.0.0.1:8080/callback"
