
import pytest

from engine.semantic.structural_profiler import profile_table


class FakeStorageManager:
    """Simulates the DuckDB manager for isolated profiler tests."""

    def __init__(self, table_info, responses):
        self.table_info = table_info
        self.responses = responses
        self.executed_queries = []

    def get_table_info(self, table_name):
        assert table_name == self.table_info["table_name"]
        return self.table_info

    def query_read_only(self, sql):
        self.executed_queries.append(sql)

        # Simulate the real DuckDB manager:
        # query_read_only() returns a list of row dictionaries.
        return [self.responses.pop(0)]


@pytest.fixture
def sample_table_info():
    return {
        "table_name": "sales_data",
        "dataset_id": "dataset_001",
        "working_version": 1,
        "row_count": 5,
        "columns": ["Revenue", "Product"],
        "column_types": {
            "Revenue": "DOUBLE",
            "Product": "VARCHAR",
        },
    }


def test_profiles_numeric_and_text_columns(sample_table_info):
    storage = FakeStorageManager(
        sample_table_info,
        [
            {
                "row_count": 5,
                "non_null_count": 4,
                "n_unique": 3,
                "minimum": -100.0,
                "maximum": 500.0,
                "integer_valued": False,
                "share_negative": 0.25,
                "sequential": None,
            },
            {
                "row_count": 5,
                "non_null_count": 5,
                "n_unique": 3,
                "minimum": "00125",
                "maximum": "T001",
                "average_text_length": 4.0,
                "average_word_count": 1.0,
                "leading_zeros": True,
            },
        ],
    )

    result = profile_table(storage, "sales_data")

    assert result["dataset_id"] == "dataset_001"
    assert result["working_version"] == 1
    assert result["row_count"] == 5

    revenue = result["columns"]["Revenue"]["evidence"]

    assert revenue["non_null_count"] == 4
    assert revenue["n_unique"] == 3
    assert revenue["unique_ratio"] == 0.75
    assert revenue["missing_ratio"] == 0.2
    assert revenue["minimum"] == -100.0
    assert revenue["maximum"] == 500.0
    assert revenue["share_negative"] == 0.25

    product = result["columns"]["Product"]["evidence"]

    assert product["leading_zeros"] is True
    assert product["average_text_length"] == 4.0

    assert len(storage.executed_queries) == 2


def test_profiles_empty_table():
    table_info = {
        "table_name": "empty_data",
        "dataset_id": "dataset_002",
        "working_version": 0,
        "row_count": 0,
        "columns": ["Revenue"],
        "column_types": {"Revenue": "DOUBLE"},
    }

    storage = FakeStorageManager(
        table_info,
        [{
            "row_count": 0,
            "non_null_count": 0,
            "n_unique": 0,
            "minimum": None,
            "maximum": None,
            "integer_valued": None,
            "share_negative": None,
            "sequential": None,
        }],
    )

    result = profile_table(storage, "empty_data")

    evidence = result["columns"]["Revenue"]["evidence"]

    assert evidence["row_count"] == 0
    assert evidence["non_null_count"] == 0
    assert evidence["n_unique"] == 0
    assert evidence["unique_ratio"] == 0
    assert evidence["missing_ratio"] == 0


def test_profiles_null_only_column():
    table_info = {
        "table_name": "null_data",
        "dataset_id": "dataset_003",
        "working_version": 0,
        "row_count": 3,
        "columns": ["Revenue"],
        "column_types": {"Revenue": "DOUBLE"},
    }

    storage = FakeStorageManager(
        table_info,
        [{
            "row_count": 3,
            "non_null_count": 0,
            "n_unique": 0,
            "minimum": None,
            "maximum": None,
            "integer_valued": None,
            "share_negative": None,
            "sequential": None,
        }],
    )

    result = profile_table(storage, "null_data")

    evidence = result["columns"]["Revenue"]["evidence"]

    assert evidence["missing_ratio"] == 1.0
    assert evidence["unique_ratio"] == 0.0
    assert evidence["minimum"] is None
    assert evidence["maximum"] is None


def test_rejects_mismatched_column_metadata():
    table_info = {
        "table_name": "invalid_data",
        "dataset_id": "dataset_004",
        "working_version": 0,
        "row_count": 2,
        "columns": ["Revenue"],
        "column_types": {"Product": "VARCHAR"},
    }

    storage = FakeStorageManager(table_info, [])

    with pytest.raises(ValueError, match="do not match"):
        profile_table(storage, "invalid_data")


def test_rejects_duplicate_columns():
    table_info = {
        "table_name": "duplicate_data",
        "dataset_id": "dataset_005",
        "working_version": 0,
        "row_count": 2,
        "columns": ["Revenue", "Revenue"],
        "column_types": {"Revenue": "DOUBLE"},
    }

    storage = FakeStorageManager(table_info, [])

    with pytest.raises(ValueError, match="Duplicate columns"):
        profile_table(storage, "duplicate_data")

def test_profile_table_raises_when_row_counts_mismatch():
    storage = FakeStorageManager(
        table_info={
            "table_name": "sales",
            "dataset_id": "dataset_1",
            "working_version": 1,
            "row_count": 5,
            "columns": ["Revenue"],
            "column_types": {"Revenue": "BIGINT"},
        },
        responses=[
            {
                "row_count": 4,
                "non_null_count": 4,
                "n_unique": 4,
                "minimum": 100,
                "maximum": 400,
                "integer_valued": True,
                "share_negative": 0.0,
                "sequential": 1.0,
            }
        ],
    )

    with pytest.raises(
        ValueError,
        match="Profiler row count does not match table metadata.",
    ):
        profile_table(storage, "sales")

        