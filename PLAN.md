# Spotify Data Exporter Plan

## 1. Goal
A command-line tool to export a user's Spotify data (playlists, liked songs, top artists/tracks) into easily readable formats like CSV and JSON.

## 2. Tech Stack
- **Language**: Python 3.x
- **Package Manager**: `uv` (for fast virtual environment creation and dependency management)
- **Libraries**:
  - `spotipy` (for Spotify Web API interactions)
  - `python-dotenv` (for managing Spotify API credentials securely)
  - `loguru` (for rich, structured logging instead of standard print/logging)
  - Built-in `csv` and `json` modules (for data export)
  - `argparse` (for the CLI interface)

## 3. Core Features
- **Authentication**: OAuth 2.0 flow using `spotipy.SpotifyOAuth`.
- **Data Fetching**:
  - Saved Tracks (Liked Songs)
  - User's Playlists and the tracks within them
  - Top Artists and Top Tracks (short, medium, long term)
- **Data Exporting**:
  - Export to `.csv` format for spreadsheet tools.
  - Export to `.json` format for programmatic use.
- **Logging**: Detailed operational logs using `loguru` for better debugging and UX.

## 4. Project Structure
```text
spotify_exporter/
├── main.py              # CLI entry point
├── auth.py              # Handles Spotify OAuth
├── fetcher.py           # Functions to fetch data from Spotify API
├── exporter.py          # Functions to save data to CSV/JSON
├── pyproject.toml       # uv / project configuration
├── .env.example         # Template for API keys
└── README.md            # Usage instructions
```

## 5. Implementation Steps
1. **Setup**: Initialize project with `uv init`, add dependencies (`spotipy`, `python-dotenv`, `loguru`).
2. **Authentication Module (`auth.py`)**: Implement SpotifyOAuth to handle login and token management.
3. **Data Fetching Module (`fetcher.py`)**: Implement pagination-aware functions to fetch liked songs, playlists, and top items. Use `loguru` to log progress (e.g., "Fetched 50/500 songs").
4. **Export Module (`exporter.py`)**: Create flexible functions to write dictionaries/lists to CSV and JSON files.
5. **CLI Integration (`main.py`)**: Use `argparse` to let the user select what data to export and in what format.
6. **Documentation**: Write a `README.md` explaining how to get a Spotify Client ID/Secret and run the tool.
