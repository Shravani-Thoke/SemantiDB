
import pytest
from pydantic import ValidationError

from engine.semantic.models import (
    SemanticRegistry,
    SemanticColumn,
    DatasetIdentity,
    StructuralEvidence,
    SemanticRole,
    InferenceSource,
    MappingStatus,
    AggregateMetric,
    RatioMetric,
)


@pytest.fixture
def valid_registry_data():
    return {
        "version": 1,
        "identity": {
            "dataset_id": "test-dataset",
            "table_name": "dataset_test",
            "working_version": 1,
            "schema_fingerprint": "abc123",
        },
        "settings": {
            "default_date": "Date",
            "fiscal_year_start_month": 4,
            "currency": "INR",
            "locale": "en-IN",
        },
        "columns": [
            {
                "name": "Date",
                "business_name": "Transaction Date",
                "data_type": "DATE",
                "role": "date",
                "role_source": "rule",
                "role_confidence": 0.95,
            },
            {
                "name": "Revenue",
                "business_name": "Revenue",
                "data_type": "BIGINT",
                "role": "measure",
                "role_source": "rule",
                "role_confidence": 0.90,
                "additivity": "additive",
                "aggregation_confidence": 0.85,
                "allowed_aggregations": ["sum", "avg"],
            },
        ],
        "metrics": [
            {
                "kind": "agg",
                "name": "total_revenue",
                "label": "Total Revenue",
                "agg": "sum",
                "column": "Revenue",
                "source": "rule",
                "confidence": 0.90,
                "format": "currency",
            }
        ],
    }


def test_valid_registry_is_created(valid_registry_data):
    registry = SemanticRegistry.model_validate(
        valid_registry_data
    )

    assert registry.version == 1
    assert registry.identity.dataset_id == "test-dataset"
    assert len(registry.columns) == 2
    assert registry.metrics[0].name == "total_revenue"


def test_registry_serializes_to_json(valid_registry_data):
    registry = SemanticRegistry.model_validate(
        valid_registry_data
    )

    result = registry.model_dump(mode="json")

    assert result["columns"][1]["role"] == "measure"
    assert result["metrics"][0]["kind"] == "agg"


def test_invalid_role_is_rejected(valid_registry_data):
    valid_registry_data["columns"][0]["role"] = "unknown"

    with pytest.raises(ValidationError):
        SemanticRegistry.model_validate(valid_registry_data)


def test_confidence_outside_range_is_rejected():
    with pytest.raises(ValidationError):
        SemanticColumn(
            name="Revenue",
            business_name="Revenue",
            data_type="BIGINT",
            role="measure",
            role_source="rule",
            role_confidence=1.5,
        )


def test_duplicate_physical_columns_are_rejected(
    valid_registry_data,
):
    valid_registry_data["columns"].append(
        valid_registry_data["columns"][0].copy()
    )

    with pytest.raises(ValidationError, match="Duplicate"):
        SemanticRegistry.model_validate(valid_registry_data)


def test_invalid_default_date_is_rejected(
    valid_registry_data,
):
    valid_registry_data["settings"]["default_date"] = "Unknown"

    with pytest.raises(ValidationError, match="Default date"):
        SemanticRegistry.model_validate(valid_registry_data)


def test_invalid_fiscal_month_is_rejected(
    valid_registry_data,
):
    valid_registry_data["settings"]["fiscal_year_start_month"] = 13

    with pytest.raises(ValidationError):
        SemanticRegistry.model_validate(valid_registry_data)


def test_structural_evidence_validates_counts():
    with pytest.raises(ValidationError, match="non_null_count"):
        StructuralEvidence(
            row_count=10,
            non_null_count=11,
            n_unique=5,
            unique_ratio=0.5,
            missing_ratio=0.0,
        )


def test_locked_column_requires_locked_status():
    with pytest.raises(ValidationError, match="locked status"):
        SemanticColumn(
            name="Revenue",
            business_name="Revenue",
            data_type="BIGINT",
            role="measure",
            role_source="user",
            role_confidence=1.0,
            locked=True,
            status="confirmed",
        )


def test_ratio_metric_uses_structured_terms():
    metric = RatioMetric(
        kind="ratio",
        name="profit_margin",
        label="Profit Margin",
        numerator={
            "agg": "sum",
            "column": "Profit",
        },
        denominator={
            "agg": "sum",
            "column": "Revenue",
        },
        source="rule",
        confidence=0.85,
        format="percent",
    )

    assert metric.numerator.column == "Profit"
    assert metric.denominator.column == "Revenue"


def test_unknown_metric_kind_is_rejected():
    with pytest.raises(ValidationError):
        AggregateMetric(
            kind="unknown",
            name="invalid",
            label="Invalid",
            agg="sum",
            column="Revenue",
            source="rule",
            confidence=0.8,
        )
