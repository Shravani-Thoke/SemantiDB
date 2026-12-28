
import pytest

from datetime import date
from pathlib import Path

from engine.storage.duckdb_manager import DuckDBManager


@pytest.fixture
def manager(tmp_path: Path):
    database_path = tmp_path / "test_semantidb.duckdb"
    return DuckDBManager(database_path)


def test_load_dataset(manager):
    result = manager.load_dataset(
        table_name="sales_data",
        columns=["Product", "Quantity", "Revenue"],
        rows=[
            {"Product": "Laptop", "Quantity": 2, "Revenue": 80000.5},
            {"Product": "Mouse", "Quantity": 5, "Revenue": 2500.0},
        ],
        dataset_id="dataset_001",
        working_version=1,
    )

    assert result["row_count"] == 2
    assert result["dataset_id"] == "dataset_001"
    assert result["working_version"] == 1

    data = manager.query_read_only(
        "SELECT * FROM sales_data ORDER BY Product"
    )

    assert len(data) == 2
    assert data[0]["Product"] == "Laptop"
    assert data[0]["Quantity"] == 2


def test_column_type_inference(manager):
    manager.load_dataset(
        table_name="typed_data",
        columns=["Quantity", "Revenue", "Product", "SaleDate"],
        rows=[
            {
                "Quantity": 10,
                "Revenue": 1200.5,
                "Product": "Laptop",
                "SaleDate": date(2026, 12, 25),
            },
            {
                "Quantity": 20,
                "Revenue": 2500.0,
                "Product": "Mouse",
                "SaleDate": date(2026, 12, 26),
            },
        ],
        dataset_id="dataset_002",
        working_version=1,
    )

    result = manager.query_read_only("""
        SELECT
            typeof(Quantity) AS quantity_type,
            typeof(Revenue) AS revenue_type,
            typeof(Product) AS product_type,
            typeof(SaleDate) AS date_type
        FROM typed_data
        LIMIT 1
    """)

    assert result[0]["quantity_type"] == "BIGINT"
    assert result[0]["revenue_type"] == "DOUBLE"
    assert result[0]["product_type"] == "VARCHAR"
    assert result[0]["date_type"] == "DATE"


def test_null_values(manager):
    manager.load_dataset(
        table_name="null_data",
        columns=["Product", "Quantity"],
        rows=[
            {"Product": "Laptop", "Quantity": None},
            {"Product": "Mouse", "Quantity": 5},
        ],
        dataset_id="dataset_003",
        working_version=1,
    )

    result = manager.query_read_only(
        "SELECT * FROM null_data ORDER BY Product"
    )

    assert result[0]["Quantity"] is None
    assert result[1]["Quantity"] == 5


def test_empty_dataset(manager):
    result = manager.load_dataset(
        table_name="empty_data",
        columns=["Product", "Quantity"],
        rows=[],
        dataset_id="dataset_004",
        working_version=0,
    )

    assert result["row_count"] == 0

    data = manager.query_read_only(
        "SELECT * FROM empty_data"
    )

    assert data == []


def test_table_replacement(manager):
    manager.load_dataset(
        table_name="sales_data",
        columns=["Product", "Quantity"],
        rows=[
            {"Product": "Laptop", "Quantity": 2},
        ],
        dataset_id="dataset_005",
        working_version=1,
    )

    manager.load_dataset(
        table_name="sales_data",
        columns=["Product", "Quantity"],
        rows=[
            {"Product": "Laptop", "Quantity": 5},
            {"Product": "Mouse", "Quantity": 3},
        ],
        dataset_id="dataset_005",
        working_version=2,
    )

    data = manager.query_read_only(
        "SELECT * FROM sales_data ORDER BY Product"
    )

    assert len(data) == 2
    assert data[0]["Quantity"] == 5

    info = manager.get_table_info("sales_data")

    assert info["working_version"] == 2
    assert info["row_count"] == 2


def test_database_persistence(tmp_path):
    database_path = tmp_path / "persistent.duckdb"

    first_manager = DuckDBManager(database_path)

    first_manager.load_dataset(
        table_name="persistent_data",
        columns=["Product"],
        rows=[
            {"Product": "Laptop"},
        ],
        dataset_id="dataset_006",
        working_version=1,
    )

    # Open the same database through a new manager instance.
    second_manager = DuckDBManager(database_path)

    data = second_manager.query_read_only(
        "SELECT * FROM persistent_data"
    )

    assert len(data) == 1
    assert data[0]["Product"] == "Laptop"


def test_read_only_query_rejects_modification(manager):
    manager.load_dataset(
        table_name="sales_data",
        columns=["Quantity"],
        rows=[{"Quantity": 10}],
        dataset_id="dataset_007",
        working_version=1,
    )

    with pytest.raises(Exception):
        manager.query_read_only(
            "DROP TABLE sales_data"
        )

    # Confirm that the original table still exists.
    data = manager.query_read_only(
        "SELECT * FROM sales_data"
    )

    assert data[0]["Quantity"] == 10


def test_invalid_column_structure(manager):
    with pytest.raises(ValueError):
        manager.load_dataset(
            table_name="invalid_data",
            columns=["Product", "Quantity"],
            rows=[
                {"Product": "Laptop", "Quantity": 2, "Extra": "value"}
            ],
            dataset_id="dataset_008",
            working_version=1,
        )

def test_iso_date_strings_are_stored_as_dates(manager):
    manager.load_dataset(
        table_name="date_data",
        columns=["Date"],
        rows=[
            {"Date": "2026-12-01"},
            {"Date": "2026-12-02"},
        ],
        dataset_id="dataset_date",
        working_version=0,
    )

    result = manager.query_read_only("""
        SELECT Date, typeof(Date) AS date_type
        FROM date_data
        ORDER BY Date
    """)

    assert result[0]["date_type"] == "DATE"
    assert str(result[0]["Date"]) == "2026-12-01"


def test_numeric_strings_are_inferred_as_bigint():
    values = ["5", "10", "3"]

    assert DuckDBManager._infer_column_type(values) == "BIGINT"


def test_decimal_strings_are_inferred_as_double():
    values = ["10.5", "20.75"]

    assert DuckDBManager._infer_column_type(values) == "DOUBLE"


def test_mixed_numeric_strings_and_integers_are_bigint():
    values = ["5", 7, "10"]

    assert DuckDBManager._infer_column_type(values) == "BIGINT"


def test_leading_zero_strings_remain_varchar():
    values = ["001", "002"]

    assert DuckDBManager._infer_column_type(values) == "VARCHAR"


def test_get_table_info_returns_column_types(manager):
    manager.load_dataset(
        table_name="semantic_schema_test",
        columns=["Product", "Quantity", "Revenue"],
        rows=[
            {
                "Product": "Laptop",
                "Quantity": 5,
                "Revenue": 250000.0,
            },
            {
                "Product": "Mouse",
                "Quantity": 10,
                "Revenue": 5000.0,
            },
        ],
        dataset_id="dataset_semantic_001",
        working_version=2,
    )

    info = manager.get_table_info("semantic_schema_test")

    assert info["dataset_id"] == "dataset_semantic_001"
    assert info["working_version"] == 2
    assert info["row_count"] == 2

    assert info["columns"] == [
        "Product",
        "Quantity",
        "Revenue",
    ]

    assert info["column_types"] == {
        "Product": "VARCHAR",
        "Quantity": "BIGINT",
        "Revenue": "DOUBLE",
    }
