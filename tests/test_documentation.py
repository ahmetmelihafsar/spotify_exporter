import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCREENSHOT_DIR = ROOT / "docs" / "screenshots"
EXPECTED_SCREENSHOTS = (
    "01-spotify-connection.png",
    "02-choose-data.png",
    "03-configure-export.png",
    "04-export-complete.png",
    "05-insights-overview.png",
    "06-insights-browse.png",
    "07-insights-changes.png",
)


def test_desktop_tutorial_screenshot_set_is_complete() -> None:
    actual = tuple(sorted(path.name for path in SCREENSHOT_DIR.glob("*.png")))

    assert actual == EXPECTED_SCREENSHOTS


def test_desktop_tutorial_screenshots_are_release_ready() -> None:
    for name in EXPECTED_SCREENSHOTS:
        path = SCREENSHOT_DIR / name
        data = path.read_bytes()

        assert data.startswith(b"\x89PNG\r\n\x1a\n"), f"{name} is not a true PNG"
        width, height = struct.unpack(">II", data[16:24])
        assert (width, height) == (800, 768)
        assert len(data) < 1_000_000, f"{name} is unexpectedly large"


def test_desktop_tutorial_references_every_screenshot() -> None:
    tutorial = (ROOT / "docs" / "GUI_TUTORIAL.md").read_text(encoding="utf-8")

    for name in EXPECTED_SCREENSHOTS:
        assert f"](screenshots/{name})" in tutorial


def test_readme_exposes_desktop_preview_and_tutorial() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "](docs/screenshots/05-insights-overview.png)" in readme
    assert "](docs/GUI_TUTORIAL.md)" in readme
