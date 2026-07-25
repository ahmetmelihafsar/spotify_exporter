import sqlite3
import time
from unittest.mock import patch

from fastapi.testclient import TestClient

from spotify_exporter.archive import ArchiveStore
from spotify_exporter.auth import SpotifySetup, SpotifySetupError
from spotify_exporter.core import SpotifyAuthenticationError
from spotify_exporter.jobs import ExportJobManager
from spotify_exporter.progress import ExportProgress
from spotify_exporter.web import app, get_job_manager, main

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


def test_background_job_api_and_sse_progress() -> None:
    def factory(progress_callback, _cancellation_token):
        class SuccessfulCore:
            def execute_export(self, _request):
                progress_callback(
                    ExportProgress(
                        stage="fetching",
                        message="Fetching data.",
                        dataset="liked_songs",
                    )
                )
                return ["Export completed successfully!"]

        return SuccessfulCore()

    manager = ExportJobManager(core_factory=factory)
    app.dependency_overrides[get_job_manager] = lambda: manager
    try:
        response = client.post(
            "/api/jobs",
            json={"data_type": "liked_songs", "format": "json"},
        )
        assert response.status_code == 202
        job_id = response.json()["job_id"]

        for _ in range(100):
            status_response = client.get(f"/api/jobs/{job_id}")
            if status_response.json()["status"] == "completed":
                break
            time.sleep(0.01)
        else:
            raise AssertionError("Web export job did not complete.")

        events_response = client.get(f"/api/jobs/{job_id}/events")
        assert events_response.status_code == 200
        assert "event: progress" in events_response.text
        assert "event: status" in events_response.text
        assert "Fetching data." in events_response.text
    finally:
        app.dependency_overrides.clear()


def test_archive_summary_search_dashboard_and_confirmed_deletion(tmp_path) -> None:
    archive_path = tmp_path / "archive.sqlite3"
    archive = ArchiveStore(archive_path)
    run_id = archive.begin_run({}, "exports")
    list(
        archive.capture_dataset(
            run_id,
            "liked_songs",
            [{"id": "track-1", "name": "Searchable Track"}],
        )
    )
    archive.finish_run(run_id, "completed")
    archive.close()
    params = {"archive_path": str(archive_path)}

    summary_response = client.get("/api/archive/summary", params=params)
    search_response = client.get(
        "/api/archive/search",
        params={**params, "query": "searchable"},
    )
    dashboard_response = client.get("/api/archive/dashboard", params=params)
    unconfirmed_delete = client.delete("/api/archive", params=params)
    confirmed_delete = client.delete(
        "/api/archive",
        params={**params, "confirm": "true"},
    )

    assert summary_response.status_code == 200
    assert summary_response.json()["dataset_counts"]["liked_songs"] == 1
    assert search_response.json()[0]["record"]["name"] == "Searchable Track"
    assert "Spotify Exporter Insights" in dashboard_response.text
    assert unconfirmed_delete.status_code == 400
    assert confirmed_delete.json()["status"] == "deleted"
    assert not archive_path.exists()


def test_archive_api_rejects_foreign_database_and_oversized_search(tmp_path) -> None:
    foreign_path = tmp_path / "foreign.sqlite3"
    with sqlite3.connect(foreign_path) as connection:
        connection.execute("CREATE TABLE unrelated (value TEXT)")

    invalid_archive = client.get(
        "/api/archive/summary",
        params={"archive_path": str(foreign_path)},
    )
    oversized_search = client.get(
        "/api/archive/search",
        params={
            "archive_path": str(foreign_path),
            "query": "anything",
            "limit": 201,
        },
    )

    assert invalid_archive.status_code == 422
    assert "not a valid Spotify Exporter archive" in invalid_archive.json()["detail"]
    assert oversized_search.status_code == 422


@patch("spotify_exporter.web.clear_token_cache", return_value=None)
def test_token_cache_deletion_requires_confirmation(mock_clear):
    unconfirmed = client.delete("/api/token-cache")
    confirmed = client.delete("/api/token-cache", params={"confirm": "true"})

    assert unconfirmed.status_code == 400
    assert confirmed.json()["status"] == "not_found"
    mock_clear.assert_called_once_with()
