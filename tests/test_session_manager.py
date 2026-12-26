
import json
from datetime import timedelta, datetime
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

def test_save_and_retrieve_working_state(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    session = manager.create_session(
        "sales.csv",
        b"Product,Revenue\nLaptop,1000\n",
    )

    selection = {
        "sheet_name": "sales",
        "header_row": 1,
        "column_indexes": [0, 1],
    }

    state = {
        "version": 0,
        "rows": [
            {"Product": "Laptop", "Revenue": 1000}
        ],
        "source_row_numbers": [2],
    }

    manager.save_working_state(
        session["dataset_id"],
        selection,
        state,
    )

    retrieved = manager.get_working_state(
        session["dataset_id"],
        selection,
    )

    assert retrieved == state


def test_working_state_is_isolated_by_selection(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    session = manager.create_session(
        "sales.csv",
        b"Product,Revenue\nLaptop,1000\n",
    )

    first_selection = {
        "sheet_name": "sales",
        "header_row": 1,
        "column_indexes": [0, 1],
    }

    second_selection = {
        "sheet_name": "sales",
        "header_row": 1,
        "column_indexes": [0],
    }

    state = {
        "version": 0,
        "rows": [{"Product": "Laptop"}],
        "source_row_numbers": [2],
    }

    manager.save_working_state(
        session["dataset_id"],
        first_selection,
        state,
    )

    assert manager.get_working_state(
        session["dataset_id"],
        second_selection,
    ) is None


def test_working_state_preserves_excel_date_values(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    session = manager.create_session(
        "sales.xlsx",
        b"fake workbook bytes",
    )

    selection = {
        "sheet_name": "Sales",
        "header_row": 1,
        "column_indexes": [0, 1],
    }

    state = {
        "version": 0,
        "rows": [
            {
                "Date": datetime(2026, 12, 22, 10, 30),
                "Product": "Laptop",
            }
        ],
        "source_row_numbers": [2],
    }

    manager.save_working_state(
        session["dataset_id"],
        selection,
        state,
    )

    retrieved = manager.get_working_state(
        session["dataset_id"],
        selection,
    )

    assert retrieved == state


@pytest.mark.parametrize(
    "selection",
    [
        {
            "sheet_name": "Sales",
            "header_row": 0,
            "column_indexes": [0, 1],
        },
        {
            "sheet_name": "Sales",
            "header_row": 1,
            "column_indexes": [],
        },
        {
            "sheet_name": "Sales",
            "header_row": 1,
            "column_indexes": [0, 0],
        },
        {
            "sheet_name": "",
            "header_row": 1,
            "column_indexes": [0, 1],
        },
    ],
)
def test_working_state_rejects_invalid_selection(tmp_path, selection):
    manager = DatasetSessionManager(tmp_path)

    session = manager.create_session(
        "sales.csv",
        b"Product,Revenue\nLaptop,1000\n",
    )

    state = {
        "version": 0,
        "rows": [{"Product": "Laptop", "Revenue": 1000}],
        "source_row_numbers": [2],
    }

    with pytest.raises(ValueError):
        manager.save_working_state(
            session["dataset_id"],
            selection,
            state,
        )


def test_working_state_rejects_mismatched_source_rows(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    session = manager.create_session(
        "sales.csv",
        b"Product,Revenue\nLaptop,1000\n",
    )

    selection = {
        "sheet_name": "Sales",
        "header_row": 1,
        "column_indexes": [0, 1],
    }

    state = {
        "version": 0,
        "rows": [
            {"Product": "Laptop", "Revenue": 1000},
            {"Product": "Mouse", "Revenue": 500},
        ],
        "source_row_numbers": [2],
    }

    with pytest.raises(
        ValueError,
        match="Rows and source row numbers must have equal lengths",
    ):
        manager.save_working_state(
            session["dataset_id"],
            selection,
            state,
        )
def test_get_or_create_working_state_initializes_state(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    session = manager.create_session(
        "sales.csv",
        b"Product,Revenue\nLaptop,1000\n",
    )

    selection = {
        "sheet_name": "Sales",
        "header_row": 1,
        "column_indexes": [0, 1],
    }

    rows = [
        {"Product": "Laptop", "Revenue": 1000}
    ]
    source_rows = [2]

    state = manager.get_or_create_working_state(
        session["dataset_id"],
        selection,
        rows,
        source_rows,
    )

    assert state["version"] == 0
    assert state["rows"] == rows
    assert state["source_row_numbers"] == source_rows
    assert state["dataset_id"] == session["dataset_id"]


def test_get_or_create_working_state_does_not_overwrite_existing(
    tmp_path,
):
    manager = DatasetSessionManager(tmp_path)

    session = manager.create_session(
        "sales.csv",
        b"Product,Revenue\nLaptop,1000\n",
    )

    selection = {
        "sheet_name": "Sales",
        "header_row": 1,
        "column_indexes": [0, 1],
    }

    original_rows = [
        {"Product": "Laptop", "Revenue": 1000}
    ]

    state = manager.get_or_create_working_state(
        session["dataset_id"],
        selection,
        original_rows,
        [2],
    )

    state["rows"][0]["Revenue"] = 750
    state["version"] = 1

    manager.save_working_state(
        session["dataset_id"],
        selection,
        state,
    )

    retrieved = manager.get_or_create_working_state(
        session["dataset_id"],
        selection,
        original_rows,
        [2],
    )

    assert retrieved["version"] == 1
    assert retrieved["rows"][0]["Revenue"] == 750


def test_get_or_create_working_state_copies_initial_data(tmp_path):
    manager = DatasetSessionManager(tmp_path)

    session = manager.create_session(
        "sales.csv",
        b"Product,Revenue\nLaptop,1000\n",
    )

    selection = {
        "sheet_name": "Sales",
        "header_row": 1,
        "column_indexes": [0, 1],
    }

    rows = [
        {"Product": "Laptop", "Revenue": 1000}
    ]
    source_rows = [2]

    manager.get_or_create_working_state(
        session["dataset_id"],
        selection,
        rows,
        source_rows,
    )

    rows[0]["Revenue"] = 500
    source_rows[0] = 99

    retrieved = manager.get_working_state(
        session["dataset_id"],
        selection,
    )

    assert retrieved["rows"][0]["Revenue"] == 1000
    assert retrieved["source_row_numbers"] == [2]