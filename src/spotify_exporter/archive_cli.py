"""Command-line presentation layer for local archive inspection and deletion."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from loguru import logger

from spotify_exporter.archive import (
    ArchiveSchemaError,
    default_archive_path,
    delete_archive,
)
from spotify_exporter.insights import ArchiveInsights
from spotify_exporter.local_files import open_local_directory


def main() -> None:
    """Inspect, search, open, or explicitly delete a local archive."""
    _setup_logger()
    parser = argparse.ArgumentParser(description="Spotify Exporter local archive tools")
    subparsers = parser.add_subparsers(dest="command", required=True)

    summary_parser = subparsers.add_parser("summary", help="Show local archive statistics.")
    _add_archive_argument(summary_parser)

    search_parser = subparsers.add_parser("search", help="Search archived record metadata.")
    search_parser.add_argument("query")
    search_parser.add_argument("--dataset")
    search_parser.add_argument("--limit", type=int, default=100)
    _add_archive_argument(search_parser)

    delete_parser = subparsers.add_parser("delete", help="Delete a validated local archive.")
    delete_parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm permanent deletion of the exact archive path.",
    )
    _add_archive_argument(delete_parser)

    open_parser = subparsers.add_parser("open", help="Open an export directory.")
    open_parser.add_argument("directory")

    args = parser.parse_args()
    try:
        if args.command == "summary":
            _log_json(_read_summary(Path(args.archive)))
        elif args.command == "search":
            _log_json(
                _search(
                    Path(args.archive),
                    args.query,
                    dataset=args.dataset,
                    limit=args.limit,
                )
            )
        elif args.command == "delete":
            if not args.yes:
                parser.error("archive deletion requires --yes")
            removed = delete_archive(Path(args.archive))
            if removed:
                logger.info(f"Deleted validated archive files: {', '.join(map(str, removed))}")
            else:
                logger.info(f"No archive existed at {args.archive}.")
        elif args.command == "open":
            directory = open_local_directory(Path(args.directory))
            logger.info(f"Opened export directory: {directory}")
    except (ArchiveSchemaError, FileNotFoundError, ValueError) as exc:
        logger.error(str(exc))
        raise SystemExit(1) from exc


def _read_summary(path: Path) -> dict[str, Any]:
    """Read a local summary and close its connection."""
    insights = ArchiveInsights(path)
    try:
        return insights.summary()
    finally:
        insights.close()


def _search(
    path: Path,
    query: str,
    *,
    dataset: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    """Search a local archive and close its connection."""
    insights = ArchiveInsights(path)
    try:
        return insights.search(query, dataset=dataset, limit=limit)
    finally:
        insights.close()


def _add_archive_argument(parser: argparse.ArgumentParser) -> None:
    """Add the shared archive path option."""
    parser.add_argument("--archive", default=str(default_archive_path()))


def _log_json(value: object) -> None:
    """Write human-readable JSON through the configured logger."""
    logger.info(json.dumps(value, indent=2, ensure_ascii=False))


def _setup_logger() -> None:
    """Configure a message-only logger suitable for data output."""
    logger.remove()
    logger.add(sys.stdout, format="{message}", level="INFO")


if __name__ == "__main__":
    main()
