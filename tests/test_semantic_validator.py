
import pytest

from engine.semantic.models import (
    SemanticRegistry,
    SemanticColumn,
    SemanticRole,
    InferenceSource,
    MappingStatus,
    ConfidenceLevel,
    Additivity,
    AggregationFunction,
    SemanticSynonym,
    SynonymSource,
    AggregateMetric,
    CountDistinctMetric,
    RatioMetric,
    WeightedAverageMetric,
    RatioTerm,
)

from engine.semantic.validator import validate_registry


# --------------------------------------------------
# Shared fixtures
# --------------------------------------------------

def make_column(
    name,
    business_name,
    data_type,
    role,
    additivity=None,
    allowed_aggregations=None,
    synonyms=None,
):
    return SemanticColumn(
        name=name,
        business_name=business_name,
        data_type=data_type,
        role=role,
        role_source=InferenceSource.RULE,
        role_confidence=0.95,
        additivity=additivity,
        aggregation_confidence=0.90 if additivity else None,
        allowed_aggregations=allowed_aggregations or [],
        synonyms=synonyms or [],
    )


def make_registry(
    columns=None,
    metrics=None,
    dataset_id="dataset-123",
    table_name="sales",
    working_version=1,
):
    return SemanticRegistry(
        identity={
            "dataset_id": dataset_id,
            "table_name": table_name,
            "working_version": working_version,
            "schema_fingerprint": "fingerprint-123",
        },
        columns=columns or [
            make_column(
                "Date",
                "Transaction Date",
                "DATE",
                SemanticRole.DATE,
            ),
            make_column(
                "Revenue",
                "Revenue",
                "BIGINT",
                SemanticRole.MEASURE,
                Additivity.ADDITIVE,
                [
                    AggregationFunction.SUM,
                    AggregationFunction.AVG,
                    AggregationFunction.MIN,
                    AggregationFunction.MAX,
                ],
            ),
            make_column(
                "Product",
                "Product",
                "VARCHAR",
                SemanticRole.DIMENSION,
            ),
            make_column(
                "Quantity",
                "Quantity",
                "BIGINT",
                SemanticRole.MEASURE,
                Additivity.ADDITIVE,
                [
                    AggregationFunction.SUM,
                    AggregationFunction.AVG,
                ],
            ),
        ],
        metrics=metrics or [],
    )


def make_actual_schema(
    dataset_id="dataset-123",
    table_name="sales",
    working_version=1,
    columns=None,
):
    return {
        "dataset_id": dataset_id,
        "table_name": table_name,
        "working_version": working_version,
        "columns": columns or [
            {"name": "Date", "data_type": "DATE"},
            {"name": "Revenue", "data_type": "BIGINT"},
            {"name": "Product", "data_type": "VARCHAR"},
            {"name": "Quantity", "data_type": "BIGINT"},
        ],
    }


# --------------------------------------------------
# 1. Basic validation
# --------------------------------------------------

def test_valid_registry_passes():
    registry = make_registry()
    actual_schema = make_actual_schema()

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is True
    assert result.errors == []

    assert set(result.validated_columns) == {
        "Date",
        "Revenue",
        "Product",
        "Quantity",
    }


def test_validation_report_contains_expected_fields():
    result = validate_registry(
        make_registry(),
        make_actual_schema(),
    )

    assert isinstance(result.is_valid, bool)
    assert isinstance(result.errors, list)
    assert isinstance(result.warnings, list)
    assert isinstance(result.validated_columns, list)
    assert isinstance(result.validated_metrics, list)


# --------------------------------------------------
# 2. Dataset identity validation
# --------------------------------------------------

def test_dataset_id_mismatch_fails():
    registry = make_registry()

    actual_schema = make_actual_schema(
        dataset_id="different-dataset"
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is False

    assert any(
        error.code == "DATASET_ID_MISMATCH"
        for error in result.errors
    )


def test_table_name_mismatch_fails():
    registry = make_registry()

    actual_schema = make_actual_schema(
        table_name="different_table"
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is False

    assert any(
        error.code == "TABLE_NAME_MISMATCH"
        for error in result.errors
    )


def test_working_version_mismatch_fails():
    registry = make_registry(working_version=1)

    actual_schema = make_actual_schema(
        working_version=2
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is False

    assert any(
        error.code == "WORKING_VERSION_MISMATCH"
        for error in result.errors
    )


# --------------------------------------------------
# 3. Physical column validation
# --------------------------------------------------

def test_missing_physical_column_fails():
    registry = make_registry()

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Date", "data_type": "DATE"},
            {"name": "Revenue", "data_type": "BIGINT"},
            {"name": "Product", "data_type": "VARCHAR"},
        ]
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is False

    assert any(
        error.code == "COLUMN_NOT_FOUND"
        for error in result.errors
    )


def test_column_type_mismatch_fails():
    registry = make_registry()

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Date", "data_type": "DATE"},
            {"name": "Revenue", "data_type": "VARCHAR"},
            {"name": "Product", "data_type": "VARCHAR"},
            {"name": "Quantity", "data_type": "BIGINT"},
        ]
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is False

    assert any(
        error.code == "COLUMN_TYPE_MISMATCH"
        for error in result.errors
    )


# --------------------------------------------------
# 4. Semantic role validation
# --------------------------------------------------

def test_incompatible_measure_role_fails():
    columns = [
        make_column(
            "Product",
            "Product",
            "VARCHAR",
            SemanticRole.MEASURE,
        )
    ]

    registry = make_registry(columns=columns)

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Product", "data_type": "VARCHAR"}
        ]
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is False

    assert any(
        error.code == "ROLE_TYPE_INCOMPATIBLE"
        for error in result.errors
    )


