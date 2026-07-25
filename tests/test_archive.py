import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from spotify_exporter.archive import (
    ArchiveSchemaError,
    ArchiveStore,
    delete_archive,
    record_key,
    resolve_archive_path,
)


def test_archive_deduplicates_records_and_preserves_run_snapshots(tmp_path) -> None:
    archive_path = tmp_path / "private" / "archive.sqlite3"
    archive = ArchiveStore(archive_path)
    first_run = archive.begin_run({"data_type": "liked_songs"}, "exports/one")
    first_records = list(
        archive.capture_dataset(
            first_run,
            "liked_songs",
            [{"id": "track-1", "name": "Original"}],
        )
    )
    archive.finish_run(first_run, "completed")

    second_run = archive.begin_run({"data_type": "liked_songs"}, "exports/two")
    list(
        archive.capture_dataset(
            second_run,
            "liked_songs",
            [
                {"id": "track-1", "name": "Updated"},
                {"id": "track-2", "name": "New"},
            ],
        )
    )
    archive.finish_run(second_run, "completed")
    archive.close()

    assert first_records == [{"id": "track-1", "name": "Original"}]
    with closing(sqlite3.connect(archive_path)) as connection:
        archived = connection.execute(
            "SELECT record_json FROM archive_records ORDER BY record_key"
        ).fetchall()
        snapshots = connection.execute(
            """
            SELECT run_id, change_kind
            FROM run_records
            ORDER BY run_id, record_key
            """
        ).fetchall()

    assert len(archived) == 2
    assert {json.loads(row[0])["name"] for row in archived} == {"Updated", "New"}
    assert len(snapshots) == 3
    assert {row[1] for row in snapshots} == {"new", "updated"}
    if os.name != "nt":
        assert archive_path.stat().st_mode & 0o777 == 0o600


def test_archive_updates_recent_play_cursor_only_after_success(tmp_path) -> None:
    archive = ArchiveStore(tmp_path / "archive.sqlite3")
    run_id = archive.begin_run({}, "exports")

    list(
        archive.capture_dataset(
            run_id,
            "recently_played",
            [
                {
                    "played_at": "2026-07-25T10:00:00.123Z",
                    "track_id": "track-1",
                    "context_uri": "",
                }
            ],
        )
    )

    assert archive.recent_played_after_ms() == 1784973600123
    archive.close()


def test_archive_rolls_back_a_dataset_when_source_fails(tmp_path) -> None:
    archive = ArchiveStore(tmp_path / "archive.sqlite3")
    run_id = archive.begin_run({}, "exports")

    def failing_records():
        yield {"id": "track-1"}
        raise RuntimeError("source failed")

    with pytest.raises(RuntimeError, match="source failed"):
        list(archive.capture_dataset(run_id, "liked_songs", failing_records()))

    count = archive.connection.execute("SELECT COUNT(*) FROM archive_records").fetchone()
    assert count == (0,)
    archive.close()


def test_record_keys_distinguish_playlist_positions_and_recent_plays() -> None:
    first_membership = {
        "playlist_id": "playlist-1",
        "track_id": "track-1",
        "added_at": "2026-01-01",
        "position": 1,
    }
    moved_membership = {**first_membership, "position": 2}
    first_play = {
        "played_at": "2026-01-01T10:00:00Z",
        "track_id": "track-1",
        "context_uri": "",
    }
    later_play = {**first_play, "played_at": "2026-01-01T11:00:00Z"}

    assert record_key("playlist_tracks", first_membership) != record_key(
        "playlist_tracks", moved_membership
    )
    assert record_key("recently_played", first_play) != record_key("recently_played", later_play)


def test_delete_archive_validates_schema_and_removes_exact_sidecars(tmp_path) -> None:
    archive_path = tmp_path / "archive.sqlite3"
    archive = ArchiveStore(archive_path)
    archive.close()
    wal_path = tmp_path / "archive.sqlite3-wal"
    shm_path = tmp_path / "archive.sqlite3-shm"
    wal_path.write_text("sidecar", encoding="utf-8")
    shm_path.write_text("sidecar", encoding="utf-8")
    unrelated_path = tmp_path / "keep.sqlite3"
    unrelated_path.write_text("keep", encoding="utf-8")

    removed = delete_archive(archive_path)

    assert set(removed) == {archive_path, wal_path, shm_path}
    assert unrelated_path.read_text() == "keep"


def test_delete_archive_refuses_unrecognized_database(tmp_path) -> None:
    foreign_path = tmp_path / "foreign.sqlite3"
    with closing(sqlite3.connect(foreign_path)) as connection:
        connection.execute("CREATE TABLE unrelated (value TEXT)")

    with pytest.raises(ValueError, match="unrecognized SQLite file"):
        delete_archive(foreign_path)

    assert foreign_path.exists()


def test_archive_refuses_a_future_schema_version(tmp_path) -> None:
    archive_path = tmp_path / "future.sqlite3"
    archive = ArchiveStore(archive_path)
    archive.connection.execute(
        "UPDATE archive_metadata SET value = '999' WHERE key = 'schema_version'"
    )
    archive.connection.commit()
    archive.close()

    with pytest.raises(ArchiveSchemaError, match="version 999 is unsupported"):
        ArchiveStore(archive_path)


def test_archive_preference_resolves_disabled_private_and_custom_paths(
    monkeypatch,
    tmp_path,
) -> None:
    private_path = tmp_path / "private" / "spotify-archive.sqlite3"
    monkeypatch.setattr("spotify_exporter.archive.default_archive_path", lambda: private_path)

    assert resolve_archive_path("disabled") is None
    assert resolve_archive_path("private") == private_path
    assert resolve_archive_path("custom", " custom/archive.sqlite3 ") == Path(
        "custom/archive.sqlite3"
    )

    with pytest.raises(ValueError, match="Choose a custom archive location"):
        resolve_archive_path("custom")
