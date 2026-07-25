#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"

uv sync --locked --extra gui
uv run pyinstaller --noconfirm --clean packaging/spotify_exporter.spec

if [[ "$(uname -s)" == "Darwin" ]]; then
  test -d "dist/Spotify Exporter.app"
  test -x "dist/Spotify Exporter.app/Contents/MacOS/SpotifyExporter"
else
  test -d "dist/SpotifyExporter"
fi

echo "Desktop bundle created under $project_root/dist"
