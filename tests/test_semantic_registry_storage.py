import pytest

from engine.storage.duckdb_manager import DuckDBManager
from concurrent.futures import ThreadPoolExecutor

@pytest.fixture
def manager(tmp_path):
    database_path = tmp_path / "test_semantic_registry.duckdb"
    return DuckDBManager(database_path)


def make_registry(manager, status="auto"):
    table_info = manager.load_dataset(
        table_name="sales_data",
        columns=["Revenue", "Product"],
        rows=[
            {"Revenue": 1000.0, "Product": "Laptop"},
            {"Revenue": 2000.0, "Product": "Mouse"},
        ],
        dataset_id="dataset_001",
        working_version=1,
    )

    from engine.semantic.schema_extractor import extract_schema
    from engine.semantic.schema_mapper import calculate_schema_fingerprint

    schema = extract_schema(table_info)

    fingerprint = calculate_schema_fingerprint(schema)

    return {
        "version": 1,
        "identity": {
            "dataset_id": "dataset_001",
            "table_name": "sales_data",
            "working_version": 1,
            "schema_fingerprint": fingerprint,
        },
        "settings": {},
        "columns": [
            {
                "name": "Revenue",
                "business_name": "Revenue",
                "data_type": "DOUBLE",
                "role": "measure",
                "status": status,
                "values": [1000, 2000],
            },
            {
                "name": "Product",
                "business_name": "Product",
                "data_type": "VARCHAR",
                "role": "dimension",
                "status": "confirmed",
                "values": ["Laptop", "Mouse"],
            },
        ],
        "metrics": [],
    }

def test_save_approved_registry_creates_version_one(manager):
    result = manager.save_approved_semantic_registry(
        make_registry(manager)
    )

    assert result["registry_version"] == 1
    assert result["dataset_id"] == "dataset_001"
    assert result["table_name"] == "sales_data"
    assert result["working_version"] == 1


def test_second_approval_creates_new_version(manager):
    first = manager.save_approved_semantic_registry(
        make_registry(manager)
    )

    second = manager.save_approved_semantic_registry(
        make_registry(manager)
    )

    assert first["registry_version"] == 1
    assert second["registry_version"] == 2

    versions = manager.get_semantic_registry_versions(
        "dataset_001",
        "sales_data",
    )

    assert [item["registry_version"] for item in versions] == [2, 1]


@pytest.mark.parametrize(
    "status",
    ["needs_confirm", "flagged"],
)
def test_unapproved_column_status_blocks_saving(manager, status):
    with pytest.raises(ValueError, match="Registry approval blocked"):
        manager.save_approved_semantic_registry(
            make_registry(manager, status=status)
        )

    assert manager.get_semantic_registry_versions(
        "dataset_001",
        "sales_data",
    ) == []


@pytest.mark.parametrize(
    "status",
    ["auto", "confirmed", "locked"],
)
def test_approved_column_statuses_are_accepted(manager, status):
    result = manager.save_approved_semantic_registry(
        make_registry(manager, status=status)
    )

    assert result["registry_version"] == 1


def test_raw_column_values_are_not_persisted(manager):
    registry = make_registry(manager)

    manager.save_approved_semantic_registry(registry)

    # Original input should remain unchanged.
    assert registry["columns"][0]["values"] == [1000, 2000]

    saved = manager.get_semantic_registry_version(
        "dataset_001",
        "sales_data",
        1,
    )

    assert saved is not None

    for column in saved["registry"]["columns"]:
        assert "values" not in column


def test_retrieve_specific_registry_version(manager):
    first_registry = make_registry(manager)

    manager.save_approved_semantic_registry(first_registry)

    second_registry = make_registry(manager)
    second_registry["columns"][0]["business_name"] = "Total Revenue"

    manager.save_approved_semantic_registry(second_registry)

    first = manager.get_semantic_registry_version(
        "dataset_001",
        "sales_data",
        1,
    )

    second = manager.get_semantic_registry_version(
        "dataset_001",
        "sales_data",
        2,
    )

    assert first["registry"]["columns"][0]["business_name"] == "Revenue"
    assert second["registry"]["columns"][0]["business_name"] == "Total Revenue"


def test_registry_persists_across_manager_instances(tmp_path):
    database_path = tmp_path / "persistent_semantic_registry.duckdb"

    first_manager = DuckDBManager(database_path)
    registry = make_registry(first_manager)

    first_manager.save_approved_semantic_registry(registry)

    second_manager = DuckDBManager(database_path)

    saved = second_manager.get_semantic_registry_version(
        "dataset_001",
        "sales_data",
        1,
    )

    assert saved is not None

