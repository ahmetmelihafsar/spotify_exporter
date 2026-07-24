# Spotify Data Exporter

A multi-interface Python application for exporting Spotify library and listening data to
CSV and JSON. Its CLI, terminal UI, native GUI, and local Web API all use the same core
engine.

## Features

- Export liked songs.
- Export playlist metadata and every accessible track in those playlists.
- Export top tracks and artists for the last 4 weeks, 6 months, or long term.
- Write CSV, JSON, or both formats.
- Use the same behavior through:
  - `spotify-cli`: scriptable command-line interface.
  - `spotify-tui`: interactive Textual terminal interface.
  - `spotify-gui`: cross-platform PySide6 desktop interface.
  - `spotify-web`: local FastAPI service.
- Follow all paginated Spotify responses instead of returning only the first page.
- Preserve already completed datasets if a later dataset fails during an `all` export.

## Requirements

- Python 3.12 or newer.
- [uv](https://docs.astral.sh/uv/).
- A Spotify Developer account and application.

## Setup

1. Install the project and its locked development tools:

   ```bash
   uv sync --locked
   ```

2. Create an application in the
   [Spotify Developer Dashboard](https://developer.spotify.com/dashboard/).

3. Add this exact redirect URI to the application's allowlist:

   ```text
   http://127.0.0.1:8080/callback
   ```

   Spotify permits HTTP for explicit loopback IP addresses, but no longer accepts
   `localhost`. See Spotify's
   [redirect URI requirements](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri).

4. Create the local environment file and fill in your credentials:

   ```bash
   cp .env.example .env
   ```

   ```dotenv
   SPOTIPY_CLIENT_ID=your_client_id
   SPOTIPY_CLIENT_SECRET=your_client_secret
   SPOTIPY_REDIRECT_URI=http://127.0.0.1:8080/callback
   ```

   `.env` and Spotipy's `.cache*` token files are ignored by Git.

## Usage

### CLI

```bash
uv run spotify-cli \
  --data all \
  --format both \
  --time-range medium_term \
  --out-dir exports
```

Arguments:

- `--data`: `liked_songs`, `playlists`, `top_tracks`, `top_artists`, or `all`.
- `--format`: `csv`, `json`, or `both`; defaults to `csv`.
- `--time-range`: `short_term`, `medium_term`, or `long_term`; defaults to
  `medium_term`.
- `--out-dir`: destination directory; defaults to `exports`.

### Terminal UI

```bash
uv run spotify-tui
```

The TUI supports the same data, format, time-range, and output-directory selections as
the CLI.

### Native GUI

```bash
uv run spotify-gui
```

Exports run on a background Qt thread so the window remains responsive.

### Web API

```bash
uv run spotify-web
```

The server listens only on `127.0.0.1:8000`. Interactive API documentation is available
at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

```bash
curl -X POST "http://127.0.0.1:8000/api/export" \
  -H "Content-Type: application/json" \
  -d '{
    "data_type": "playlists",
    "format": "json",
    "time_range": "medium_term",
    "out_dir": "exports"
  }'
```

`GET /api/health` checks service availability. Spotify authentication is performed by a
request-scoped exporter when `POST /api/export` is called.

## Output files

Depending on the request and selected format, the output directory can contain:

| File stem | Contents |
| --- | --- |
| `liked_songs` | Saved track metadata and saved date |
| `playlists` | Playlist-level metadata |
| `playlist_tracks` | Flattened playlist membership and track metadata |
| `top_tracks_<time_range>` | Ranked top tracks |
| `top_artists_<time_range>` | Ranked top artists |

Unavailable playlist items and non-track items are skipped. Empty datasets are reported
without creating empty files.

## First-run authentication

The first export opens Spotify in the default browser. After approval, Spotipy receives
the loopback callback and stores a refreshable token in a local `.cache` file. Later
exports reuse that cache until Spotify requires authorization again.

The redirect URI in `.env`, the authorization request, and the Spotify Dashboard must
match exactly. If an older local setup uses `http://localhost:8080/callback`, update both
the Dashboard and `.env` to `http://127.0.0.1:8080/callback`.

## Development and quality checks

Development dependencies live in the `dev` dependency group and are installed by the
normal `uv sync` command.

```bash
uv run pytest -q
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src/
uv run pyright
uv run pre-commit run --all-files
```

All business logic belongs in `SpotifyExporterCore` and its helper modules. Interface
modules only translate user input into `ExportRequest` instances and present results.
Python modules are limited to 650 lines by a pre-commit architecture check.
