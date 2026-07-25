import argparse
import sys
from typing import cast

from loguru import logger

from spotify_exporter.archive import default_archive_path
from spotify_exporter.auth import (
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
from spotify_exporter.progress import ExportCancelled
from spotify_exporter.request import DataType, ExportFormat, OutputMode, TimeRange


def setup_logger() -> None:
    logger.remove()
    logger.add(
        sys.stderr,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        level="INFO",
    )


def main() -> None:
    setup_logger()

    parser = argparse.ArgumentParser(description="Spotify Data Exporter CLI")

    parser.add_argument(
        "--data",
        type=str,
        choices=[
            "liked_songs",
            "playlists",
            "top_tracks",
            "top_artists",
            "recently_played",
            "saved_albums",
            "followed_artists",
            "saved_shows",
            "saved_episodes",
            "saved_audiobooks",
            "all",
        ],
        help="The type of data you want to export. Required unless --check-setup is used.",
    )

    parser.add_argument(
        "--time-range",
        type=str,
        choices=["short_term", "medium_term", "long_term"],
        default="medium_term",
        help="Time range for top items. (Default: medium_term)",
    )

    parser.add_argument(
        "--format",
        type=str,
        choices=["csv", "json", "both"],
        default="csv",
        help="Export format. (Default: csv)",
    )

    parser.add_argument(
        "--out-dir",
        type=str,
        default="exports",
        help="Directory to save the exports. (Default: 'exports')",
    )

    parser.add_argument(
        "--output-mode",
        choices=["timestamped", "fail", "overwrite", "resume"],
        default="timestamped",
        help=(
            "Output safety policy: create a timestamped run directory (default), "
            "require an empty directory, atomically overwrite existing files, or "
            "resume an interrupted run from its manifest checkpoints."
        ),
    )

    parser.add_argument(
        "--archive",
        nargs="?",
        const=str(default_archive_path()),
        default=None,
        metavar="PATH",
        help=(
            "Persist records and run snapshots in SQLite. With no PATH, use the "
            "operating system's private application-data directory."
        ),
    )

    parser.add_argument(
        "--check-setup",
        action="store_true",
        help="Validate Spotify OAuth settings and callback port without exporting data.",
    )

    parser.add_argument(
        "--setup-guide",
        action="store_true",
        help="Show the complete Spotify Developer setup steps without exporting data.",
    )

    parser.add_argument(
        "--logout",
        action="store_true",
        help="Delete Spotify Exporter's local OAuth token cache, then exit.",
    )

    args = parser.parse_args()

    if args.setup_guide:
        _log_setup_guide()
        return

    if args.logout:
        removed_path = clear_token_cache()
        if removed_path is None:
            logger.info("No cached Spotify login exists.")
        else:
            logger.success(f"Removed cached Spotify login: {removed_path}")
        return

    if args.check_setup:
        try:
            setup = inspect_spotify_setup()
        except SpotifySetupError as exc:
            logger.error(str(exc))
            _log_setup_guide()
            raise SystemExit(1) from exc

        logger.success("Spotify setup is valid.")
        logger.info("Authentication flow: Authorization Code with PKCE")
        logger.info(f"Automatic callback: {setup.redirect_uri}")
        logger.info(f"Token cache: {setup.cache_path}")
        return

    if args.data is None:
        parser.error("--data is required unless --check-setup or --setup-guide is used.")

    req = ExportRequest(
        data_type=cast(DataType, args.data),
        format=cast(ExportFormat, args.format),
        time_range=cast(TimeRange, args.time_range),
        out_dir=args.out_dir,
        output_mode=cast(OutputMode, args.output_mode),
        archive_path=args.archive,
    )

    core = SpotifyExporterCore()
    logger.info("Starting CLI export process...")

    try:
        messages = core.execute_export(req)
    except (ExportCancelled, KeyboardInterrupt) as exc:
        logger.warning("Export cancelled.")
        raise SystemExit(130) from exc
    except SpotifyAuthenticationError as exc:
        logger.error(str(exc))
        raise SystemExit(1) from exc
    except Exception as exc:
        logger.exception("Export failed")
        raise SystemExit(1) from exc

    for msg in messages:
        logger.info(msg)


def _log_setup_guide() -> None:
    """Write the canonical Spotify setup steps to the CLI logger."""
    logger.info("Spotify setup guide:")
    for step_number, step in enumerate(get_spotify_setup_steps(), start=1):
        logger.info(f"{step_number}. {step}")


if __name__ == "__main__":
    main()
