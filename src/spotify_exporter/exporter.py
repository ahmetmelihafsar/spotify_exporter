import csv
import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from loguru import logger


def export_to_csv(
    data: list[dict[str, Any]],
    filename: str,
    *,
    overwrite: bool = False,
) -> None:
    """
    Export a list of dictionaries to a CSV file atomically.

    Args:
        data: List of dictionaries to export.
        filename: Destination path for the CSV file.
        overwrite: Whether an existing destination may be replaced.
    """
    if not data:
        logger.warning(f"No data to export to {filename}. Skipping CSV creation.")
        return

    path = Path(filename)

    def write_csv(temporary_path: Path) -> None:
        keys = data[0].keys()
        with temporary_path.open(mode="w", newline="", encoding="utf-8") as f:
            dict_writer = csv.DictWriter(f, fieldnames=keys)
            dict_writer.writeheader()
            dict_writer.writerows(data)
            f.flush()
            os.fsync(f.fileno())

    _atomic_write(path, write_csv, overwrite=overwrite)
    logger.success(f"Data successfully exported to CSV at: {path.absolute()}")


def export_to_json(
    data: list[dict[str, Any]],
    filename: str,
    *,
    overwrite: bool = False,
) -> None:
    """
    Export a list of dictionaries to a JSON file atomically.

    Args:
        data: List of dictionaries to export.
        filename: Destination path for the JSON file.
        overwrite: Whether an existing destination may be replaced.
    """
    if not data:
        logger.warning(f"No data to export to {filename}. Skipping JSON creation.")
        return

    path = Path(filename)

    def write_json(temporary_path: Path) -> None:
        with temporary_path.open(mode="w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())

    _atomic_write(path, write_json, overwrite=overwrite)
    logger.success(f"Data successfully exported to JSON at: {path.absolute()}")


def export_manifest(data: dict[str, Any], filename: str) -> None:
    """Atomically write an export manifest, replacing its previous state."""
    path = Path(filename)

    def write_json(temporary_path: Path) -> None:
        with temporary_path.open(mode="w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())

    _atomic_write(path, write_json, overwrite=True)


def _atomic_write(
    path: Path,
    writer: Callable[[Path], None],
    *,
    overwrite: bool,
) -> None:
    """Write through a sibling temporary file and atomically replace the target."""
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing export: {path}. "
            "Choose timestamped output or explicitly enable overwrite mode."
        )

    file_descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    os.close(file_descriptor)
    temporary_path = Path(temporary_name)

    try:
        writer(temporary_path)
        if path.exists() and not overwrite:
            raise FileExistsError(f"Export appeared while writing: {path}")
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)
