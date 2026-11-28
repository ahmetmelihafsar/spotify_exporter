# Spotify Data Exporter

A multi-interface Python application for exporting Spotify library and listening data to
CSV and JSON. Its CLI, terminal UI, native GUI, and local Web API all use the same core
engine.

## Desktop preview

![Spotify Exporter Insights Overview with synthetic listening metrics and charts](docs/screenshots/05-insights-overview.png)

The desktop app keeps setup, export choices, privacy controls, live progress, and
read-only local analysis in one keyboard-accessible window. Follow the
[illustrated desktop tutorial](docs/GUI_TUTORIAL.md) for installation, Spotify setup,
the first export, output management, Overview, Browse, and Changes.

## Features

- Export liked songs.
- Export playlist metadata and every accessible track in those playlists.
- Export top tracks and artists for the last 4 weeks, 6 months, or long term.
- Export available recent plays, saved albums, and followed artists.
- Export saved podcast shows, episodes, and audiobooks.
- Write CSV, JSON, or both formats.
- Use the same behavior through:
  - `spotify-cli`: scriptable command-line interface.
  - `spotify-tui`: interactive Textual terminal interface.
  - `spotify-gui`: cross-platform PySide6 desktop interface.
  - `spotify-web`: local FastAPI service.
- Follow all paginated Spotify responses instead of returning only the first page.
- Preserve already completed datasets if a later dataset fails during an `all` export.
- Preserve previous runs in timestamped directories and write files atomically.
- Record timestamps, request options, record counts, warnings, and failures in a manifest.
- Stream playlist tracks through the writers instead of retaining the full dataset.
- Report structured progress and support cooperative cancellation in GUI and TUI.
- Build an opt-in private SQLite history and explore listening metrics, records, export
  runs, and snapshot changes without uploading the archive.

## Requirements

- Python 3.12 or newer.
- [uv](https://docs.astral.sh/uv/).
- A Spotify Premium account. Spotify currently requires Premium for Web API
  applications in Development Mode.
- A Spotify Developer application created with the same Spotify account.

## Setup

1. Install the project, every interface, and its locked development tools:

   ```bash
   uv sync --locked --all-extras
   ```

   For a smaller runtime installation, select only what will be used:

   | Interface | Installation |
   | --- | --- |
   | Core and CLI | `uv sync --locked --no-dev` |
   | Terminal UI | `uv sync --locked --no-dev --extra tui` |
   | Native GUI | `uv sync --locked --no-dev --extra gui` |
   | Web API | `uv sync --locked --no-dev --extra web` |

2. Sign in to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard/)
   with your normal Spotify account. There is no separate “Spotify API account.” Accept
   the Developer Terms if prompted.

3. Create an app, select **Web API**, and give it a name and description.

4. Open the app's settings. Under **Redirect URIs**, enter this exact value, click
   **Add**, confirm that it appears in the list, and then click **Save**:

   ```text
   http://127.0.0.1:8080/callback
   ```

   Spotify permits HTTP for explicit loopback IP addresses, but no longer accepts
   `localhost`. See Spotify's
   [redirect URI requirements](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri).

5. Copy the app's **Client ID**. This application uses Authorization Code with PKCE, so
   its Client Secret is not needed and should not be copied into the project.

6. In the native desktop app, paste the Client ID into **Spotify connection** and click
   **Save & Check**. The app stores it in your operating system's per-user configuration
   directory, so a packaged application does not depend on the repository's `.env`.

   For CLI, TUI, Web, or source-based use, create the local environment file instead:

   ```bash
   cp .env.example .env
   ```

   ```dotenv
   SPOTIPY_CLIENT_ID=your_client_id
   SPOTIPY_REDIRECT_URI=http://127.0.0.1:8080/callback
   ```

7. Validate the local configuration before the first export:

   ```bash
   uv run spotify-cli --check-setup
   ```

This check validates the local settings and callback port. Spotify verifies the
Client ID and account access when you authorize the first export in your browser.

Every interface also exposes the same guidance where it is needed:

