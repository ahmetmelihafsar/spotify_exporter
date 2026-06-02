# Agents Guide

## Overview
This document contains guidelines for AI agents working on the `spotify-exporter` repository. It outlines project architecture, coding standards, formatting rules, and tool preferences.

## Project Structure
- `pyproject.toml`: The single source of truth for dependencies, metadata, and tool configuration (Ruff, Mypy, Pyright).
- `src/spotify_exporter/`:
  - `core.py`: **The Common Interface**. Houses `SpotifyExporterCore` and `ExportRequest`. All business logic runs through this.
  - `auth.py`, `fetcher.py`, `exporter.py`: Helpers for the core logic.
  - `cli.py`: Command Line Interface (`spotify-cli`).
  - `tui.py`: Textual Terminal UI (`spotify-tui`).
  - `web.py`: FastAPI Web API (`spotify-web`).

## Design Philosophy
**Single Source of Truth for Logic:** To ensure nothing is missed across interfaces, the `cli.py`, `tui.py`, and `web.py` files MUST ONLY act as presentation layers. They construct an `ExportRequest` and pass it to `SpotifyExporterCore().execute_export()`. Never implement data-fetching or file-writing logic directly in the interface files.

**Anti-Bloat & Refactoring Rule (The 650-Line Limit):**
There is a strict CI/pre-commit check (`scripts/check_line_length.sh`) that will fail if any Python file exceeds 650 lines.
*If you hit this limit, you must stop and think like a senior software engineer.* Do not just pile on code or disable the check. Re-evaluate the architecture. Is the file doing too much? Should a complex class be extracted? Refactor cleanly and strictly adhere to Single Responsibility Principle, but avoid over-engineering—keep boundaries tight and pragmatic.

## Coding Standards

### Toolchain
- **Package Management:** `uv`. Do not use `pip` directly. Run scripts with `uv run`.
- **Pre-commit Hooks:** Run `uv run pre-commit run --all-files` to ensure code is formatted, type-safe, and passes length checks before committing.
- **Linting & Formatting:** `ruff` (automatically run via pre-commit).
- **Type Checking:**
  - `mypy`: Run `uv run mypy src/`.
  - `pyright`: Run `uv run pyright` (configured in strict mode, also run via pre-commit).

### Style and Types
- Use Python 3.12+ features (e.g., `list[dict[str, Any]]` instead of `typing.List`).
- All public functions and modules must have Google-style or standard Sphinx docstrings.
- Ensure strict type annotations for all function parameters and return types.

### Error Handling & Logging
- Use `loguru` (`from loguru import logger`) for all output instead of standard `print()` or `logging`.
- In FastAPI, map core errors to appropriate HTTP exceptions.
