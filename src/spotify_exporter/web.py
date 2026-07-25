import asyncio
import json
import sys
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from loguru import logger
from pydantic import BaseModel

from spotify_exporter.archive import (
    ArchiveSchemaError,
    default_archive_path,
    delete_archive,
)
from spotify_exporter.auth import (
    SPOTIFY_DASHBOARD_URL,
    SpotifySetupError,
    clear_token_cache,
    get_spotify_setup_steps,
    inspect_spotify_setup,
)
from spotify_exporter.core import (
    ExportRequest,
    SpotifyAuthenticationError,
    SpotifyExporterCore,
)
from spotify_exporter.insights import ArchiveInsights, render_dashboard
from spotify_exporter.jobs import ExportJobManager
from spotify_exporter.request import DataType, ExportFormat, OutputMode, TimeRange


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    """Configure application-level resources for the server lifetime."""
    logger.remove()
    logger.add(sys.stderr, level="INFO")
    logger.info("Starting up FastAPI application...")
    yield


app = FastAPI(
    title="Spotify Exporter API",
    description=(
        "Local Spotify export API. Before the first export, configure a Spotify "
        "Developer Web API app with http://127.0.0.1:8080/callback and set "
        "SPOTIPY_CLIENT_ID. See docs/SPOTIFY_SETUP.md."
    ),
    lifespan=lifespan,
)
job_manager = ExportJobManager()


class ExportRequestPayload(BaseModel):
    data_type: DataType
    format: ExportFormat
    time_range: TimeRange = "medium_term"
    out_dir: str = "exports"
    output_mode: OutputMode = "timestamped"
    archive_path: str | None = None


def get_core() -> SpotifyExporterCore:
    """Return an isolated exporter core for one API request."""
    return SpotifyExporterCore()


def get_job_manager() -> ExportJobManager:
    """Return the process-local background export registry."""
    return job_manager


@app.post("/api/export", response_class=JSONResponse)
def export_data(
    payload: ExportRequestPayload,
    core: Annotated[SpotifyExporterCore, Depends(get_core)],
) -> JSONResponse:
    """Export Spotify data using a request-scoped core instance."""
    req = _payload_to_request(payload)

    try:
        messages = core.execute_export(req)
        return JSONResponse(content={"status": "success", "messages": messages})
    except SpotifyAuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Export failed")
        raise HTTPException(status_code=500, detail="Spotify export failed.") from exc


@app.post("/api/jobs", status_code=status.HTTP_202_ACCEPTED)
def create_export_job(
    payload: ExportRequestPayload,
    manager: Annotated[ExportJobManager, Depends(get_job_manager)],
) -> dict[str, Any]:
    """Queue an export without blocking the HTTP request."""
    return manager.create(_payload_to_request(payload))


