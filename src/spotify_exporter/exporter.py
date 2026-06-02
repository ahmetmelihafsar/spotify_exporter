import csv
import json
from pathlib import Path
from typing import Any

from loguru import logger


def export_to_csv(data: list[dict[str, Any]], filename: str) -> None:
    """
    Exports a list of dictionaries to a CSV file.

    Args:
        data: List of dictionaries to export.
        filename: Destination path for the CSV file.
    """
    if not data:
        logger.warning(f"No data to export to {filename}. Skipping CSV creation.")
        return

    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)

    try:
        keys = data[0].keys()
        with path.open(mode="w", newline="", encoding="utf-8") as f:
            dict_writer = csv.DictWriter(f, fieldnames=keys)
            dict_writer.writeheader()
            dict_writer.writerows(data)
        logger.success(f"Data successfully exported to CSV at: {path.absolute()}")
    except Exception as e:
        logger.error(f"Failed to export to CSV: {e}")
        raise


def export_to_json(data: list[dict[str, Any]], filename: str) -> None:
    """
    Exports a list of dictionaries to a JSON file.

    Args:
        data: List of dictionaries to export.
        filename: Destination path for the JSON file.
    """
    if not data:
        logger.warning(f"No data to export to {filename}. Skipping JSON creation.")
        return

    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)

    try:
        with path.open(mode="w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        logger.success(f"Data successfully exported to JSON at: {path.absolute()}")
    except Exception as e:
        logger.error(f"Failed to export to JSON: {e}")
        raise