def test_history_returns_empty_when_no_registry_exists(manager):
    result = manager.get_semantic_registry_versions(
        "dataset_001",
        "sales_data",
    )

    assert result == []


def test_retrieving_nonexistent_version_returns_none(manager):
    result = manager.get_semantic_registry_version(
        "dataset_001",
        "sales_data",
        1,
    )

    assert result is None

def test_stale_working_version_blocks_approval(manager):
    registry = make_registry(manager)
    registry["identity"]["working_version"] = 2

    with pytest.raises(ValueError, match="working version"):
        manager.save_approved_semantic_registry(registry)

    assert manager.get_semantic_registry_versions(
        "dataset_001", "sales_data"
    ) == []


def test_mismatched_dataset_blocks_approval(manager):
    registry = make_registry(manager)
    registry["identity"]["dataset_id"] = "different_dataset"

    with pytest.raises(ValueError, match="dataset ID"):
        manager.save_approved_semantic_registry(registry)

    assert manager.get_semantic_registry_versions(
        "dataset_001", "sales_data"
    ) == []


def test_changed_schema_blocks_approval(manager):
    registry = make_registry(manager)

    manager.load_dataset(
        table_name="sales_data",
        columns=["Revenue", "Product", "Region"],
        rows=[
            {"Revenue": 1000.0, "Product": "Laptop", "Region": "Pune"},
        ],
        dataset_id="dataset_001",
        working_version=1,
    )

    with pytest.raises(ValueError, match="schema fingerprint"):
        manager.save_approved_semantic_registry(registry)

    assert manager.get_semantic_registry_versions(
        "dataset_001", "sales_data"
    ) == []

def test_boolean_working_version_blocks_approval(manager):
    registry = make_registry(manager)
    registry["identity"]["working_version"] = True

    with pytest.raises(
        ValueError,
        match="Registry working_version is invalid."
    ):
        manager.save_approved_semantic_registry(registry)

def test_failed_approval_does_not_leave_partial_record(manager):
    registry = make_registry(manager)

    # Force an insertion failure by creating a duplicate version
    # constraint violation inside the transaction.
    manager.save_approved_semantic_registry(registry)

    versions_before = manager.get_semantic_registry_versions(
        "dataset_001",
        "sales_data"
    )

    # Re-approval normally creates version 2, so we'll test rollback
    # separately by making the registry insert fail.
    invalid_registry = make_registry(manager)
    invalid_registry["identity"]["schema_fingerprint"] = "invalid-fingerprint"

    with pytest.raises(ValueError, match="schema fingerprint"):
        manager.save_approved_semantic_registry(invalid_registry)

    versions_after = manager.get_semantic_registry_versions(
        "dataset_001",
        "sales_data"
    )

    assert len(versions_after) == len(versions_before)

def test_concurrent_approvals_create_unique_versions(manager):
    registry_one = make_registry(manager)
    registry_two = make_registry(manager)

    def approve(registry):
        return manager.save_approved_semantic_registry(registry)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(approve, registry_one),
            executor.submit(approve, registry_two),
        ]

        results = [future.result() for future in futures]

    versions = sorted(
        result["registry_version"] for result in results
    )

    assert versions == [1, 2]

    history = manager.get_semantic_registry_versions(
        "dataset_001",
        "sales_data"
    )

    assert len(history) == 2


def test_database_failure_rolls_back_registry_insert(
    manager,
    monkeypatch,
):
    registry = make_registry(manager)

    original_connect = manager._connect

    class FailingCommitConnection:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, query, parameters=None):
            if query.strip().upper() == "COMMIT":
                raise RuntimeError("Simulated commit failure.")

            if parameters is None:
                return self.connection.execute(query)

            return self.connection.execute(query, parameters)

        def close(self):
            self.connection.close()

    def failing_connect():
        return FailingCommitConnection(original_connect())

    monkeypatch.setattr(manager, "_connect", failing_connect)

    with pytest.raises(RuntimeError, match="Simulated commit failure"):
        manager.save_approved_semantic_registry(registry)

    # The failed transaction must not leave an approved version.
    history = manager.get_semantic_registry_versions(
        "dataset_001",
        "sales_data",
    )

    assert history == []