- `spotify-cli --setup-guide` prints the complete setup steps.
- GUI can persist the Client ID locally and provides **Open Spotify Dashboard**,
  **Save & Check**, and **Check Setup** actions.
- TUI provides the same actions inside its **Spotify Setup** section.
- Web API exposes non-secret setup status and instructions at `GET /api/setup`.
- Invalid configuration errors repeat the relevant steps instead of only pointing back
  to this README.

For exact Dashboard steps, Development Mode limits, callback behavior, and fixes for
Spotify's “HTTPS required”, “insecure redirect”, and “invalid redirect URI” messages,
read [Spotify setup and authentication](docs/SPOTIFY_SETUP.md).

Published data contracts and synthetic examples are documented in
[Export schema contracts](docs/SCHEMA.md).

`.env` is ignored by Git. The GUI's non-secret Client ID setting and OAuth tokens are
stored with restricted permissions in the operating system's per-user configuration and
cache directories rather than in the repository.

## Usage

### CLI

```bash
uv run spotify-cli \
  --data all \
  --format both \
  --time-range medium_term \
  --out-dir exports \
  --output-mode timestamped \
  --archive
```

Arguments:

- `--data`: `liked_songs`, `playlists`, `top_tracks`, `top_artists`,
  `recently_played`, `saved_albums`, `followed_artists`, `saved_shows`,
  `saved_episodes`, `saved_audiobooks`, or `all`.
- `--format`: `csv`, `json`, or `both`; defaults to `csv`.
- `--time-range`: `short_term`, `medium_term`, or `long_term`; defaults to
  `medium_term`.
- `--out-dir`: destination directory; defaults to `exports`.
- `--output-mode`: `timestamped` (default), `fail`, `overwrite`, or `resume`.
  Timestamped mode creates a new run directory; overwrite mode replaces files atomically.
  Resume mode continues a compatible interrupted run in the exact `--out-dir`.
- `--archive [PATH]`: additionally keep a deduplicated SQLite history. Omitting `PATH`
  uses the operating system's private application-data directory. Omitting the option
  disables persistent history.
- `--logout`: remove only Spotify Exporter's cached OAuth token and exit. The next
  export opens Spotify consent again.

### Terminal UI

```bash
uv run --extra tui spotify-tui
```

The TUI supports the same data, format, time-range, output-directory, and output-safety
selections as the CLI. Long exports report playlist-level progress and can be cancelled
without publishing a half-written data file.

### Native GUI

```bash
uv run --extra gui spotify-gui
```

Exports run on a background Qt thread so the window remains responsive. The progress log
updates while playlist data is fetched, and **Cancel** stops at the next safe checkpoint.
**Local Insights** is off by default; choose **Private on-device history** to build a
private archive in the operating system's application-data directory, or select the
advanced custom-location mode. The window separates **Export** from an accessible
**Insights** workspace with Overview, Browse, and Changes destinations; analysis remains
on the device and the empty state links directly back to Export. Overview loads in the
background and shows per-collection counts, the exact observed recent-play window,
estimated listening time, top tracks and artists in that window, and local hour/weekday
charts with visible text equivalents. It distinguishes Spotify's bounded Recently
Played feed from the separate Top Items periods. Browse provides Unicode-aware search,
labeled collection/item/link filters, 25-item pages, readable details, and a validated
**Open in Spotify** action. Changes lists completed and partial export runs, compares
each collection with its preceding snapshot, and explains rank semantics and append-only
recent plays. Insight readers open SQLite in read-only mode;
large overview metrics are aggregated in SQLite, searches stay paginated, and change
details are capped while their complete counts remain visible.

### Web API

```bash
uv run --extra web spotify-web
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
    "out_dir": "exports",
    "output_mode": "timestamped"
  }'
```

`GET /api/health` checks service availability. Spotify authentication is performed by a
request-scoped exporter when `POST /api/export` is called.

For long-running exports, prefer the background job API:

```bash
# Returns HTTP 202 and a job_id immediately.
curl -X POST "http://127.0.0.1:8000/api/jobs" \
  -H "Content-Type: application/json" \
  -d '{"data_type":"all","format":"both","archive_path":"spotify-archive.sqlite3"}'

curl "http://127.0.0.1:8000/api/jobs/<job_id>"
curl -N "http://127.0.0.1:8000/api/jobs/<job_id>/events?after=0"
curl -X DELETE "http://127.0.0.1:8000/api/jobs/<job_id>"
```

