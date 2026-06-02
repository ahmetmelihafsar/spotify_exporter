import argparse
import sys

from loguru import logger

from spotify_exporter.core import (
    ExportRequest,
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

    messages = core.execute_export(req)
    for msg in messages:
        if "Error" in msg:
            logger.error(msg)
        else:
            logger.info(msg)


if __name__ == "__main__":
    main()
