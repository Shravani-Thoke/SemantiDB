
import duckdb
import pytest

from fastapi.testclient import TestClient

from api.main import app
from api.routes import storage
from engine.storage.duckdb_manager import DuckDBManager
from engine.semantic.ollama_interpreter import OllamaInterpreterError


client = TestClient(app)

SELECTION = {
    "sheet_name": "Sheet1",
    "header_row": 1,
    "column_indexes": [0, 1],
}

DATASET_ID = "test-storage-dataset"


@pytest.fixture
def storage_manager(tmp_path, monkeypatch):
    """Use an isolated temporary DuckDB database for each test."""

    manager = DuckDBManager(
        database_path=tmp_path / "test_semantidb.duckdb"
    )

    monkeypatch.setattr(
        storage,
        "duckdb_manager",
        manager,
    )

    return manager


def mock_working_data(
    monkeypatch,
    rows,
    version=0,
    filename="sample.csv",
):
    """Provide controlled working-copy data to the storage route."""

    table_data = {
        "column_names": ["Product", "Revenue"],
        "rows": rows,
        "row_count": len(rows),
        "source_row_numbers": list(
            range(2, len(rows) + 2)
        ),
        "warnings": [],
    }

    session = {
        "original_filename": filename,
    }

    working_state = {
        "version": version,
    }

    monkeypatch.setattr(
        storage,
        "_get_working_table_data",
        lambda dataset_id, selection: (
            session,
            table_data,
            working_state,
        ),
    )


def read_table(database_path, table_name):
    """Read actual stored records from the temporary database."""

    connection = duckdb.connect(
        str(database_path),
        read_only=True,
    )

    try:
        return connection.execute(
            f'SELECT * FROM "{table_name}" ORDER BY "Product"'
        ).fetchall()
    finally:
        connection.close()


def test_storage_load_success(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
        {"Product": "Keyboard", "Revenue": 750},
    ]

    mock_working_data(
        monkeypatch,
        rows,
        version=1,
    )

    response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["message"] == (
        "Dataset loaded into DuckDB successfully."
    )
    assert data["dataset_id"] == DATASET_ID
    assert data["filename"] == "sample.csv"
    assert data["sheet_name"] == "Sheet1"

    storage_info = data["storage"]

    assert storage_info["dataset_id"] == DATASET_ID
    assert storage_info["working_version"] == 1
    assert storage_info["row_count"] == 3

    table_name = storage_info["table_name"]

    assert table_name.startswith("dataset_")

    stored_rows = read_table(
        storage_manager.database_path,
        table_name,
    )

    assert stored_rows == [
        ("Keyboard", 750),
        ("Laptop", 1000),
        ("Mouse", 500),
    ]


def test_storage_load_uses_latest_cleaned_working_copy(
    monkeypatch,
    storage_manager,
):
    cleaned_rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 750},
    ]

    mock_working_data(
        monkeypatch,
        cleaned_rows,
        version=3,
    )

    response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert response.status_code == 200

    storage_info = response.json()["storage"]

    assert storage_info["working_version"] == 3
    assert storage_info["row_count"] == 2

    stored_rows = read_table(
        storage_manager.database_path,
        storage_info["table_name"],
    )

    assert stored_rows == [
        ("Laptop", 1000),
        ("Mouse", 750),
    ]


def test_storage_load_missing_session_returns_404(
    monkeypatch,
    storage_manager,
):
    def raise_missing_session(dataset_id, selection):
        raise FileNotFoundError(
            "Dataset session not found."
        )

    monkeypatch.setattr(
        storage,
        "_get_working_table_data",
        raise_missing_session,
    )

    response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "Dataset session not found or expired."
    )


def test_storage_load_invalid_data_returns_400(
    monkeypatch,
    storage_manager,
):
    def raise_invalid_data(dataset_id, selection):
        raise ValueError("Invalid dataset data.")

    monkeypatch.setattr(
        storage,
        "_get_working_table_data",
        raise_invalid_data,
    )

    response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Invalid dataset data."
    )


def test_storage_load_rejects_invalid_selection():
    response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json={
            "sheet_name": "Sheet1",
            "header_row": "invalid",
            "column_indexes": [0, 1],
        },
    )

    assert response.status_code == 422