The events endpoint uses replayable server-sent events (SSE). Each progress event has a
monotonic sequence number; reconnect with `after=<last sequence>`. Job deletion requests
cooperative cancellation rather than deleting its history.

Local archive endpoints require no Spotify request:

- `GET /api/archive/summary`
- `GET /api/archive/search?query=...&dataset=...&limit=100`
- `GET /api/archive/dashboard`
- `DELETE /api/archive?confirm=true`
- `DELETE /api/token-cache?confirm=true`

Pass `archive_path` to select a non-default archive. Destructive endpoints require
`confirm=true` and return HTTP 409 while a matching export is active. The original
synchronous `POST /api/export` remains available for compatible scripts.

## Output files

By default, each request creates a directory such as
`exports/spotify-export-20260725T021057.123456Z/`. Depending on the request and selected
format, the run directory can contain:

| File stem | Contents |
| --- | --- |
| `liked_songs` | Saved track metadata and saved date |
| `playlists` | Playlist-level metadata |
| `playlist_tracks` | Flattened playlist membership and track metadata |
| `top_tracks_<time_range>` | Ranked top tracks |
| `top_artists_<time_range>` | Ranked top artists |
| `recently_played` | Recent play events currently available from Spotify |
| `saved_albums` | Albums saved to the user's library |
| `followed_artists` | Artists followed by the user |
| `saved_shows` | Saved podcast shows |
| `saved_episodes` | Saved podcast episodes |
| `saved_audiobooks` | Saved audiobooks |
| `manifest.json` | Run status, options, timestamps, record counts, files, and warnings |
| `changes.json` | Added, removed, updated, and rank-movement details for an archived run |
| `insights.json` | Local library counts and accumulated listening statistics |
| `insights.html` | Standalone local analytics dashboard |

Unavailable playlist items and non-track items are skipped. Under Spotify's current
Development Mode policy, playlist contents are available only for playlists owned by the
current user or playlists where the user is a collaborator. A playlist that Spotify
reports as inaccessible does not prevent other playlists or datasets from exporting.
Empty datasets are recorded in the manifest without creating empty data files. During an
`all` export, an isolated dataset failure is recorded and the remaining datasets continue.

