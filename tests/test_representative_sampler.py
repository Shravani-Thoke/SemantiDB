
import pytest

import duckdb

from engine.semantic.representative_sampler import (
    DEFAULT_SAMPLE_SIZE,
    MAX_SAMPLE_SIZE,
    sample_representative_values,
)


class FakeStorageManager:
    """Small adapter around a temporary DuckDB database for tests."""

    def __init__(self, database_path):
        self.database_path = str(database_path)

    def get_table_info(self, table_name):
        with duckdb.connect(self.database_path, read_only=True) as conn:
            metadata = conn.execute(
                """
                SELECT dataset_id, working_version, row_count, column_names
                FROM _semantidb_metadata
                WHERE table_name = ?
                """,
                [table_name],
            ).fetchone()

            if metadata is None:
                raise ValueError("Table metadata not found")

            column_rows = conn.execute(
                """
                SELECT column_name, data_type
                FROM information_schema.columns
                WHERE table_name = ?
                ORDER BY ordinal_position
                """,
                [table_name],
            ).fetchall()

        return {
            "table_name": table_name,
            "dataset_id": metadata[0],
            "working_version": metadata[1],
            "row_count": metadata[2],
            "columns": [row[0] for row in column_rows],
            "column_types": {
                row[0]: row[1] for row in column_rows
            },
        }

    def query_read_only(self, sql):
        with duckdb.connect(self.database_path, read_only=True) as conn:
            cursor = conn.execute(sql)
            columns = [item[0] for item in cursor.description]
            return [
                dict(zip(columns, row))
                for row in cursor.fetchall()
            ]


@pytest.fixture
def storage_manager(tmp_path):
    database_path = tmp_path / "sampler_test.duckdb"

    with duckdb.connect(str(database_path)) as conn:
        conn.execute(
            """
            CREATE TABLE sales (
                Product VARCHAR,
                Quantity INTEGER,
                Revenue DOUBLE,
                Customer_Email VARCHAR,
                Empty_Column VARCHAR,
                Binary_Data BLOB
            )
            """
        )

        conn.execute(
            """
            INSERT INTO sales VALUES
            ('Laptop', 5, 250000, 'a@example.com', NULL, NULL),
            ('Mouse', 7, 10000, 'b@example.com', NULL, NULL),
            ('Keyboard', 10, 15000, 'c@example.com', NULL, NULL),
            ('Monitor', 3, 45000, 'd@example.com', NULL, NULL),
            ('Laptop', 5, 250000, 'a@example.com', NULL, NULL),
            ('Tablet', NULL, 30000, 'e@example.com', NULL, NULL)
            """
        )

        conn.execute(
            """
            CREATE TABLE _semantidb_metadata (
                table_name VARCHAR,
                dataset_id VARCHAR,
                working_version INTEGER,
                row_count INTEGER,
                column_names VARCHAR[]
            )
            """
        )

        conn.execute(
            """
            INSERT INTO _semantidb_metadata VALUES
            ('sales', 'dataset-test-001', 2, 6,
             ['Product', 'Quantity', 'Revenue',
              'Customer_Email', 'Empty_Column', 'Binary_Data'])
            """
        )

    return FakeStorageManager(database_path)


def test_returns_distinct_non_null_values(storage_manager):
    result = sample_representative_values(
        storage_manager,
        "sales",
        columns=["Product"],
    )

    values = result["columns"]["Product"]["sample_values"]

    assert len(values) == len(set(values))
    assert None not in values
    assert set(values) == {
        "Laptop", "Mouse", "Keyboard", "Monitor", "Tablet"
    }


def test_respects_sample_size_limit(storage_manager):
    result = sample_representative_values(
        storage_manager,
        "sales",
        columns=["Product"],
        sample_size=3,
    )

    assert result["columns"]["Product"]["sample_count"] == 3


def test_sampling_is_deterministic(storage_manager):
    first = sample_representative_values(
        storage_manager, "sales", columns=["Product"]
    )

    second = sample_representative_values(
        storage_manager, "sales", columns=["Product"]
    )

    assert (
        first["columns"]["Product"]["sample_values"]
        == second["columns"]["Product"]["sample_values"]
    )


def test_sensitive_columns_are_excluded_by_default(storage_manager):
    result = sample_representative_values(
        storage_manager,
        "sales",
        columns=["Customer_Email"],
    )

    column = result["columns"]["Customer_Email"]

    assert column["status"] == "excluded"
    assert column["sample_values"] == []
    assert column["sample_count"] == 0


def test_explicitly_excluded_column(storage_manager):
    result = sample_representative_values(
        storage_manager,
        "sales",
        columns=["Revenue"],
        excluded_columns={"Revenue"},
    )

    assert result["columns"]["Revenue"]["status"] == "excluded"


@pytest.mark.parametrize(
    "sample_size",
    [0, -1, MAX_SAMPLE_SIZE + 1, "5", True, 1.5],
)
def test_rejects_invalid_sample_size(storage_manager, sample_size):
    with pytest.raises(ValueError):
        sample_representative_values(
            storage_manager,
            "sales",
            sample_size=sample_size,
        )


def test_rejects_unknown_column(storage_manager):
    with pytest.raises(ValueError, match="Unknown columns"):
        sample_representative_values(
            storage_manager,
            "sales",
            columns=["Unknown_Column"],
        )


def test_handles_empty_column(storage_manager):
    result = sample_representative_values(
        storage_manager,
        "sales",
        columns=["Empty_Column"],
    )

    column = result["columns"]["Empty_Column"]

    assert column["status"] == "empty"
    assert column["sample_values"] == []
    assert column["sample_count"] == 0


def test_skips_binary_column(storage_manager):
    result = sample_representative_values(
        storage_manager,
        "sales",
        columns=["Binary_Data"],
    )

    assert result["columns"]["Binary_Data"]["status"] == "unsupported"
    assert result["columns"]["Binary_Data"]["sample_values"] == []


def test_default_sample_size_is_five():
    assert DEFAULT_SAMPLE_SIZE == 5


def test_metadata_is_returned(storage_manager):
    result = sample_representative_values(
        storage_manager,
        "sales",
        columns=["Product"],
    )

    assert result["table_name"] == "sales"
    assert result["dataset_id"] == "dataset-test-001"
    assert result["working_version"] == 2


def test_sampling_does_not_modify_dataset(storage_manager):
    before = storage_manager.query_read_only(
        "SELECT COUNT(*) AS count FROM sales"
    )

    sample_representative_values(
        storage_manager,
        "sales",
    )

    after = storage_manager.query_read_only(
        "SELECT COUNT(*) AS count FROM sales"
    )

    assert before == after
