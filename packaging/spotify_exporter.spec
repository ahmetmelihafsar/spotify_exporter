"""PyInstaller definition for the native Spotify Exporter GUI."""

import sys
from pathlib import Path

project_root = Path.cwd()
source_root = project_root / "src"

analysis = Analysis(
    [str(source_root / "spotify_exporter" / "gui.py")],
    pathex=[str(source_root)],
    binaries=[],
    datas=[],
    hiddenimports=[
        "dotenv",
        "platformdirs",
        "spotipy",
        "spotify_exporter.archive",
        "spotify_exporter.auth",
        "spotify_exporter.core",
        "spotify_exporter.exporter",
        "spotify_exporter.fetcher",
        "spotify_exporter.insights",
        "spotify_exporter.manifest",
        "spotify_exporter.progress",
        "spotify_exporter.resume",
        "spotify_exporter.spotify_api",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["fastapi", "textual", "uvicorn"],
    noarchive=False,
)
pyz = PYZ(analysis.pure)
executable = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="SpotifyExporter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
collection = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="SpotifyExporter",
)

if sys.platform == "darwin":
    application = BUNDLE(
        collection,
        name="Spotify Exporter.app",
        icon=None,
        bundle_identifier="com.ahmetmelihafsar.spotify-exporter",
        info_plist={
            "CFBundleDisplayName": "Spotify Exporter",
            "CFBundleShortVersionString": "0.4.0",
            "NSHighResolutionCapable": True,
        },
    )
