from unittest.mock import patch

from fastapi.testclient import TestClient

from spotify_exporter.core import SpotifyAuthenticationError
from spotify_exporter.web import app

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
    }

    response = client.post("/api/export", json=payload)

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert "Exported liked_songs to" in response.json()["messages"][0]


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
    assert response.json()["detail"] == "Spotify API unavailable"
