import argparse
import sys
from typing import Any

from loguru import logger

from spotify_exporter.auth import get_spotify_client
from spotify_exporter.exporter import export_to_csv, export_to_json
from spotify_exporter.fetcher import fetch_liked_songs, fetch_playlists, fetch_top_items


def setup_logger() -> None:
    """Configures the loguru logger with a clean format."""
    logger.remove()
    logger.add(
        sys.stderr,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        level="INFO",
    )


def main() -> None:
    """Main CLI entry point."""
    setup_logger()

    parser = argparse.ArgumentParser(description="Spotify Data Exporter")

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

    try:
        sp = get_spotify_client()
    except Exception:
        logger.error("Could not authenticate with Spotify. Exiting.")
        sys.exit(1)

    tasks: list[tuple[str, list[dict[str, Any]]]] = []

    if args.data in ["liked_songs", "all"]:
        tasks.append(("liked_songs", fetch_liked_songs(sp)))

    if args.data in ["playlists", "all"]:
        tasks.append(("playlists", fetch_playlists(sp)))

    if args.data in ["top_tracks", "all"]:
        tasks.append(
            (
                f"top_tracks_{args.time_range}",
                fetch_top_items(sp, item_type="tracks", time_range=args.time_range),
            )
        )

    if args.data in ["top_artists", "all"]:
        tasks.append(
            (
                f"top_artists_{args.time_range}",
                fetch_top_items(sp, item_type="artists", time_range=args.time_range),
            )
        )

    if not tasks:
        logger.warning("No tasks to run.")
        sys.exit(0)

    for name, data in tasks:
        if not data:
            logger.warning(f"No data returned for {name}, skipping export.")
            continue

        csv_file = f"{args.out_dir}/{name}.csv"
        json_file = f"{args.out_dir}/{name}.json"

        if args.format in ["csv", "both"]:
            export_to_csv(data, csv_file)

        if args.format in ["json", "both"]:
            export_to_json(data, json_file)

    logger.success("All requested exports completed successfully!")


if __name__ == "__main__":
    main()