def test_numeric_measure_role_passes():
    columns = [
        make_column(
            "Revenue",
            "Revenue",
            "BIGINT",
            SemanticRole.MEASURE,
            Additivity.ADDITIVE,
        )
    ]

    registry = make_registry(columns=columns)

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Revenue", "data_type": "BIGINT"}
        ]
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is True
    assert "Revenue" in result.validated_columns


def test_date_role_with_numeric_type_fails():
    columns = [
        make_column(
            "Revenue",
            "Revenue",
            "BIGINT",
            SemanticRole.DATE,
        )
    ]

    registry = make_registry(columns=columns)

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Revenue", "data_type": "BIGINT"}
        ]
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is False

    assert any(
        error.code == "ROLE_TYPE_INCOMPATIBLE"
        for error in result.errors
    )


# --------------------------------------------------
# 5. Aggregate metric validation
# --------------------------------------------------

def test_valid_aggregate_metric_passes():
    metric = AggregateMetric(
        kind="agg",
        name="total_revenue",
        label="Total Revenue",
        agg=AggregationFunction.SUM,
        column="Revenue",
        source=InferenceSource.RULE,
        confidence=0.95,
    )

    registry = make_registry(metrics=[metric])

    result = validate_registry(
        registry,
        make_actual_schema(),
    )

    assert result.is_valid is True
    assert "total_revenue" in result.validated_metrics


def test_metric_referencing_missing_column_fails():
    metric = AggregateMetric(
        kind="agg",
        name="total_sales",
        label="Total Sales",
        agg=AggregationFunction.SUM,
        column="UnknownColumn",
        source=InferenceSource.RULE,
        confidence=0.90,
    )

    registry = make_registry(metrics=[metric])

    result = validate_registry(
        registry,
        make_actual_schema(),
    )

    assert result.is_valid is False

    assert any(
        error.code == "METRIC_COLUMN_NOT_FOUND"
        for error in result.errors
    )


def test_aggregate_metric_requires_measure_column():
    metric = AggregateMetric(
        kind="agg",
        name="product_total",
        label="Product Total",
        agg=AggregationFunction.SUM,
        column="Product",
        source=InferenceSource.RULE,
        confidence=0.90,
    )

    registry = make_registry(metrics=[metric])

    result = validate_registry(
        registry,
        make_actual_schema(),
    )

    assert result.is_valid is False

    assert any(
        error.code == "METRIC_COLUMN_NOT_MEASURE"
        for error in result.errors
    )


def test_disallowed_aggregation_fails():
    metric = AggregateMetric(
        kind="agg",
        name="maximum_revenue",
        label="Maximum Revenue",
        agg=AggregationFunction.MAX,
        column="Quantity",
        source=InferenceSource.RULE,
        confidence=0.90,
    )

    registry = make_registry(metrics=[metric])

    result = validate_registry(
        registry,
        make_actual_schema(),
    )

    assert result.is_valid is False

    assert any(
        error.code == "AGGREGATION_NOT_ALLOWED"
        for error in result.errors
    )


# --------------------------------------------------
# 6. Additivity validation
# --------------------------------------------------

def test_non_additive_sum_fails():
    columns = [
        make_column(
            "Margin",
            "Margin",
            "DOUBLE",
            SemanticRole.MEASURE,
            Additivity.NON_ADDITIVE,
            [AggregationFunction.AVG],
        )
    ]

    metric = AggregateMetric(
        kind="agg",
        name="total_margin",
        label="Total Margin",
        agg=AggregationFunction.SUM,
        column="Margin",
        source=InferenceSource.RULE,
        confidence=0.90,
    )

    registry = make_registry(
        columns=columns,
        metrics=[metric],
    )

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Margin", "data_type": "DOUBLE"}
        ]
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is False

    assert any(
        error.code == "NON_ADDITIVE_SUM"
        for error in result.errors
    )


def test_semi_additive_sum_generates_warning():
    columns = [
        make_column(
            "Inventory",
            "Inventory Balance",
            "BIGINT",
            SemanticRole.MEASURE,
            Additivity.SEMI_ADDITIVE,
            [AggregationFunction.SUM],
        )
    ]

    metric = AggregateMetric(
        kind="agg",
        name="total_inventory",
        label="Total Inventory",
        agg=AggregationFunction.SUM,
        column="Inventory",
        source=InferenceSource.RULE,
        confidence=0.90,
    )

    registry = make_registry(
        columns=columns,
        metrics=[metric],
    )

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Inventory", "data_type": "BIGINT"}
        ]
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is True

    assert any(
        warning.code == "SEMI_ADDITIVE_SUM"
        for warning in result.warnings
    )


