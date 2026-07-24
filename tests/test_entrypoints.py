from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from spotify_exporter.entrypoints import run_gui, run_tui, run_web


@pytest.mark.parametrize(
    ("runner", "missing_dependency", "extra"),
    [
        (run_tui, "textual", "tui"),
        (run_gui, "PySide6", "gui"),
        (run_web, "fastapi", "web"),
    ],
)
def test_optional_entrypoint_reports_install_command(
    runner,
    missing_dependency,
    extra,
) -> None:
    import_error = ModuleNotFoundError(name=missing_dependency)

    with (
        patch("spotify_exporter.entrypoints.import_module", side_effect=import_error),
        patch("spotify_exporter.entrypoints.logger.error") as mock_error,
        pytest.raises(SystemExit) as exc_info,
    ):
        runner()

    assert exc_info.value.code == 2
    assert f"uv sync --extra {extra}" in mock_error.call_args.args[0]


def test_optional_entrypoint_runs_loaded_module() -> None:
    main = Mock()

    with patch(
        "spotify_exporter.entrypoints.import_module",
        return_value=SimpleNamespace(main=main),
    ):
        run_tui()

    main.assert_called_once_with()
