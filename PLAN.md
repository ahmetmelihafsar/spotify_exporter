# Spotify Data Exporter Status and Roadmap

## Product goal

Provide one reliable Spotify export engine through command-line, terminal, desktop, and
local HTTP interfaces. Exported data should be useful in spreadsheets and downstream
programs without duplicating business logic between interfaces.

## Delivered

- Authorization Code with PKCE through Spotipy; no Client Secret is stored.
- Spotify-supported `127.0.0.1` loopback redirect.
- Automatic callback capture, setup diagnostics, and per-user token caching.
- Paginated exports for:
  - liked songs;
  - playlist metadata;
  - tracks within every accessible playlist;
  - top tracks;
  - top artists.
- CSV and JSON output.
- Short-, medium-, and long-term top-item ranges.
- CLI, Textual TUI, PySide6 GUI, and FastAPI Web API.
- Request-scoped Web API exporter instances.
- Incremental `all` exports so completed datasets reach disk before later work starts.
- Timestamped output runs, atomic file replacement, and explicit overwrite policy.
- Per-run manifests with record counts, warnings, errors, and request metadata.
- Isolated playlist access failures so one unavailable playlist cannot stop a run.
- Structured progress events and cooperative cancellation shared by GUI and TUI.
- Single-pass playlist track streaming into atomic CSV and JSON writers.
- Optional `tui`, `gui`, and `web` dependency sets with friendly missing-extra errors.
- A production-style local Web entry point without an always-on source reloader.
- Structured authentication failures and interface-appropriate error handling.
- Reproducible runtime and development dependencies in `pyproject.toml` and `uv.lock`.
- Automated tests for authentication, core orchestration, pagination, exporters, and all
  interfaces.
- Ruff, Mypy, strict Pyright, pre-commit, and a 650-line module limit.
- GitHub Actions CI for locked installs, tests, static analysis, and package builds.

## Architecture

```text
CLI / TUI / GUI / Web
          |
          v
 ExportRequest + SpotifyExporterCore
          |
          +-- auth.py       Spotify OAuth client
          +-- fetcher.py    API access, pagination, normalization
          +-- exporter.py   CSV and JSON persistence
```

`cli.py`, `tui.py`, `gui.py`, and `web.py` remain presentation layers. The compatibility
module `main.py` delegates directly to `cli.py` and contains no separate export logic.

## Quality gate

Every release should pass:

```bash
uv sync --locked
uv run pytest -q
uv run mypy src/
uv run pyright
uv run pre-commit run --all-files
```

## Possible future work

These are enhancements rather than current correctness gaps:

1. Extend streaming to other datasets if their Spotify API result sizes grow materially.
2. Add opt-in audio-feature exports if Spotify API availability and policy allow it.
3. Package signed desktop installers for macOS, Windows, and Linux.
