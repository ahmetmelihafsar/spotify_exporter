import sys
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import BaseModel

from spotify_exporter.core import (
    DataType,
    ExportFormat,
    ExportRequest,
    SpotifyExporterCore,
    TimeRange,
)

app = FastAPI(title="Spotify Exporter API")
core = SpotifyExporterCore()


class ExportRequestPayload(BaseModel):
    data_type: DataType
    format: ExportFormat
    time_range: TimeRange = "medium_term"
    out_dir: str = "exports"


@app.on_event("startup")  # pyright: ignore[reportDeprecated]
def startup_event() -> None:
    logger.remove()
    logger.add(sys.stderr, level="INFO")
    logger.info("Starting up FastAPI application...")


@app.post("/api/export", response_class=JSONResponse)
def export_data(payload: ExportRequestPayload) -> JSONResponse:
    req = ExportRequest(
        data_type=payload.data_type,
        format=payload.format,
        time_range=payload.time_range,
        out_dir=payload.out_dir,
    )

    try:
        messages = core.execute_export(req)
        # Check if auth failed
        if any("Could not authenticate" in msg for msg in messages):
            raise HTTPException(status_code=401, detail="Spotify authentication failed.")

        return JSONResponse(content={"status": "success", "messages": messages})
    except HTTPException:
        # Re-raise HTTP exceptions so they don't get caught by the generic Exception block
        raise
    except Exception as e:
        logger.exception("Export failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {"status": "ok", "authenticated": core.is_authenticated()}


def main() -> None:
    """Run the web server."""
    uvicorn.run("spotify_exporter.web:app", host="127.0.0.1", port=8000, reload=True)


if __name__ == "__main__":
    main()