# --------------------------------------------------
# 7. Other metric types
# --------------------------------------------------

def test_count_distinct_metric_passes():
    metric = CountDistinctMetric(
        kind="count_distinct",
        name="unique_products",
        label="Unique Products",
        column="Product",
        source=InferenceSource.RULE,
        confidence=0.95,
    )

    registry = make_registry(metrics=[metric])

    result = validate_registry(
        registry,
        make_actual_schema(),
    )

    assert result.is_valid is True
    assert "unique_products" in result.validated_metrics


def test_ratio_metric_passes():
    metric = RatioMetric(
        kind="ratio",
        name="revenue_per_quantity",
        label="Revenue per Quantity",
        numerator=RatioTerm(
            agg="sum",
            column="Revenue",
        ),
        denominator=RatioTerm(
            agg="sum",
            column="Quantity",
        ),
        source=InferenceSource.RULE,
        confidence=0.90,
    )

    registry = make_registry(metrics=[metric])

    result = validate_registry(
        registry,
        make_actual_schema(),
    )

    assert result.is_valid is True
    assert "revenue_per_quantity" in result.validated_metrics


def test_weighted_average_metric_passes():
    metric = WeightedAverageMetric(
        kind="weighted_avg",
        name="weighted_revenue",
        label="Weighted Revenue",
        value="Revenue",
        weight="Quantity",
        source=InferenceSource.RULE,
        confidence=0.90,
    )

    registry = make_registry(metrics=[metric])

    result = validate_registry(
        registry,
        make_actual_schema(),
    )

    assert result.is_valid is True
    assert "weighted_revenue" in result.validated_metrics


# --------------------------------------------------
# 8. Synonym validation
# --------------------------------------------------

def test_conflicting_synonyms_generate_warning():
    columns = [
        make_column(
            "Revenue",
            "Revenue",
            "BIGINT",
            SemanticRole.MEASURE,
            synonyms=[
                SemanticSynonym(
                    word="sales",
                    source=SynonymSource.USER,
                )
            ],
        ),
        make_column(
            "Quantity",
            "Quantity",
            "BIGINT",
            SemanticRole.MEASURE,
            synonyms=[
                SemanticSynonym(
                    word=" SALES ",
                    source=SynonymSource.USER,
                )
            ],
        ),
    ]

    registry = make_registry(columns=columns)

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Revenue", "data_type": "BIGINT"},
            {"name": "Quantity", "data_type": "BIGINT"},
        ]
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is True

    assert any(
        warning.code == "AMBIGUOUS_SYNONYM"
        for warning in result.warnings
    )


# --------------------------------------------------
# 9. Invalid schema input
# --------------------------------------------------

def test_missing_actual_schema_fields_raise_error():
    registry = make_registry()

    with pytest.raises(ValueError):
        validate_registry(
            registry,
            {"dataset_id": "dataset-123"},
        )


def test_duplicate_actual_schema_columns_raise_error():
    registry = make_registry()

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Revenue", "data_type": "BIGINT"},
            {"name": "Revenue", "data_type": "BIGINT"},
        ]
    )

    with pytest.raises(ValueError):
        validate_registry(registry, actual_schema)

def test_non_additive_sum_fails_even_when_allowed():
    columns = [
        make_column(
            "Margin",
            "Margin",
            "DOUBLE",
            SemanticRole.MEASURE,
            Additivity.NON_ADDITIVE,
            [AggregationFunction.SUM],
        )
    ]

    metric = AggregateMetric(
        kind="agg",
        name="total_margin",
        label="Total Margin",
        agg=AggregationFunction.SUM,
        column="Margin",
        source=InferenceSource.RULE,
        confidence=0.90,
    )

    registry = make_registry(
        columns=columns,
        metrics=[metric],
    )

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Margin", "data_type": "DOUBLE"}
        ]
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is False

    assert any(
        error.code == "NON_ADDITIVE_SUM"
        for error in result.errors
    )

def test_metric_and_column_synonym_collision_generates_warning():
    columns = [
        make_column(
            "Revenue",
            "Revenue",
            "BIGINT",
            SemanticRole.MEASURE,
            synonyms=[
                SemanticSynonym(
                    word="sales",
                    source=SynonymSource.USER,
                )
            ],
        )
    ]

    metric = AggregateMetric(
        kind="agg",
        name="total_revenue",
        label="Total Revenue",
        agg=AggregationFunction.SUM,
        column="Revenue",
        synonyms=[
            SemanticSynonym(
                word="sales",
                source=SynonymSource.USER,
            )
        ],
        source=InferenceSource.RULE,
        confidence=0.95,
    )

    registry = make_registry(
        columns=columns,
        metrics=[metric],
    )

    actual_schema = make_actual_schema(
        columns=[
            {"name": "Revenue", "data_type": "BIGINT"}
        ]
    )

    result = validate_registry(registry, actual_schema)

    assert result.is_valid is True

    assert any(
        warning.code == "AMBIGUOUS_SYNONYM"
        for warning in result.warnings
    )