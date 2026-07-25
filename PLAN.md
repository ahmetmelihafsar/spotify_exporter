# Spotify Data Exporter Status and Roadmap

## Product goal

Provide a reliable, local-first Spotify data archive and analysis engine through
command-line, terminal, desktop, and HTTP interfaces. Portable exports, persistent
history, and reports must share one implementation without duplicating business logic
between interfaces.

## Delivered

- Authorization Code with PKCE through Spotipy; no Client Secret is stored.
- Spotify-supported `127.0.0.1` loopback redirect.
- Automatic callback capture, setup diagnostics, and per-user token caching.
- Paginated exports for:
  - liked songs;
  - playlist metadata;
  - tracks within every accessible playlist;
  - top tracks;
  - top artists;
  - recent plays;
  - saved albums, shows, episodes, and audiobooks;
  - followed artists.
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
- Transactional SQLite history with stable record identities and incremental recent-play
  cursors.
- Per-run snapshots, change reports, rank movements, local search, JSON insights, and a
  standalone HTML dashboard.
- Bounded cancellable Spotify retries, explicit shared-quota handling, and manifest-backed
  resume checkpoints.
- Token-cache cleanup, validated archive deletion, and output-folder actions.
- Background Web API jobs with replayable SSE progress and cooperative cancellation.
- Published Draft 2020-12 schemas and entirely synthetic fixtures.
- PyInstaller desktop bundles plus tag-driven cross-platform GitHub Releases with
  optional macOS signing and notarization.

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
          +-- archive.py    SQLite history and schema versioning
          +-- insights.py   typed comparisons, search, and local reports
          +-- insight_queries.py
                            bounded local SQL aggregations
          +-- jobs.py       background Web export orchestration
          +-- resume.py     manifest-backed checkpoints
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

## Active insights roadmap

Each package is independently testable and should land in its own commit. Native
interfaces remain presentation layers; archive reading and analysis stay in the shared
core.

- [x] Simplify local insights setup:
  - replace the technical empty archive-path requirement with an explicit opt-in;
  - use the private per-user archive path by default;
  - keep custom archive paths available as an advanced choice;
  - explain that analysis remains local and that archives contain personal data.
- [x] Add typed archive insight queries:
  - publish typed overview, run-history, change, and record-page results;
  - support stable dataset filters and bounded pagination;
  - keep every read operation offline and read-only.
- [x] Add an accessible Insights workspace:
  - separate Export and Insights without extending the window vertically;
  - provide Overview, Browse, and Changes destinations;
  - include keyboard navigation and semantic accessibility metadata.
- [x] Add listening overview and charts:
  - show archive counts, plays, unique tracks, estimated hours, and repeat ratio;
  - visualize top tracks/artists plus plays by local hour and ordered weekday;
  - provide accessible textual or tabular equivalents for every chart.
- [x] Add a searchable archive data explorer:
  - offer dataset filtering, bounded search, pagination, and sorting;
  - show a readable record detail view without logging personal data;
  - handle empty and unknown fields without breaking the table.
- [x] Add export history and change inspection:
  - show completed and partial runs in chronological order;
  - expose per-dataset added, removed, updated, and rank-movement details;
  - make Spotify's recent-play append-only behavior explicit.
- [x] Harden insights for production:
  - avoid unbounded archive scans and keep large archives responsive;
  - cover loading, empty, stale, missing, and invalid-archive states;
  - verify privacy, keyboard access, minimum-size layout, and screen-reader context;
  - use synthetic fixtures for tests and documentation screenshots.

## Possible future work

These are intentionally deferred rather than current correctness gaps:

1. Add schemas for every remaining normalized dataset as consumers request strict
   contracts.
2. Add platform-native installers and store distribution on top of the existing bundles.
3. Enable signed/notarized public macOS artifacts after Apple credentials are configured.
4. Add audio-derived features only if Spotify officially restores an API that permits
   them for this application mode.
