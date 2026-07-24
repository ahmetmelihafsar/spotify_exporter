import argparse
import sys

from loguru import logger

from spotify_exporter.core import (
    ExportRequest,
    SpotifyAuthenticationError,
    SpotifyExporterCore,
)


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
        choices=["liked_songs", "playlists", "top_tracks", "top_artists", "all"],
        required=True,
        help="The type of data you want to export.",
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

    args = parser.parse_args()

    req = ExportRequest(
        data_type=args.data,  # type: ignore
        format=args.format,  # type: ignore
        time_range=args.time_range,  # type: ignore
        out_dir=args.out_dir,
    )

    core = SpotifyExporterCore()
    logger.info("Starting CLI export process...")

    try:
        messages = core.execute_export(req)
    except SpotifyAuthenticationError as exc:
        logger.error(str(exc))
        raise SystemExit(1) from exc
    except Exception as exc:
        logger.exception("Export failed")
        raise SystemExit(1) from exc

    for msg in messages:
        logger.info(msg)


if __name__ == "__main__":
    main()
