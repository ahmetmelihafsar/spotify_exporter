from unittest.mock import patch

from fastapi.testclient import TestClient

from spotify_exporter.auth import SpotifySetup, SpotifySetupError
from spotify_exporter.core import SpotifyAuthenticationError
from spotify_exporter.web import app, main

client = TestClient(app)


def test_health_check():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@patch("spotify_exporter.core.SpotifyExporterCore.execute_export")
def test_export_api_success(mock_execute):
    # Mock a successful export response
    mock_execute.return_value = [
        "Exported liked_songs to exports/liked_songs.csv",
        "Export completed successfully!",
    ]

    payload = {
        "data_type": "liked_songs",
        "format": "csv",
        "time_range": "medium_term",
        "out_dir": "test_exports",
        "archive_path": "/tmp/test-spotify-archive.sqlite3",
    }

    response = client.post("/api/export", json=payload)

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert "Exported liked_songs to" in response.json()["messages"][0]
    request = mock_execute.call_args.args[0]
    assert request.archive_path == "/tmp/test-spotify-archive.sqlite3"


@patch("spotify_exporter.core.SpotifyExporterCore.execute_export")
def test_export_api_auth_failure(mock_execute):
    mock_execute.side_effect = SpotifyAuthenticationError("Spotify authentication failed.")

    payload = {"data_type": "playlists", "format": "json"}

    response = client.post("/api/export", json=payload)

    # In web.py we raise a 401 if 'Could not authenticate' is in the messages
    assert response.status_code == 401
    assert "authentication failed" in response.json()["detail"].lower()


@patch("spotify_exporter.core.SpotifyExporterCore.execute_export")
def test_export_api_internal_failure(mock_execute):
    mock_execute.side_effect = RuntimeError("Spotify API unavailable")

    response = client.post(
        "/api/export",
        json={"data_type": "liked_songs", "format": "json"},
    )

    assert response.status_code == 500
    assert response.json()["detail"] == "Spotify export failed."


@patch("spotify_exporter.web.inspect_spotify_setup")
def test_setup_api_reports_ready_without_exposing_client_id(mock_inspect, tmp_path):
    mock_inspect.return_value = SpotifySetup(
        client_id="private-client-id",
        redirect_uri="http://127.0.0.1:8080/callback",
        callback_port=8080,
        cache_path=tmp_path / "token.json",
    )

    response = client.get("/api/setup")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert response.json()["authentication_flow"] == "authorization_code_with_pkce"
    assert "client_id" not in response.json()
    assert len(response.json()["steps"]) >= 5


@patch("spotify_exporter.web.inspect_spotify_setup")
def test_setup_api_reports_actionable_configuration_error(mock_inspect):
    mock_inspect.side_effect = SpotifySetupError("Use the loopback callback")

    response = client.get("/api/setup")

    assert response.status_code == 200
    assert response.json()["status"] == "needs_configuration"
    assert response.json()["message"] == "Use the loopback callback"


@patch("spotify_exporter.web.uvicorn.run")
def test_web_entrypoint_disables_development_reloader(mock_run):
    main()

    mock_run.assert_called_once_with(
        "spotify_exporter.web:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
    )
