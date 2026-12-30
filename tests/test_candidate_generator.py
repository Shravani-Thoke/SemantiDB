
import pytest

from engine.semantic.candidate_generator import (
    normalize_column_name,
    generate_semantic_candidates,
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


def test_normalize_column_name():
    assert normalize_column_name("Sales Revenue") == "sales_revenue"
    assert normalize_column_name("Order-Date") == "order_date"


def test_generates_expected_candidates(valid_schema):
    result = generate_semantic_candidates(valid_schema)

    columns = result["columns"]

    assert columns[0]["candidates"][0]["canonical_name"] == "date"
    assert columns[1]["candidates"][0]["canonical_name"] == "product"
    assert columns[2]["candidates"][0]["canonical_name"] == "quantity"
    assert columns[3]["candidates"][0]["canonical_name"] == "revenue"


def test_candidates_have_high_confidence(valid_schema):
    result = generate_semantic_candidates(valid_schema)

    for column in result["columns"]:
        assert column["candidates"][0]["confidence"] == "high"


def test_numeric_type_mismatch_is_not_mapped():
    schema = {
        "columns": [
            {"name": "Revenue", "data_type": "VARCHAR"}
        ]
    }

    result = generate_semantic_candidates(schema)

    assert result["columns"][0]["candidates"] == []
    assert result["columns"][0]["status"] == "unresolved"


def test_unknown_column_remains_unresolved():
    schema = {
        "columns": [
            {"name": "Column X", "data_type": "VARCHAR"}
        ]
    }

    result = generate_semantic_candidates(schema)

    assert result["columns"][0]["status"] == "unresolved"


def test_ambiguous_name_is_not_high_confidence():
    schema = {
        "columns": [
            {"name": "Amount", "data_type": "BIGINT"}
        ]
    }

    result = generate_semantic_candidates(schema)
    candidate = result["columns"][0]["candidates"][0]

    assert candidate["confidence"] == "low"
    assert candidate["semantic_type"] == "unknown"
    assert candidate["origin"] == "ambiguous_name"


def test_rejects_empty_schema_columns():
    with pytest.raises(ValueError, match="valid columns"):
        generate_semantic_candidates({"columns": []})


def test_rejects_invalid_column_structure():
    with pytest.raises(ValueError, match="dictionary"):
        generate_semantic_candidates({"columns": ["Revenue"]})


import pytest

from engine.semantic.candidate_generator import (
    normalize_column_name,
    generate_semantic_candidates,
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


def test_normalize_column_name():
    assert normalize_column_name("Sales Revenue") == "sales_revenue"
    assert normalize_column_name("Order-Date") == "order_date"


def test_generates_expected_candidates(valid_schema):
    result = generate_semantic_candidates(valid_schema)

    columns = result["columns"]

    assert columns[0]["candidates"][0]["canonical_name"] == "date"
    assert columns[1]["candidates"][0]["canonical_name"] == "product"
    assert columns[2]["candidates"][0]["canonical_name"] == "quantity"
    assert columns[3]["candidates"][0]["canonical_name"] == "revenue"


def test_exact_aliases_have_high_confidence(valid_schema):
    result = generate_semantic_candidates(valid_schema)

    for column in result["columns"]:
        assert column["candidates"][0]["confidence"] == "high"


def test_partial_name_match_has_medium_confidence():
    schema = {
        "columns": [
            {"name": "Monthly Revenue", "data_type": "BIGINT"}
        ]
    }

    result = generate_semantic_candidates(schema)
    candidate = result["columns"][0]["candidates"][0]

    assert candidate["canonical_name"] == "revenue"
    assert candidate["confidence"] == "medium"
    assert candidate["origin"] == "partial_name_match"



def test_sales_amount_preserves_multiple_candidates():
    schema = {
        "columns": [
            {"name": "Sales Amount", "data_type": "BIGINT"}
        ]
    }

    result = generate_semantic_candidates(schema)
    candidates = result["columns"][0]["candidates"]

    canonical_names = {
        candidate["canonical_name"]
        for candidate in candidates
    }

    assert "sales" in canonical_names
    assert "revenue" in canonical_names

    assert all(
        candidate["confidence"] == "medium"
        for candidate in candidates
    )

    assert all(
        candidate["origin"] == "partial_name_match"
        for candidate in candidates
    )


def test_ambiguous_amount_has_low_confidence():
    schema = {
        "columns": [
            {"name": "Amount", "data_type": "BIGINT"}
        ]
    }

    result = generate_semantic_candidates(schema)
    candidate = result["columns"][0]["candidates"][0]

    assert candidate["confidence"] == "low"
    assert candidate["semantic_type"] == "unknown"
    assert candidate["origin"] == "ambiguous_name"


def test_numeric_type_mismatch_is_not_mapped():
    schema = {
        "columns": [
            {"name": "Revenue", "data_type": "VARCHAR"}
        ]
    }

    result = generate_semantic_candidates(schema)

    assert result["columns"][0]["candidates"] == []
    assert result["columns"][0]["status"] == "unresolved"


def test_unknown_column_remains_unresolved():
    schema = {
        "columns": [
            {"name": "Column X", "data_type": "VARCHAR"}
        ]
    }

    result = generate_semantic_candidates(schema)

    assert result["columns"][0]["status"] == "unresolved"


def test_rejects_empty_schema_columns():
    with pytest.raises(ValueError, match="valid columns"):
        generate_semantic_candidates({"columns": []})


def test_rejects_invalid_column_structure():
    with pytest.raises(ValueError, match="dictionary"):
        generate_semantic_candidates({"columns": ["Revenue"]})
