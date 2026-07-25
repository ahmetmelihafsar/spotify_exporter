"""Generate sanitized desktop tutorial screenshots from synthetic local data."""

import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from loguru import logger
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from spotify_exporter.archive import ArchiveStore, delete_archive
from spotify_exporter.gui import APP_STYLESHEET, SpotifyExporterGUI

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCREENSHOT_DIRECTORY = PROJECT_ROOT / "docs" / "screenshots"
DEMO_ARCHIVE = PROJECT_ROOT / "build" / "screenshot-demo.sqlite3"
SCREENSHOT_WIDTH = 800
SCREENSHOT_HEIGHT = 768


def main() -> None:
    """Render the complete documented desktop workflow with no personal data."""
    SCREENSHOT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    DEMO_ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    if DEMO_ARCHIVE.exists():
        delete_archive(DEMO_ARCHIVE)
    _build_demo_archive(DEMO_ARCHIVE)

    application = QApplication([])
    application.setStyle("Fusion")
    application.setStyleSheet(APP_STYLESHEET)
    window = SpotifyExporterGUI()
    try:
        window.client_id_input.setText("your-client-id-from-spotify")
        window.resize(SCREENSHOT_WIDTH, SCREENSHOT_HEIGHT)
        window.show()
        _capture(application, window, "01-spotify-connection.png")

        window.data_combo.setCurrentIndex(window.data_combo.findData("all"))
        _capture(application, window, "02-choose-data.png")

        window.format_combo.setCurrentIndex(window.format_combo.findData("both"))
        window.out_dir_input.setText("demo-exports")
        window.archive_mode_combo.setCurrentIndex(window.archive_mode_combo.findData("custom"))
        window.archive_path_input.setText(str(DEMO_ARCHIVE.relative_to(PROJECT_ROOT)))
        _capture(application, window, "03-configure-export.png")

        window.data_combo.setCurrentIndex(window.data_combo.findData("saved_audiobooks"))
        window.log_output.setPlainText(
            "Spotify setup is ready.\n"
            "Fetching saved audiobooks…\n"
            "No saved audiobooks were found; no data file was created.\n"
            "Manifest written to demo-exports/manifest.json\n"
            "Export completed successfully!"
        )
        _capture(application, window, "04-export-complete.png")

        window.workspace_tabs.setCurrentWidget(window.insights_workspace)
        _wait_for(
            application,
            lambda: window.insights_workspace.overview_worker is None,
        )
        _capture(application, window, "05-insights-overview.png")

        browser = window.insights_workspace.browse_page
        window.insights_workspace.section_tabs.setCurrentWidget(browser)
        _wait_for(
            application,
            lambda: window.insights_workspace.browse_worker is None,
        )
        browser.link_combo.setCurrentIndex(browser.link_combo.findData("available"))
        browser.search()
        _wait_for(
            application,
            lambda: window.insights_workspace.browse_worker is None,
        )
        if browser.table.rowCount():
            browser.table.setCurrentCell(0, 1)
        _capture(application, window, "06-insights-browse.png")

        history = window.insights_workspace.changes_page
        window.insights_workspace.section_tabs.setCurrentWidget(history)
        _wait_for(
            application,
            lambda: window.insights_workspace.run_worker is None,
        )
        if history.run_table.rowCount():
            history.run_table.setCurrentCell(0, 0)
            _wait_for(
                application,
                lambda: window.insights_workspace.changes_worker is None,
            )
        _capture(application, window, "07-insights-changes.png")
    finally:
        window.close()
        delete_archive(DEMO_ARCHIVE)


