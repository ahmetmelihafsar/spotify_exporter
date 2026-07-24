"""Safe helpers for presenting local exporter artifacts."""

import webbrowser
from pathlib import Path


def open_local_directory(path: Path) -> Path:
    """Open an existing local directory in the platform's file browser."""
    directory = path.expanduser().resolve()
    if not directory.is_dir():
        raise FileNotFoundError(f"Directory does not exist: {directory}")
    webbrowser.open(directory.as_uri())
    return directory
