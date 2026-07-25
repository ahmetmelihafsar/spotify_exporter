import csv
import json
import os
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO, cast

from loguru import logger


@dataclass(frozen=True)
class DatasetExportResult:
    """Files and record count produced by one iterable dataset."""

    records: int
    files: list[str]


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


def export_text(content: str, path: Path, *, overwrite: bool = False) -> None:
    """Atomically write a UTF-8 text artifact."""

    def write_text(temporary_path: Path) -> None:
        with temporary_path.open(mode="w", encoding="utf-8") as file_handle:
            file_handle.write(content)
            file_handle.flush()
            os.fsync(file_handle.fileno())

    _atomic_write(path, write_text, overwrite=overwrite)


def load_export_records(files: list[str]) -> list[dict[str, Any]]:
    """Load records from a prior JSON or CSV export for resume orchestration."""
    json_path = next((Path(path) for path in files if Path(path).suffix == ".json"), None)
    if json_path is not None:
        parsed: object = json.loads(json_path.read_text(encoding="utf-8"))
        if not isinstance(parsed, list):
            raise ValueError(f"Resume JSON is not a record list: {json_path}")
        records: list[dict[str, Any]] = []
        for value in cast(list[object], parsed):
            if isinstance(value, dict):
                record = cast(dict[object, Any], value)
                records.append({str(key): item for key, item in record.items()})
        return records

    csv_path = next((Path(path) for path in files if Path(path).suffix == ".csv"), None)
    if csv_path is not None:
        with csv_path.open(newline="", encoding="utf-8") as csv_file:
            return [dict(record) for record in csv.DictReader(csv_file)]
    return []


def export_records(
    data: Iterable[dict[str, Any]],
    base_path: Path,
    *,
    include_csv: bool,
    include_json: bool,
    overwrite: bool,
) -> DatasetExportResult:
    """Consume records once while atomically preparing CSV and JSON outputs.

    Args:
        data: An iterable of dictionary records.
        base_path: Destination path without a file extension.
        include_csv: Whether to create a CSV file.
        include_json: Whether to create a JSON file.
        overwrite: Whether existing destination files may be replaced.

    Returns:
        Record count and the files created. Empty iterables create no files.
    """
    destinations: list[Path] = []
    if include_csv:
        destinations.append(base_path.with_suffix(".csv"))
    if include_json:
        destinations.append(base_path.with_suffix(".json"))
    if not destinations:
        raise ValueError("At least one export format must be selected.")

    base_path.parent.mkdir(parents=True, exist_ok=True)
    for destination in destinations:
        if destination.exists() and not overwrite:
            raise FileExistsError(
                f"Refusing to overwrite existing export: {destination}. "
                "Choose timestamped output or explicitly enable overwrite mode."
            )

    temporary_paths = {
        destination: _create_temporary_path(destination) for destination in destinations
    }
    csv_file: TextIO | None = None
    json_file: TextIO | None = None
    count = 0

    try:
        if include_csv:
            csv_file = temporary_paths[base_path.with_suffix(".csv")].open(
                mode="w",
                newline="",
                encoding="utf-8",
            )
        if include_json:
            json_file = temporary_paths[base_path.with_suffix(".json")].open(
                mode="w",
                encoding="utf-8",
            )
            json_file.write("[\n")

        csv_writer: csv.DictWriter[str] | None = None
        for record in data:
            if csv_file is not None:
                if csv_writer is None:
                    csv_writer = csv.DictWriter(csv_file, fieldnames=record.keys())
                    csv_writer.writeheader()
                csv_writer.writerow(record)
            if json_file is not None:
                if count:
                    json_file.write(",\n")
                json_file.write("  ")
                json.dump(record, json_file, ensure_ascii=False)
            count += 1

        if count == 0:
            if overwrite:
                for destination in destinations:
                    destination.unlink(missing_ok=True)
            return DatasetExportResult(records=0, files=[])

        if json_file is not None:
            json_file.write("\n]\n")

        for file_handle in (csv_file, json_file):
            if file_handle is not None:
                file_handle.flush()
                os.fsync(file_handle.fileno())
                file_handle.close()

        for destination, temporary_path in temporary_paths.items():
            if destination.exists() and not overwrite:
                raise FileExistsError(f"Export appeared while writing: {destination}")
            os.replace(temporary_path, destination)

        return DatasetExportResult(
            records=count,
            files=[str(destination) for destination in destinations],
        )
    finally:
        for file_handle in (csv_file, json_file):
            if file_handle is not None and not file_handle.closed:
                file_handle.close()
        for temporary_path in temporary_paths.values():
            temporary_path.unlink(missing_ok=True)


def _create_temporary_path(destination: Path) -> Path:
    """Create and close a sibling temporary file for an atomic export."""
    file_descriptor, temporary_name = tempfile.mkstemp(
        dir=destination.parent,
        prefix=f".{destination.name}.",
        suffix=".tmp",
    )
    os.close(file_descriptor)
    return Path(temporary_name)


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
