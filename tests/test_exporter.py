import csv
import json

from spotify_exporter.exporter import export_to_csv, export_to_json


def test_exporters_create_parent_directories_and_unicode_files(tmp_path) -> None:
    data = [{"name": "İstanbul", "artists": "Büyük Ev Ablukada"}]
    csv_path = tmp_path / "nested" / "tracks.csv"
    json_path = tmp_path / "nested" / "tracks.json"

    export_to_csv(data, str(csv_path))
    export_to_json(data, str(json_path))

    with csv_path.open(newline="", encoding="utf-8") as csv_file:
        assert list(csv.DictReader(csv_file)) == data
    assert json.loads(json_path.read_text(encoding="utf-8")) == data


def test_empty_data_does_not_create_files(tmp_path) -> None:
    csv_path = tmp_path / "empty.csv"
    json_path = tmp_path / "empty.json"

    export_to_csv([], str(csv_path))
    export_to_json([], str(json_path))

    assert not csv_path.exists()
    assert not json_path.exists()
