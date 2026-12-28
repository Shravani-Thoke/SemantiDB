
import pytest

from engine.semantic.schema_extractor import extract_schema


@pytest.fixture
def valid_table_info():
    return {
        "table_name": "dataset_test123",
        "dataset_id": "test-dataset-id",
        "working_version": 1,
        "row_count": 4,
        "columns": [
            "Date",
            "Product",
            "Quantity",
            "Revenue",
        ],
        "column_types": {
            "Date": "DATE",
            "Product": "VARCHAR",
            "Quantity": "BIGINT",
            "Revenue": "BIGINT",
        },
    }


def test_extract_schema_returns_expected_structure(valid_table_info):
    result = extract_schema(valid_table_info)

    assert result == {
        "table_name": "dataset_test123",
        "dataset_id": "test-dataset-id",
        "working_version": 1,
        "row_count": 4,
        "columns": [
            {"name": "Date", "data_type": "DATE"},
            {"name": "Product", "data_type": "VARCHAR"},
            {"name": "Quantity", "data_type": "BIGINT"},
            {"name": "Revenue", "data_type": "BIGINT"},
        ],
    }


def test_extract_schema_preserves_column_order(valid_table_info):
    result = extract_schema(valid_table_info)

    names = [column["name"] for column in result["columns"]]

    assert names == [
        "Date",
        "Product",
        "Quantity",
        "Revenue",
    ]


def test_extract_schema_rejects_missing_metadata_field(valid_table_info):
    del valid_table_info["working_version"]

    with pytest.raises(ValueError, match="Missing table metadata fields"):
        extract_schema(valid_table_info)


def test_extract_schema_rejects_empty_columns(valid_table_info):
    valid_table_info["columns"] = []
    valid_table_info["column_types"] = {}

    with pytest.raises(ValueError, match="no valid columns"):
        extract_schema(valid_table_info)


def test_extract_schema_rejects_duplicate_columns(valid_table_info):
    valid_table_info["columns"] = [
        "Date",
        "Product",
        "Date",
        "Revenue",
    ]

    with pytest.raises(ValueError, match="Duplicate column names"):
        extract_schema(valid_table_info)


def test_extract_schema_rejects_column_type_mismatch(valid_table_info):
    del valid_table_info["column_types"]["Revenue"]

    with pytest.raises(ValueError, match="do not match"):
        extract_schema(valid_table_info)


def test_extract_schema_rejects_non_dictionary_column_types(valid_table_info):
    valid_table_info["column_types"] = [
        "DATE",
        "VARCHAR",
        "BIGINT",
        "BIGINT",
    ]

    with pytest.raises(ValueError, match="must be a dictionary"):
        extract_schema(valid_table_info)
