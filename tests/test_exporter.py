import csv
import json

import pytest

from spotify_exporter.exporter import (
    export_records,
    export_text,
    export_to_csv,
    export_to_json,
    load_export_records,
)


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


def test_empty_overwrite_removes_stale_dataset_files(tmp_path) -> None:
    csv_path = tmp_path / "records.csv"
    json_path = tmp_path / "records.json"
    csv_path.write_text("id\nold\n", encoding="utf-8")
    json_path.write_text('[{"id":"old"}]\n', encoding="utf-8")

    result = export_records(
        [],
        tmp_path / "records",
        include_csv=True,
        include_json=True,
        overwrite=True,
    )

    assert result.records == 0
    assert result.files == []
    assert not csv_path.exists()
    assert not json_path.exists()


def test_export_refuses_implicit_overwrite_and_leaves_no_temporary_file(tmp_path) -> None:
    json_path = tmp_path / "tracks.json"
    json_path.write_text('[{"name": "old"}]\n', encoding="utf-8")

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        export_to_json([{"name": "new"}], str(json_path))

    assert json.loads(json_path.read_text(encoding="utf-8")) == [{"name": "old"}]
    assert not list(tmp_path.glob(".*.tmp"))


def test_export_can_atomically_replace_an_existing_file(tmp_path) -> None:
    json_path = tmp_path / "tracks.json"
    json_path.write_text('[{"name": "old"}]\n', encoding="utf-8")

    export_to_json([{"name": "new"}], str(json_path), overwrite=True)

    assert json.loads(json_path.read_text(encoding="utf-8")) == [{"name": "new"}]


def test_iterable_is_consumed_once_for_both_formats(tmp_path) -> None:
    consumed: list[int] = []

    def records():
        for value in range(3):
            consumed.append(value)
            yield {"value": value}

    result = export_records(
        records(),
        tmp_path / "records",
        include_csv=True,
        include_json=True,
        overwrite=False,
    )

    assert result.records == 3
    assert consumed == [0, 1, 2]
    assert json.loads((tmp_path / "records.json").read_text()) == [
        {"value": 0},
        {"value": 1},
        {"value": 2},
    ]
    with (tmp_path / "records.csv").open(newline="", encoding="utf-8") as csv_file:
        assert list(csv.DictReader(csv_file)) == [
            {"value": "0"},
            {"value": "1"},
            {"value": "2"},
        ]


def test_text_export_is_atomic_and_respects_overwrite_policy(tmp_path) -> None:
    path = tmp_path / "report.html"

    export_text("<p>first</p>", path)
    with pytest.raises(FileExistsError):
        export_text("<p>second</p>", path)
    export_text("<p>second</p>", path, overwrite=True)

    assert path.read_text() == "<p>second</p>"


def test_resume_loader_supports_json_and_csv_exports(tmp_path) -> None:
    json_path = tmp_path / "records.json"
    csv_path = tmp_path / "records.csv"
    records = [{"id": "one", "name": "Track"}]
    export_to_json(records, str(json_path))
    export_to_csv(records, str(csv_path))

    assert load_export_records([str(json_path), str(csv_path)]) == records
    assert load_export_records([str(csv_path)]) == records
