import os
import re
import tomllib
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent


def test_release_versions_stay_in_sync() -> None:
    project = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = project["project"]["version"]
    spec = (PROJECT_ROOT / "packaging" / "spotify_exporter.spec").read_text(encoding="utf-8")
    match = re.search(r'"CFBundleShortVersionString": "([^"]+)"', spec)

    assert match is not None
    assert match.group(1) == version


def test_desktop_build_script_is_executable_and_release_workflow_is_tag_only() -> None:
    build_script = PROJECT_ROOT / "scripts" / "build_desktop.sh"
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    assert os.access(build_script, os.X_OK)
    assert 'tags: ["v*"]' in workflow
    assert "branches:" not in workflow
    assert "${{ runner.temp }}/release-assets" in workflow
    assert 'uv build --out-dir "$RUNNER_TEMP/release-assets"' in workflow