def test_storage_reload_replaces_existing_table(
    monkeypatch,
    storage_manager,
):
    initial_rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    mock_working_data(
        monkeypatch,
        initial_rows,
        version=1,
    )

    first_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert first_response.status_code == 200

    first_info = first_response.json()["storage"]
    table_name = first_info["table_name"]

    first_rows = read_table(
        storage_manager.database_path,
        table_name,
    )

    assert len(first_rows) == 2

    updated_rows = [
        {"Product": "Laptop", "Revenue": 1200},
        {"Product": "Keyboard", "Revenue": 750},
        {"Product": "Mouse", "Revenue": 600},
    ]

    mock_working_data(
        monkeypatch,
        updated_rows,
        version=2,
    )

    second_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert second_response.status_code == 200

    second_info = second_response.json()["storage"]

    # Same dataset and selection must reuse the same table.
    assert second_info["table_name"] == table_name

    assert second_info["working_version"] == 2
    assert second_info["row_count"] == 3

    updated_stored_rows = read_table(
        storage_manager.database_path,
        table_name,
    )

    assert updated_stored_rows == [
        ("Keyboard", 750),
        ("Laptop", 1200),
        ("Mouse", 600),
    ]

    assert updated_stored_rows != first_rows


def test_storage_schema_retrieval_success(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
        {"Product": "Keyboard", "Revenue": 750},
    ]

    mock_working_data(
        monkeypatch,
        rows,
        version=2,
    )

    # First load the dataset into DuckDB.
    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert load_response.status_code == 200

    # Then retrieve its schema.
    response = client.get(
        f"/api/storage/{DATASET_ID}/schema",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
    )

    assert response.status_code == 200

    data = response.json()

    assert data["message"] == (
        "Dataset schema retrieved successfully."
    )

    schema = data["schema"]

    assert schema["table_name"] == (
        load_response.json()["storage"]["table_name"]
    )
    assert schema["dataset_id"] == DATASET_ID
    assert schema["working_version"] == 2
    assert schema["row_count"] == 3

    assert schema["columns"] == [
        {"name": "Product", "data_type": "VARCHAR"},
        {"name": "Revenue", "data_type": "BIGINT"},
    ]

    # Schema response must not expose raw records.
    assert "rows" not in schema
    assert "data" not in schema


def test_storage_schema_missing_table_returns_404(
    storage_manager,
):
    response = client.get(
        f"/api/storage/{DATASET_ID}/schema",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
    )

    assert response.status_code == 404

    assert response.json()["detail"] == (
        "Dataset has not been loaded into analytical storage."
    )


def test_storage_schema_uses_latest_loaded_version(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1200},
        {"Product": "Mouse", "Revenue": 600},
    ]

    mock_working_data(
        monkeypatch,
        rows,
        version=4,
    )

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert load_response.status_code == 200

    response = client.get(
        f"/api/storage/{DATASET_ID}/schema",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
    )

    assert response.status_code == 200

    schema = response.json()["schema"]

    assert schema["working_version"] == 4
    assert schema["row_count"] == 2


def test_storage_schema_rejects_invalid_selection(
    storage_manager,
):
    response = client.get(
        f"/api/storage/{DATASET_ID}/schema",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 0),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
    )

    assert response.status_code == 422


def test_semantic_build_success(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
        {"Product": "Keyboard", "Revenue": 750},
    ]

    mock_working_data(
        monkeypatch,
        rows,
        version=1,
    )

    # Load the dataset into DuckDB first.
    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert load_response.status_code == 200

    # Build semantic registry.
    response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
        json={
            "sample_size": 5,
            "excluded_columns": [],
            "timeout": 120,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["message"] == "Semantic analysis completed."
    assert data["dataset_id"] == DATASET_ID

    registry = data["registry"]

    assert registry is not None
    assert registry["identity"]["dataset_id"] == DATASET_ID
    assert registry["identity"]["working_version"] == 1

    mapped_names = {
        column["name"]
        for column in registry["columns"]
    }

    assert mapped_names == {"Product", "Revenue"}

    assert data["unresolved_columns"] == []
    assert data["validation"]["is_valid"] is True
    assert data["validation"]["errors"] == []

    summary = data["summary"]

    assert summary["total_columns"] == 2
    assert summary["mapped_columns"] == 2
    assert summary["deterministic_mappings"] == 2
    assert summary["model_assisted_mappings"] == 0
    assert summary["unresolved_columns"] == 0

def test_semantic_build_missing_table_returns_404(
    storage_manager,
):
    response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
        json={},
    )

    assert response.status_code == 404

    assert response.json()["detail"] == (
        "Dataset has not been loaded into analytical storage."
    )

def test_semantic_build_rejects_invalid_selection(
    storage_manager,
):
    response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 0),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
        json={},
    )

    assert response.status_code == 422

def test_semantic_build_rejects_invalid_sample_size(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
    ]

    mock_working_data(monkeypatch, rows)

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert load_response.status_code == 200

    response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
        json={
            "sample_size": 0,
        },
    )

    assert response.status_code == 422

