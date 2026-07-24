import time
from threading import Event

from spotify_exporter.core import ExportRequest
from spotify_exporter.jobs import ExportJobManager
from spotify_exporter.progress import ExportProgress


def _wait_for_terminal(manager: ExportJobManager, job_id: str) -> dict[str, object]:
    for _ in range(100):
        snapshot = manager.snapshot(job_id)
        if snapshot["status"] in {"completed", "failed", "cancelled"}:
            return snapshot
        time.sleep(0.01)
    raise AssertionError("Background job did not reach a terminal state.")


def test_background_job_records_progress_and_completion() -> None:
    def factory(progress_callback, _cancellation_token):
        class SuccessfulCore:
            def execute_export(self, _request):
                progress_callback(
                    ExportProgress(
                        stage="fetching",
                        message="Fetching liked songs.",
                        dataset="liked_songs",
                        records=5,
                    )
                )
                return ["Export completed successfully!"]

        return SuccessfulCore()

    manager = ExportJobManager(core_factory=factory)
    created = manager.create(ExportRequest(data_type="liked_songs", format="json"))
    completed = _wait_for_terminal(manager, str(created["job_id"]))
    events, terminal = manager.events_since(str(created["job_id"]), 0)

    assert completed["status"] == "completed"
    assert completed["messages"] == ["Export completed successfully!"]
    assert events[0].dataset == "liked_songs"
    assert terminal is True


def test_background_job_cancellation_reaches_the_core() -> None:
    started = Event()

    def factory(_progress_callback, cancellation_token):
        class WaitingCore:
            def execute_export(self, _request):
                started.set()
                cancellation_token.wait(10)
                return []

        return WaitingCore()

    manager = ExportJobManager(core_factory=factory)
    created = manager.create(ExportRequest(data_type="liked_songs", format="json"))
    assert started.wait(1)

    manager.cancel(str(created["job_id"]))
    cancelled = _wait_for_terminal(manager, str(created["job_id"]))

    assert cancelled["status"] == "cancelled"
    assert not manager.has_active_jobs()