Every Spotify API request uses the same bounded reliability policy. Short-lived `429`
responses honor `Retry-After` for delays of up to 60 seconds, and transient `5xx`
responses use limited exponential backoff. Retry waits remain cancellable. Spotify's
account-level `QUOTA_EXCEEDED` response is reported separately instead of keeping the
process asleep indefinitely; retry the export after the quota window resets. See
[Spotify's current quota-mode documentation](https://developer.spotify.com/documentation/web-api/concepts/quota-modes).

### Resume an interrupted run

The manifest is also a dataset-level checkpoint. If a run is cancelled, crashes, ends
partially, or fails after some datasets completed, resume it with the same data type,
format, time range, and exact run directory:

```bash
uv run spotify-cli \
  --data all \
  --format both \
  --time-range medium_term \
  --out-dir exports/interrupted-run-directory \
  --output-mode resume
```

The exporter verifies every checkpoint file before trusting it. Completed datasets are
loaded from their existing JSON or CSV output, included in the new manifest and optional
archive snapshot, and not requested from Spotify again. A dataset interrupted during
streaming has no published half-file because writes are atomic, so only that dataset is
retried. Completed runs and incompatible requests are intentionally rejected.

## First-run authentication

The first export starts a temporary listener on `127.0.0.1:8080`, opens Spotify in the
default browser, and asks for access to the required read-only scopes. After approval,
Spotify redirects the browser to the local listener. Spotipy captures the authorization
code automatically, verifies the PKCE exchange, stores a refreshable token in the user
cache, and closes the listener. No callback URL needs to be copied or pasted.

The redirect URI in `.env`, the authorization request, and the Spotify Dashboard must
match exactly. If an older local setup uses `http://localhost:8080/callback`, update both
the Dashboard and `.env` to `http://127.0.0.1:8080/callback`. Placeholder redirects such
as Google are intentionally rejected because GUI, TUI, and Web users cannot reliably
complete Spotipy's manual terminal fallback.

Adding a new data type can require Spotify to ask for additional read-only permissions.
If an older cached authorization does not contain them, the next export opens the browser
once so the user can approve `user-read-recently-played` and `user-follow-read`.

Spotify returns only the recent-play window currently available through its API. Repeated
exports can preserve that data over time, but the exporter cannot reconstruct listening
events that Spotify no longer returns. Fields Spotify omits under current Development
Mode, such as some popularity and follower metrics, are exported as `null` instead of the
misleading value `0`.

## Persistent SQLite archive

CSV and JSON remain the portable export formats. Enabling `--archive` also stores every
normalized record plus an immutable snapshot for each run in SQLite. Repeated records are
updated in place in the current archive while their per-run snapshots remain available
for comparisons.

For `recently_played`, the archive remembers the newest successfully committed
`played_at` timestamp. The next archived export asks Spotify only for later events. A
dataset is added in one transaction while its CSV/JSON file is being written; if either
source reading or file writing fails, that dataset's database changes are rolled back.

The default archive is:

```text
<operating-system application data>/spotify-exporter/spotify-archive.sqlite3
```

Use an explicit location with `--archive /absolute/path/archive.sqlite3`. SQLite archive
files and their sidecars are ignored by this repository. They contain personal listening
metadata and should not be committed or shared unintentionally.

Every archived export automatically writes `changes.json`, `insights.json`, and
`insights.html` into that run's output directory. The comparison chooses the preceding
successful snapshot independently for each dataset, so exporting one data type does not
distort another. Recent plays are treated as an append-only event stream; library and
playlist datasets are treated as snapshots. Top-item comparisons also record rank
movements.

Open `insights.html` directly in a browser. It has no external scripts, fonts, analytics,
or network requests. Listening hours are estimates based on track durations because
Spotify's recent-play response does not expose the exact amount of each track heard.

### Inspect and manage the local archive

The dedicated local command never contacts Spotify:

```bash
# Print summary JSON.
uv run spotify-archive summary

# Search all archived metadata, or restrict it with --dataset.
uv run spotify-archive search "Büyük Ev Ablukada" --limit 25
uv run spotify-archive search "Road Trip" --dataset playlists

# Open an export run in the system file browser.
uv run spotify-archive open exports/spotify-export-20260725T021057.123456Z
```

Each command accepts `--archive /absolute/path/archive.sqlite3`; otherwise it uses the
private operating-system application-data path. Permanent deletion requires both the
explicit `delete` command and `--yes`:

```bash
uv run spotify-archive delete --archive /absolute/path/archive.sqlite3 --yes
```

Deletion first opens the target read-only and verifies Spotify Exporter's schema marker.
It refuses arbitrary files and removes only the exact database plus its `-wal` and `-shm`
sidecars. GUI uses a confirmation dialog; TUI requires pressing its delete action twice.
Token or archive deletion is blocked while an export is active.

## Development and quality checks

Development tools live in the `dev` dependency group. Use `uv sync --locked --all-extras`
for the complete test environment; optional runtime dependencies remain separated for
lean CLI installations.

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

## Desktop bundles and releases

Build the native GUI locally with:

```bash
./scripts/build_desktop.sh
```

On macOS this creates `dist/Spotify Exporter.app`; Linux and Windows produce onedir
bundles. The build uses the locked PyInstaller and PySide6 versions. A launch smoke test
should be run on the target platform before distribution.

Pushing a `v*` tag runs the Release workflow on macOS, Linux, and Windows, repeats the
test suite, packages the native applications, builds wheel/sdist artifacts, and creates a
GitHub Release. macOS artifacts remain unsigned unless all documented Apple secrets are
configured; when present, the workflow signs with hardened runtime, notarizes, and
staples before packaging. See [Releasing Spotify Exporter](docs/RELEASING.md).
