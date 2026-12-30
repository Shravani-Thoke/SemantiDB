
import pytest

from engine.semantic.schema_mapper import (
    map_schema_to_registry,
    calculate_schema_fingerprint,
)

from engine.semantic.models import (
    SemanticRole,
    MappingStatus,
)


@pytest.fixture
def valid_schema():
    return {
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


def test_creates_semantic_registry(valid_schema):
    result = map_schema_to_registry(valid_schema)

    registry = result["registry"]

    assert registry.identity.dataset_id == "test-dataset-id"
    assert len(registry.columns) == 4


def test_maps_expected_semantic_roles(valid_schema):
    result = map_schema_to_registry(valid_schema)

    columns = {
        column.name: column
        for column in result["registry"].columns
    }

    assert columns["Date"].role == SemanticRole.DATE
    assert columns["Product"].role == SemanticRole.DIMENSION
    assert columns["Quantity"].role == SemanticRole.MEASURE
    assert columns["Revenue"].role == SemanticRole.MEASURE


def test_exact_candidates_are_automatic(valid_schema):
    result = map_schema_to_registry(valid_schema)

    for column in result["registry"].columns:
        assert column.status == MappingStatus.AUTO


def test_default_date_is_assigned_when_unambiguous(valid_schema):
    result = map_schema_to_registry(valid_schema)

    assert result["registry"].settings.default_date == "Date"


def test_partial_candidate_requires_confirmation():
    schema = {
        "dataset_id": "dataset-1",
        "table_name": "sales",
        "working_version": 1,
        "columns": [
            {
                "name": "Monthly Revenue",
                "data_type": "BIGINT",
            }
        ],
    }

    result = map_schema_to_registry(schema)

    column = result["registry"].columns[0]

    assert column.role == SemanticRole.MEASURE
    assert column.status == MappingStatus.NEEDS_CONFIRM


def test_ambiguous_amount_is_unresolved():
    schema = {
        "dataset_id": "dataset-1",
        "table_name": "sales",
        "working_version": 1,
        "columns": [
            {
                "name": "Amount",
                "data_type": "BIGINT",
            }
        ],
    }

    with pytest.raises(ValueError, match="No unambiguous"):
        map_schema_to_registry(schema)


def test_sales_amount_remains_unresolved():
    schema = {
        "dataset_id": "dataset-1",
        "table_name": "sales",
        "working_version": 1,
        "columns": [
            {
                "name": "Sales Amount",
                "data_type": "BIGINT",
            }
        ],
    }

    with pytest.raises(ValueError, match="No unambiguous"):
        map_schema_to_registry(schema)


def test_unknown_column_is_reported():
    schema = {
        "dataset_id": "dataset-1",
        "table_name": "sales",
        "working_version": 1,
        "columns": [
            {"name": "Revenue", "data_type": "BIGINT"},
            {"name": "Column X", "data_type": "VARCHAR"},
        ],
    }

    result = map_schema_to_registry(schema)

    assert result["summary"]["mapped_columns"] == 1
    assert result["summary"]["unresolved_columns"] == 1

    assert (
        result["unresolved_columns"][0]["column_name"]
        == "Column X"
    )


def test_schema_fingerprint_is_deterministic(valid_schema):
    first = calculate_schema_fingerprint(valid_schema)
    second = calculate_schema_fingerprint(valid_schema)

    assert first == second


def test_schema_fingerprint_changes_when_column_changes(valid_schema):
    first = calculate_schema_fingerprint(valid_schema)

    valid_schema["columns"][0]["data_type"] = "VARCHAR"

    second = calculate_schema_fingerprint(valid_schema)

    assert first != second


def test_missing_required_schema_field_fails():
    with pytest.raises(ValueError, match="missing required fields"):
        map_schema_to_registry({
            "dataset_id": "dataset-1",
            "columns": [],
        })


def test_empty_columns_fail():
    schema = {
        "dataset_id": "dataset-1",
        "table_name": "sales",
        "working_version": 1,
        "columns": [],
    }

    with pytest.raises(ValueError):
        map_schema_to_registry(schema)