def test_semantic_build_does_not_expose_representative_samples(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
        {"Product": "Keyboard", "Revenue": 750},
    ]

    mock_working_data(monkeypatch, rows, version=1)

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )
    assert load_response.status_code == 200

    response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
        json={"sample_size": 5},
    )

    assert response.status_code == 200

    # Representative sample values must not appear in the API response.
    assert "Laptop" not in response.text
    assert "Mouse" not in response.text
    assert "Keyboard" not in response.text

    # Semantic analysis must not change the dataset.
    table_name = response.json()["table_name"]
    stored_rows = read_table(storage_manager.database_path, table_name)

    assert stored_rows == [
        ("Keyboard", 750),
        ("Laptop", 1000),
        ("Mouse", 500),
    ]

def test_semantic_build_rejects_dataset_identity_mismatch(
    monkeypatch,
    storage_manager,
):
    monkeypatch.setattr(
        storage.duckdb_manager,
        "get_table_info",
        lambda table_name: {
            "table_name": table_name,
            "dataset_id": "another-dataset",
            "working_version": 1,
            "row_count": 1,
            "columns": ["Product", "Revenue"],
            "column_types": ["VARCHAR", "BIGINT"],
        },
    )

    response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
        json={},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Dataset identity does not match the selected table."
    )

def test_semantic_build_returns_503_when_ollama_fails(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    mock_working_data(monkeypatch, rows, version=1)

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )
    assert load_response.status_code == 200

    def raise_ollama_error(**kwargs):
        raise OllamaInterpreterError("Simulated Ollama failure.")

    monkeypatch.setattr(
        storage,
        "build_semantic_registry",
        raise_ollama_error,
    )

    response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
        json={},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Local Ollama interpretation failed."
    )


def test_semantic_approval_success(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
        {"Product": "Keyboard", "Revenue": 750},
    ]

    mock_working_data(
        monkeypatch,
        rows,
        version=1,
    )

    # Load dataset into DuckDB.
    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )

    assert load_response.status_code == 200

    selection_params = [
        ("sheet_name", "Sheet1"),
        ("header_row", 1),
        ("column_indexes", 0),
        ("column_indexes", 1),
    ]

    # Step 1: Build proposed semantic registry.
    build_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=selection_params,
        json={
            "sample_size": 5,
            "excluded_columns": [],
            "timeout": 120,
        },
    )

    assert build_response.status_code == 200

    registry = build_response.json()["registry"]

    assert registry is not None

    # Step 2: Explicitly approve the proposed registry.
    approval_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/approve",
        params=selection_params,
        json={
            "registry": registry,
        },
    )

    assert approval_response.status_code == 200

    approval_data = approval_response.json()

    assert approval_data["message"] == (
        "Semantic registry approved and saved successfully."
    )

    assert approval_data["dataset_id"] == DATASET_ID
    assert approval_data["registry_version"] == 1
    assert approval_data["working_version"] == 1

    assert approval_data["table_name"] == registry["identity"]["table_name"]


@pytest.mark.parametrize(
    "blocked_status",
    ["needs_confirm", "flagged"],
)
def test_semantic_approval_rejects_unapproved_columns(
    monkeypatch,
    storage_manager,
    blocked_status,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    mock_working_data(monkeypatch, rows, version=1)

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )
    assert load_response.status_code == 200

    selection_params = [
        ("sheet_name", "Sheet1"),
        ("header_row", 1),
        ("column_indexes", 0),
        ("column_indexes", 1),
    ]

    build_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=selection_params,
        json={},
    )
    assert build_response.status_code == 200

    registry = build_response.json()["registry"]
    assert registry is not None

    registry["columns"][0]["status"] = blocked_status

    approval_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/approve",
        params=selection_params,
        json={"registry": registry},
    )

    assert approval_response.status_code == 400
    assert "approval blocked" in (
        approval_response.json()["detail"].lower()
    )


def test_semantic_approval_rejects_stale_registry(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    mock_working_data(monkeypatch, rows, version=1)

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )
    assert load_response.status_code == 200

    selection_params = [
        ("sheet_name", "Sheet1"),
        ("header_row", 1),
        ("column_indexes", 0),
        ("column_indexes", 1),
    ]

    build_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=selection_params,
        json={},
    )
    assert build_response.status_code == 200

    registry = build_response.json()["registry"]
    assert registry is not None

    # Simulate a stale proposal.
    registry["identity"]["working_version"] = 0

    approval_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/approve",
        params=selection_params,
        json={"registry": registry},
    )

    assert approval_response.status_code == 400
    assert "stale" in approval_response.json()["detail"].lower()


