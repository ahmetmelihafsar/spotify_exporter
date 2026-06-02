from unittest.mock import patch

from fastapi.testclient import TestClient
from spotify_exporter.web import app

client = TestClient(app)


def test_health_check():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "authenticated" in response.json()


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
    # Mock an auth failure response
    mock_execute.return_value = ["Error: Could not authenticate with Spotify."]

    payload = {"data_type": "playlists", "format": "json"}

    response = client.post("/api/export", json=payload)

    # In web.py we raise a 401 if 'Could not authenticate' is in the messages
    assert response.status_code == 401
    assert "authentication failed" in response.json()["detail"].lower()
