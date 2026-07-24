"""Manifest-backed dataset checkpoints for safely resuming interrupted exports."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast


class ResumeError(ValueError):
    """Raised when an output directory cannot be resumed safely."""


@dataclass(frozen=True)
class ResumeDataset:
    """One previously completed and still-present dataset."""

    records: int
    files: list[str]


@dataclass(frozen=True)
class ResumeState:
    """Validated checkpoint state loaded before replacing the old manifest."""

    started_at: str
    datasets: dict[str, ResumeDataset]


def load_resume_state(
    manifest_path: Path,
    request: dict[str, Any],
) -> ResumeState:
    """Load completed dataset checkpoints compatible with a new request."""
    if not manifest_path.is_file():
        raise ResumeError(f"Cannot resume because no manifest exists at {manifest_path}.")
    try:
        parsed: object = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ResumeError(f"Cannot read the previous manifest: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ResumeError("The previous manifest is not a JSON object.")
    manifest = cast(dict[str, Any], parsed)

    status = manifest.get("status")
    if status == "completed":
        raise ResumeError("The previous export already completed; start a new run instead.")
    if status not in {"running", "partial", "failed", "cancelled"}:
        raise ResumeError(f"The previous manifest has an unsupported status: {status!r}.")

    previous_request = manifest.get("request")
    if not isinstance(previous_request, dict):
        raise ResumeError("The previous manifest does not contain a valid request.")
    for field in ("data_type", "format", "time_range"):
        if previous_request.get(field) != request.get(field):
            raise ResumeError(
                f"Cannot resume with a different {field}: "
                f"{previous_request.get(field)!r} != {request.get(field)!r}."
            )

    datasets_value = manifest.get("datasets")
    if not isinstance(datasets_value, dict):
        raise ResumeError("The previous manifest does not contain dataset checkpoints.")

    datasets: dict[str, ResumeDataset] = {}
    for name, entry_value in datasets_value.items():
        if not isinstance(name, str) or not isinstance(entry_value, dict):
            continue
        entry = cast(dict[str, Any], entry_value)
        records = entry.get("records")
        files_value = entry.get("files")
        if not isinstance(records, int) or not isinstance(files_value, list):
            continue
        files = [str(file_path) for file_path in cast(list[object], files_value)]
        if records > 0 and (not files or not all(Path(path).is_file() for path in files)):
            continue
        datasets[name] = ResumeDataset(records=records, files=files)

    return ResumeState(
        started_at=str(manifest.get("started_at") or "unknown"),
        datasets=datasets,
    )