def test_semantic_approval_rejects_dataset_identity_mismatch(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    mock_working_data(monkeypatch, rows, version=1)

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )
    assert load_response.status_code == 200

    selection_params = [
        ("sheet_name", "Sheet1"),
        ("header_row", 1),
        ("column_indexes", 0),
        ("column_indexes", 1),
    ]

    build_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=selection_params,
        json={},
    )
    assert build_response.status_code == 200

    registry = build_response.json()["registry"]
    assert registry is not None

    registry["identity"]["dataset_id"] = "another-dataset"

    approval_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/approve",
        params=selection_params,
        json={"registry": registry},
    )

    assert approval_response.status_code == 400
    assert "identity" in approval_response.json()["detail"].lower()


def test_semantic_build_does_not_persist_registry(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    mock_working_data(monkeypatch, rows, version=1)

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )
    assert load_response.status_code == 200

    selection_params = [
        ("sheet_name", "Sheet1"),
        ("header_row", 1),
        ("column_indexes", 0),
        ("column_indexes", 1),
    ]

    response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=selection_params,
        json={},
    )

    assert response.status_code == 200

    table_name = response.json()["table_name"]

    history = storage_manager.get_semantic_registry_versions(
        DATASET_ID,
        table_name,
    )

    assert history == []


def test_semantic_version_history_returns_approved_versions(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    mock_working_data(monkeypatch, rows, version=1)

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )
    assert load_response.status_code == 200

    selection_params = [
        ("sheet_name", "Sheet1"),
        ("header_row", 1),
        ("column_indexes", 0),
        ("column_indexes", 1),
    ]

    # Build proposal.
    build_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=selection_params,
        json={},
    )
    assert build_response.status_code == 200

    registry = build_response.json()["registry"]
    assert registry is not None

    # Approve version 1.
    approval_one = client.post(
        f"/api/storage/{DATASET_ID}/semantic/approve",
        params=selection_params,
        json={"registry": registry},
    )
    assert approval_one.status_code == 200
    assert approval_one.json()["registry_version"] == 1

    # Approve the same valid registry again to create version 2.
    approval_two = client.post(
        f"/api/storage/{DATASET_ID}/semantic/approve",
        params=selection_params,
        json={"registry": registry},
    )
    assert approval_two.status_code == 200
    assert approval_two.json()["registry_version"] == 2

    # Retrieve history.
    history_response = client.get(
        f"/api/storage/{DATASET_ID}/semantic/versions",
        params=selection_params,
    )

    assert history_response.status_code == 200

    history = history_response.json()

    assert history["dataset_id"] == DATASET_ID
    assert history["total_versions"] == 2

    versions = history["versions"]

    assert [item["registry_version"] for item in versions] == [2, 1]
    assert all(item["working_version"] == 1 for item in versions)


def test_semantic_specific_version_retrieval(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    mock_working_data(monkeypatch, rows, version=1)

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )
    assert load_response.status_code == 200

    selection_params = [
        ("sheet_name", "Sheet1"),
        ("header_row", 1),
        ("column_indexes", 0),
        ("column_indexes", 1),
    ]

    build_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/build",
        params=selection_params,
        json={},
    )
    assert build_response.status_code == 200

    registry = build_response.json()["registry"]
    assert registry is not None

    approval_response = client.post(
        f"/api/storage/{DATASET_ID}/semantic/approve",
        params=selection_params,
        json={"registry": registry},
    )
    assert approval_response.status_code == 200

    response = client.get(
        f"/api/storage/{DATASET_ID}/semantic/versions/1",
        params=selection_params,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["dataset_id"] == DATASET_ID
    assert data["registry_version"] == 1

    saved_registry = data["registry"]["registry"]

    assert saved_registry["identity"]["dataset_id"] == DATASET_ID
    assert saved_registry["identity"]["working_version"] == 1

    assert all(
        "values" not in column
        for column in saved_registry["columns"]
    )

def test_semantic_specific_version_not_found(
    monkeypatch,
    storage_manager,
):
    rows = [
        {"Product": "Laptop", "Revenue": 1000},
    ]

    mock_working_data(monkeypatch, rows, version=1)

    load_response = client.post(
        f"/api/storage/{DATASET_ID}/load",
        json=SELECTION,
    )
    assert load_response.status_code == 200

    response = client.get(
        f"/api/storage/{DATASET_ID}/semantic/versions/99",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
    )

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "Semantic registry version not found."
    )

def test_semantic_specific_version_rejects_zero(
    storage_manager,
):
    response = client.get(
        f"/api/storage/{DATASET_ID}/semantic/versions/0",
        params=[
            ("sheet_name", "Sheet1"),
            ("header_row", 1),
            ("column_indexes", 0),
            ("column_indexes", 1),
        ],
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Registry version must be at least 1."
    )
