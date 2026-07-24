"""Friendly console entry points for optional presentation dependencies."""

from collections.abc import Callable
from importlib import import_module
from typing import cast

from loguru import logger


def run_tui() -> None:
    """Run the terminal UI or explain how to install its optional dependency."""
    _run_optional_interface(
        "spotify_exporter.tui",
        extra="tui",
        dependency_roots=("textual",),
    )


def run_gui() -> None:
    """Run the native GUI or explain how to install its optional dependency."""
    _run_optional_interface(
        "spotify_exporter.gui",
        extra="gui",
        dependency_roots=("PySide6",),
    )


def run_web() -> None:
    """Run the Web API or explain how to install its optional dependencies."""
    _run_optional_interface(
        "spotify_exporter.web",
        extra="web",
        dependency_roots=("fastapi", "uvicorn"),
    )


def _run_optional_interface(
    module_name: str,
    *,
    extra: str,
    dependency_roots: tuple[str, ...],
) -> None:
    """Import and run one interface with an actionable missing-extra error."""
    try:
        module = import_module(module_name)
    except ModuleNotFoundError as exc:
        missing_name = exc.name or ""
        if any(
            missing_name == dependency or missing_name.startswith(f"{dependency}.")
            for dependency in dependency_roots
        ):
            logger.error(
                f"The {extra} interface is not installed. Install the "
                f"'spotify-exporter[{extra}]' extra; in this checkout run "
                f"'uv sync --extra {extra}', then try again."
            )
            raise SystemExit(2) from exc
        raise

    main = cast(Callable[[], None], module.main)
    main()