@app.get("/api/jobs/{job_id}")
def get_export_job(
    job_id: str,
    manager: Annotated[ExportJobManager, Depends(get_job_manager)],
) -> dict[str, Any]:
    """Return current background export state."""
    try:
        return manager.snapshot(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/jobs/{job_id}")
def cancel_export_job(
    job_id: str,
    manager: Annotated[ExportJobManager, Depends(get_job_manager)],
) -> dict[str, Any]:
    """Request cooperative background export cancellation."""
    try:
        return manager.cancel(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/jobs/{job_id}/events")
def stream_export_events(
    job_id: str,
    manager: Annotated[ExportJobManager, Depends(get_job_manager)],
    after: int = Query(default=0, ge=0),
) -> StreamingResponse:
    """Stream replayable progress events as server-sent events."""
    try:
        manager.snapshot(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return StreamingResponse(
        _event_stream(manager, job_id, after),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    """Report API availability; Spotify authentication is checked per export."""
    return {"status": "ok"}


@app.get("/api/setup")
def setup_check() -> dict[str, Any]:
    """Return non-secret Spotify setup status and canonical instructions."""
    response: dict[str, Any] = {
        "dashboard_url": SPOTIFY_DASHBOARD_URL,
        "steps": list(get_spotify_setup_steps()),
    }

    try:
        setup = inspect_spotify_setup()
    except SpotifySetupError as exc:
        return {
            **response,
            "status": "needs_configuration",
            "message": str(exc),
        }

    return {
        **response,
        "status": "ready",
        "authentication_flow": "authorization_code_with_pkce",
        "redirect_uri": setup.redirect_uri,
        "token_cache": str(setup.cache_path),
    }


@app.get("/api/archive/summary")
def archive_summary(
    archive_path: str = Query(default_factory=lambda: str(default_archive_path())),
) -> dict[str, Any]:
    """Return local archive statistics without contacting Spotify."""
    insights = _open_insights(archive_path)
    try:
        return insights.summary()
    finally:
        insights.close()


@app.get("/api/archive/search")
def archive_search(
    query: str = Query(min_length=1),
    archive_path: str = Query(default_factory=lambda: str(default_archive_path())),
    dataset: str | None = None,
    limit: int = Query(default=100, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Search local normalized archive records."""
    insights = _open_insights(archive_path)
    try:
        return insights.search(query, dataset=dataset, limit=limit)
    finally:
        insights.close()


@app.get("/api/archive/dashboard", response_class=HTMLResponse)
def archive_dashboard(
    archive_path: str = Query(default_factory=lambda: str(default_archive_path())),
) -> HTMLResponse:
    """Render the latest local archive dashboard."""
    insights = _open_insights(archive_path)
    try:
        summary, comparison = insights.latest_dashboard_data()
    finally:
        insights.close()
    return HTMLResponse(render_dashboard(summary, comparison))


@app.delete("/api/archive")
def remove_archive(
    manager: Annotated[ExportJobManager, Depends(get_job_manager)],
    archive_path: str = Query(default_factory=lambda: str(default_archive_path())),
    confirm: bool = False,
) -> dict[str, Any]:
    """Delete a validated local archive after explicit confirmation."""
    if not confirm:
        raise HTTPException(status_code=400, detail="Set confirm=true to delete the archive.")
    normalized_path = str(Path(archive_path).expanduser())
    if manager.has_active_jobs(archive_path=normalized_path):
        raise HTTPException(
            status_code=409,
            detail="An active export is using this archive.",
        )
    try:
        removed = delete_archive(Path(normalized_path))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "deleted" if removed else "not_found", "files": list(map(str, removed))}


@app.delete("/api/token-cache")
def remove_token_cache(
    manager: Annotated[ExportJobManager, Depends(get_job_manager)],
    confirm: bool = False,
) -> dict[str, Any]:
    """Remove the local OAuth token only when no export is active."""
    if not confirm:
        raise HTTPException(status_code=400, detail="Set confirm=true to clear the token cache.")
    if manager.has_active_jobs():
        raise HTTPException(status_code=409, detail="An export is currently active.")
    removed = clear_token_cache()
    return {
        "status": "deleted" if removed is not None else "not_found",
        "path": str(removed) if removed is not None else None,
    }


def _payload_to_request(payload: ExportRequestPayload) -> ExportRequest:
    """Translate a validated HTTP payload to the common core request."""
    return ExportRequest(
        data_type=payload.data_type,
        format=payload.format,
        time_range=payload.time_range,
        out_dir=payload.out_dir,
        output_mode=payload.output_mode,
        archive_path=payload.archive_path,
    )


def _open_insights(archive_path: str) -> ArchiveInsights:
    """Open local insights with an HTTP-appropriate missing-file response."""
    try:
        return ArchiveInsights(Path(archive_path))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ArchiveSchemaError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


async def _event_stream(
    manager: ExportJobManager,
    job_id: str,
    after: int,
) -> AsyncIterator[str]:
    """Yield stored and live job events using SSE framing."""
    cursor = after
    while True:
        events, terminal = manager.events_since(job_id, cursor)
        for event in events:
            cursor = event.sequence
            yield (
                f"id: {event.sequence}\n"
                f"event: progress\n"
                f"data: {json.dumps(asdict(event), ensure_ascii=False)}\n\n"
            )
        if terminal:
            snapshot = manager.snapshot(job_id)
            yield f"event: status\ndata: {json.dumps(snapshot, ensure_ascii=False)}\n\n"
            return
        await asyncio.sleep(0.2)


def main() -> None:
    """Run the local web server without a development file watcher."""
    uvicorn.run("spotify_exporter.web:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
