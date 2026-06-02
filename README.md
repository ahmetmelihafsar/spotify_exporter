# Spotify Data Exporter

A unified tool to export your Spotify data (playlists, liked songs, top artists/tracks) into easily readable CSV and JSON formats.

It features three different interfaces powered by a single core engine:
1. **CLI**: Fast, scriptable command-line interface.
2. **TUI**: Interactive text-based UI in your terminal.
3. **Web API**: FastAPI-powered REST API.

## Prerequisites

- [uv](https://github.com/astral-sh/uv) (for package management)
- Python 3.12+
- A Spotify Developer account

## Setup

1. **Clone the repository** (or navigate to the folder).
2. **Install the package and dependencies**:
   ```bash
   uv sync
   ```
   Or install it as an editable package:
   ```bash
   uv pip install -e .
   ```
3. **Get Spotify API Credentials**:
   - Go to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard/).
   - Create a new App.
   - Set the Redirect URI in the app settings to: `http://localhost:8080/callback`
   - Note down the **Client ID** and **Client Secret**.

4. **Configure Environment variables**:
   - Copy `.env.example` to a new file named `.env`.
   - Fill in your `SPOTIPY_CLIENT_ID` and `SPOTIPY_CLIENT_SECRET`.

## Usage

### 1. CLI (Command Line Interface)
Great for quick runs or automation scripts.
```bash
uv run spotify-cli --data all --format both
```
**Options:**
- `--data`: `liked_songs`, `playlists`, `top_tracks`, `top_artists`, `all` (Required)
- `--time-range`: `short_term`, `medium_term`, `long_term` (Default: `medium_term`)
- `--format`: `csv`, `json`, `both` (Default: `csv`)

### 2. TUI (Terminal User Interface)
An interactive interface built with Textual. Navigate with your keyboard or mouse.
```bash
uv run spotify-tui
```

### 3. Web API (FastAPI)
A local web server exposing the exporter as a REST API.
```bash
uv run spotify-web
```
Once running, you can visit the auto-generated docs at: http://127.0.0.1:8000/docs

Example API Request:
```bash
curl -X POST "http://127.0.0.1:8000/api/export" \
     -H "Content-Type: application/json" \
     -d '{"data_type": "liked_songs", "format": "json"}'
```

## First Run Authentication
On your first run of *any* of the interfaces, a browser window will open asking you to authorize the app to access your Spotify account. After authorization, it will redirect you to a `localhost` URL. The system captures this automatically.

### 4. GUI (Native Graphical User Interface)
A cross-platform native-looking window built with PySide6 (Qt).
```bash
uv run spotify-gui
```
