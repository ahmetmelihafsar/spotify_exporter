import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated, Any

import uvicorn
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import BaseModel

from spotify_exporter.auth import (
    SPOTIFY_DASHBOARD_URL,
    SpotifySetupError,
    get_spotify_setup_steps,
    inspect_spotify_setup,
)
from spotify_exporter.core import (
    DataType,
    ExportFormat,
    ExportRequest,
    OutputMode,
    SpotifyAuthenticationError,
    SpotifyExporterCore,
    TimeRange,
)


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


@app.post("/api/export", response_class=JSONResponse)
def export_data(
    payload: ExportRequestPayload,
    core: Annotated[SpotifyExporterCore, Depends(get_core)],
) -> JSONResponse:
    """Export Spotify data using a request-scoped core instance."""
    req = ExportRequest(
        data_type=payload.data_type,
        format=payload.format,
        time_range=payload.time_range,
        out_dir=payload.out_dir,
        output_mode=payload.output_mode,
        archive_path=payload.archive_path,
    )

    try:
        messages = core.execute_export(req)
        return JSONResponse(content={"status": "success", "messages": messages})
    except SpotifyAuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Export failed")
        raise HTTPException(status_code=500, detail="Spotify export failed.") from exc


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


def main() -> None:
    """Run the local web server without a development file watcher."""
    uvicorn.run("spotify_exporter.web:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
