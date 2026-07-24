import json

import pytest

from spotify_exporter.resume import ResumeError, load_resume_state


def _manifest(
    output_directory,
    *,
    status: str = "cancelled",
    export_format: str = "json",
) -> dict[str, object]:
    data_path = output_directory / "liked_songs.json"
    data_path.write_text('[{"id":"track-1"}]\n', encoding="utf-8")
    return {
        "request": {
            "data_type": "all",
            "format": export_format,
            "time_range": "medium_term",
            "output_mode": "overwrite",
        },
        "started_at": "2026-07-25T10:00:00Z",
        "status": status,
        "datasets": {
            "liked_songs": {
                "records": 1,
                "files": [str(data_path)],
            },
            "missing": {
                "records": 1,
                "files": [str(output_directory / "missing.json")],
            },
        },
    }


def test_resume_state_keeps_only_present_compatible_checkpoints(tmp_path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(_manifest(tmp_path)), encoding="utf-8")

    state = load_resume_state(
        manifest_path,
        {
            "data_type": "all",
            "format": "json",
            "time_range": "medium_term",
            "output_mode": "resume",
        },
    )

    assert state.started_at == "2026-07-25T10:00:00Z"
    assert list(state.datasets) == ["liked_songs"]


def test_resume_rejects_completed_or_incompatible_runs(tmp_path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(_manifest(tmp_path, status="completed")),
        encoding="utf-8",
    )

    with pytest.raises(ResumeError, match="already completed"):
        load_resume_state(
            manifest_path,
            {"data_type": "all", "format": "json", "time_range": "medium_term"},
        )

    manifest_path.write_text(
        json.dumps(_manifest(tmp_path, export_format="csv")),
        encoding="utf-8",
    )
    with pytest.raises(ResumeError, match="different format"):
        load_resume_state(
            manifest_path,
            {"data_type": "all", "format": "json", "time_range": "medium_term"},
        )
