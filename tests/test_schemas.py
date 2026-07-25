import json
from pathlib import Path

from jsonschema import Draft202012Validator

from spotify_exporter.manifest import ExportManifest

PROJECT_ROOT = Path(__file__).parent.parent
SCHEMA_DIRECTORY = PROJECT_ROOT / "schemas"
FIXTURE_DIRECTORY = PROJECT_ROOT / "tests" / "fixtures" / "anonymized_export"


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_published_schemas_are_valid_and_accept_anonymized_fixtures() -> None:
    pairs = [
        ("manifest.schema.json", "manifest.json"),
        ("liked_songs.schema.json", "liked_songs.json"),
        ("recently_played.schema.json", "recently_played.json"),
    ]

    for schema_name, fixture_name in pairs:
        schema = _load_json(SCHEMA_DIRECTORY / schema_name)
        instance = _load_json(FIXTURE_DIRECTORY / fixture_name)
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(instance)


def test_anonymized_fixtures_contain_no_credential_fields() -> None:
    forbidden_fields = {
        "access_token",
        "refresh_token",
        "client_secret",
        "spotiPy_client_id".casefold(),
    }

    for fixture_path in FIXTURE_DIRECTORY.glob("*.json"):
        fixture_text = fixture_path.read_text(encoding="utf-8").casefold()
        assert all(field not in fixture_text for field in forbidden_fields)


def test_runtime_manifest_matches_the_published_contract() -> None:
    schema = _load_json(SCHEMA_DIRECTORY / "manifest.schema.json")
    manifest = ExportManifest(
        request={
            "data_type": "liked_songs",
            "format": "json",
            "time_range": "medium_term",
            "out_dir": "exports",
            "output_mode": "timestamped",
            "archive_path": None,
        },
        output_directory="exports/synthetic-run",
    )

    Draft202012Validator(schema).validate(manifest.as_dict())
