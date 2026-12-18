
import json
from datetime import timedelta

import pytest

from engine.storage.session_manager import DatasetSessionManager


@pytest.mark.parametrize("filename", ["sales.csv", "sales.xlsx", "sales.xlsm"])
def test_create_and_retrieve_session(tmp_path, filename):
    manager = DatasetSessionManager(tmp_path)
    content = b"Date,Product,Revenue\n2026-12-01,Laptop,250000\n"

    session = manager.create_session(filename, content)
    dataset_id = session["dataset_id"]

    retrieved = manager.get_session(dataset_id)

    assert retrieved["dataset_id"] == dataset_id
    assert retrieved["original_filename"] == filename
    assert retrieved["original_path"].read_bytes() == content


def test_invalid_dataset_id(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    with pytest.raises(ValueError, match="Invalid dataset ID"):
        manager.get_session("not-a-valid-uuid")


def test_unknown_dataset_id(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    session = manager.create_session("sales.csv", b"a,b\n1,2\n")
    manager.close_session(session["dataset_id"])

    with pytest.raises(FileNotFoundError, match="Dataset session not found"):
        manager.get_session(session["dataset_id"])


def test_close_session(tmp_path):
    manager = DatasetSessionManager(tmp_path)
    session = manager.create_session("sales.csv", b"a,b\n1,2\n")

    assert manager.close_session(session["dataset_id"]) is True
    assert manager.close_session(session["dataset_id"]) is False


def test_expired_session_is_removed(tmp_path):
    manager = DatasetSessionManager(tmp_path)
    session = manager.create_session("sales.csv", b"a,b\n1,2\n")

    session_dir = tmp_path / session["dataset_id"]
    metadata_path = session_dir / "metadata.json"

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    old_time = (
        manager._now() - timedelta(hours=25)
    ).isoformat()

    metadata["last_accessed_at"] = old_time
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(FileNotFoundError, match="expired"):
        manager.get_session(session["dataset_id"])

    assert not session_dir.exists()


def test_cleanup_expired_sessions(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    expired = manager.create_session("old.csv", b"a,b\n1,2\n")
    active = manager.create_session("new.csv", b"a,b\n1,2\n")

    expired_dir = tmp_path / expired["dataset_id"]
    metadata_path = expired_dir / "metadata.json"

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["last_accessed_at"] = (
        manager._now() - timedelta(hours=25)
    ).isoformat()

    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    removed_count = manager.cleanup_expired_sessions()

    assert removed_count == 1
    assert not expired_dir.exists()
    assert (tmp_path / active["dataset_id"]).exists()


def test_access_refreshes_session_timeout(tmp_path):
    manager = DatasetSessionManager(tmp_path)
    session = manager.create_session("sales.csv", b"a,b\n1,2\n")

    session_dir = tmp_path / session["dataset_id"]
    metadata_path = session_dir / "metadata.json"

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["last_accessed_at"] = (
        manager._now() - timedelta(hours=23)
    ).isoformat()

    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    manager.get_session(session["dataset_id"])

    refreshed = json.loads(metadata_path.read_text(encoding="utf-8"))
    refreshed_time = __import__("datetime").datetime.fromisoformat(
        refreshed["last_accessed_at"]
    )

    assert manager._now() - refreshed_time < timedelta(minutes=1)


def test_save_and_retrieve_profile_metadata(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    session = manager.create_session(
        "sales.csv",
        b"Date,Product\n2026-12-01,Laptop\n",
    )

    profiles = [
        {
            "sheet_name": "sales",
            "table_regions": [
                {
                    "header_row": 1,
                    "column_indexes": [0, 1],
                    "column_names": ["Date", "Product"],
                }
            ],
        }
    ]

    manager.save_profile_metadata(
        session["dataset_id"],
        profiles,
    )

    saved_session = manager.get_session(session["dataset_id"])

    assert saved_session["profiles"] == profiles


def test_save_profile_metadata_rejects_unknown_session(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    try:
        manager.save_profile_metadata(
            "00000000-0000-0000-0000-000000000000",
            [],
        )
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("Expected FileNotFoundError")