def _build_demo_archive(path: Path) -> None:
    """Create two synthetic snapshots with listening and ranking changes."""
    archive = ArchiveStore(path)
    first_run = archive.begin_run(
        {"data_type": "all", "format": "both"},
        "demo-exports/first",
    )
    _capture_dataset(
        archive,
        first_run,
        "liked_songs",
        (
            {
                "id": "morning",
                "name": "Morning Light",
                "artists": "North Avenue",
                "url": "https://open.spotify.com/track/demo-morning",
            },
            {"id": "old", "name": "Old Favorite", "artists": "Paper Suns"},
        ),
    )
    _capture_dataset(
        archive,
        first_run,
        "top_tracks_medium_term",
        (
            {
                "id": "morning",
                "name": "Morning Light",
                "artists": "North Avenue",
                "rank": 1,
            },
            {
                "id": "parallel",
                "name": "Parallel Lines",
                "artists": "June Atlas",
                "rank": 2,
            },
        ),
    )
    _capture_dataset(
        archive,
        first_run,
        "recently_played",
        (
            _play("2026-07-20T06:15:00Z", "morning", "Morning Light", "North Avenue", 240000),
            _play("2026-07-20T09:30:00Z", "parallel", "Parallel Lines", "June Atlas", 210000),
        ),
    )
    archive.finish_run(first_run, "completed")

    second_run = archive.begin_run(
        {"data_type": "all", "format": "both"},
        "demo-exports/latest",
    )
    _capture_dataset(
        archive,
        second_run,
        "liked_songs",
        (
            {
                "id": "morning",
                "name": "Morning Light (Remastered)",
                "artists": "North Avenue",
                "url": "https://open.spotify.com/track/demo-morning",
            },
            {
                "id": "night",
                "name": "Night Drive",
                "artists": "Soft Static",
                "url": "https://open.spotify.com/track/demo-night",
            },
            {
                "id": "parallel",
                "name": "Parallel Lines",
                "artists": "June Atlas",
            },
        ),
    )
    _capture_dataset(
        archive,
        second_run,
        "top_tracks_medium_term",
        (
            {
                "id": "parallel",
                "name": "Parallel Lines",
                "artists": "June Atlas",
                "rank": 1,
            },
            {
                "id": "morning",
                "name": "Morning Light",
                "artists": "North Avenue",
                "rank": 3,
            },
            {
                "id": "night",
                "name": "Night Drive",
                "artists": "Soft Static",
                "rank": 2,
            },
        ),
    )
    _capture_dataset(
        archive,
        second_run,
        "recently_played",
        (
            _play("2026-07-21T05:10:00Z", "morning", "Morning Light", "North Avenue", 240000),
            _play("2026-07-21T15:20:00Z", "night", "Night Drive", "Soft Static", 245000),
            _play("2026-07-22T15:40:00Z", "night", "Night Drive", "Soft Static", 245000),
            _play("2026-07-23T18:05:00Z", "night", "Night Drive", "Soft Static", 245000),
            _play("2026-07-24T09:45:00Z", "parallel", "Parallel Lines", "June Atlas", 210000),
            _play("2026-07-25T06:30:00Z", "morning", "Morning Light", "North Avenue", 240000),
        ),
    )
    archive.finish_run(second_run, "partial")
    archive.close()
    _stabilize_demo_timestamps(path)


def _stabilize_demo_timestamps(path: Path) -> None:
    """Replace runtime archive timestamps so repeated captures are byte-stable."""
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            UPDATE export_runs
            SET started_at = CASE output_directory
                WHEN 'demo-exports/first' THEN '2026-07-25T10:00:00Z'
                ELSE '2026-07-25T10:15:00Z'
            END,
            completed_at = CASE output_directory
                WHEN 'demo-exports/first' THEN '2026-07-25T10:01:00Z'
                ELSE '2026-07-25T10:16:00Z'
            END
            """
        )
        first_run = connection.execute(
            """
            SELECT run_id FROM export_runs
            WHERE output_directory = 'demo-exports/first'
            """
        ).fetchone()
        assert first_run is not None
        connection.execute(
            """
            UPDATE archive_records
            SET first_seen_at = '2026-07-25T10:00:00Z',
                last_seen_at = CASE
                    WHEN last_run_id = ? THEN '2026-07-25T10:00:00Z'
                    ELSE '2026-07-25T10:15:00Z'
                END
            """,
            (first_run[0],),
        )


def _capture_dataset(
    archive: ArchiveStore,
    run_id: str,
    dataset: str,
    records: tuple[dict[str, object], ...],
) -> None:
    """Consume one synthetic dataset into a run snapshot."""
    list(archive.capture_dataset(run_id, dataset, records))


def _play(
    played_at: str,
    track_id: str,
    track_name: str,
    artists: str,
    duration_ms: int,
) -> dict[str, object]:
    """Create one synthetic normalized recent-play record."""
    return {
        "played_at": played_at,
        "track_id": track_id,
        "track_name": track_name,
        "artists": artists,
        "duration_ms": duration_ms,
    }


def _wait_for(
    application: QApplication,
    predicate: Callable[[], bool],
    *,
    timeout_seconds: float = 10,
) -> None:
    """Process Qt events until a background local read completes."""
    deadline = time.monotonic() + timeout_seconds
    while not predicate():
        if time.monotonic() >= deadline:
            raise TimeoutError("Timed out while rendering a desktop screenshot.")
        application.processEvents()
        time.sleep(0.01)
    application.processEvents()


def _capture(
    application: QApplication,
    window: SpotifyExporterGUI,
    filename: str,
) -> None:
    """Save one deterministic 800 by 768 PNG tutorial frame."""
    application.processEvents()
    image = (
        window.grab()
        .toImage()
        .scaled(
            SCREENSHOT_WIDTH,
            SCREENSHOT_HEIGHT,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    )
    target = SCREENSHOT_DIRECTORY / filename
    if not image.save(str(target), "PNG"):
        raise OSError(f"Could not save screenshot: {target}")
    logger.info("Captured sanitized desktop screenshot: {}", target)


if __name__ == "__main__":
    main()
