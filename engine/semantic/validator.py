
from typing import Literal

from pydantic import Field

from engine.semantic.models import (
    SemanticModel,
    SemanticRegistry,
    SemanticRole,
    AggregateMetric,
    CountDistinctMetric,
    RatioMetric,
    WeightedAverageMetric,
)


# --------------------------------------------------
# Validation report models
# --------------------------------------------------

class ValidationIssue(SemanticModel):
    code: str
    message: str
    severity: Literal["error", "warning"]
    target: str


class SemanticValidationReport(SemanticModel):
    is_valid: bool

    errors: list[ValidationIssue] = Field(
        default_factory=list
    )

    warnings: list[ValidationIssue] = Field(
        default_factory=list
    )

    validated_columns: list[str] = Field(
        default_factory=list
    )

    validated_metrics: list[str] = Field(
        default_factory=list
    )


# --------------------------------------------------
# Data type helpers
# --------------------------------------------------

NUMERIC_TYPES = {
    "TINYINT",
    "SMALLINT",
    "INTEGER",
    "INT",
    "BIGINT",
    "HUGEINT",
    "UTINYINT",
    "USMALLINT",
    "UINTEGER",
    "UBIGINT",
    "FLOAT",
    "REAL",
    "DOUBLE",
    "DECIMAL",
    "NUMERIC",
}

DATE_TYPES = {
    "DATE",
    "TIMESTAMP",
    "TIMESTAMP WITH TIME ZONE",
    "TIMESTAMP WITHOUT TIME ZONE",
}

TEXT_TYPES = {
    "VARCHAR",
    "CHAR",
    "CHARACTER",
    "TEXT",
    "STRING",
}

BOOLEAN_TYPES = {
    "BOOLEAN",
    "BOOL",
}


def normalize_type(data_type: str) -> str:
    """Normalize a database type name."""

    normalized = " ".join(data_type.upper().split())

    aliases = {
        "INT4": "INTEGER",
        "INT8": "BIGINT",
        "INT2": "SMALLINT",
        "FLOAT4": "FLOAT",
        "FLOAT8": "DOUBLE",
        "BOOL": "BOOLEAN",
        "STRING": "VARCHAR",
        "TEXT": "VARCHAR",
    }

    return aliases.get(normalized, normalized)


def is_numeric(data_type: str) -> bool:
    normalized = normalize_type(data_type)

    return (
        normalized in NUMERIC_TYPES
        or normalized.startswith("DECIMAL(")
        or normalized.startswith("NUMERIC(")
    )


def is_date(data_type: str) -> bool:
    return normalize_type(data_type) in DATE_TYPES


def is_text(data_type: str) -> bool:
    normalized = normalize_type(data_type)

    return (
        normalized in TEXT_TYPES
        or normalized.startswith("VARCHAR(")
        or normalized.startswith("CHAR(")
    )


def is_boolean(data_type: str) -> bool:
    return normalize_type(data_type) in BOOLEAN_TYPES


# --------------------------------------------------
# Main validator
# --------------------------------------------------

def validate_registry(
    registry: SemanticRegistry,
    actual_schema: dict,
) -> SemanticValidationReport:

    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    validated_columns: list[str] = []
    validated_metrics: list[str] = []

    def add_error(code: str, message: str, target: str):
        errors.append(
            ValidationIssue(
                code=code,
                message=message,
                severity="error",
                target=target,
            )
        )

    def add_warning(code: str, message: str, target: str):
        warnings.append(
            ValidationIssue(
                code=code,
                message=message,
                severity="warning",
                target=target,
            )
        )

    # --------------------------------------------------
    # 1. Validate actual schema structure
    # --------------------------------------------------

    if not isinstance(actual_schema, dict):
        raise ValueError("actual_schema must be a dictionary.")

    required_fields = {
        "dataset_id",
        "table_name",
        "working_version",
        "columns",
    }

    missing_fields = required_fields - actual_schema.keys()

    if missing_fields:
        raise ValueError(
            f"Actual schema is missing fields: "
            f"{sorted(missing_fields)}"
        )

    actual_columns = actual_schema["columns"]

    if not isinstance(actual_columns, list):
        raise ValueError(
            "Actual schema columns must be a list."
        )

    actual_column_types = {}

    for column in actual_columns:
        if not isinstance(column, dict):
            raise ValueError(
                "Each actual schema column must be a dictionary."
            )

        if "name" not in column or "data_type" not in column:
            raise ValueError(
                "Each actual schema column needs name and data_type."
            )

        name = column["name"]

        if name in actual_column_types:
            raise ValueError(
                f"Duplicate actual schema column: {name}"
            )

        actual_column_types[name] = column["data_type"]

    # --------------------------------------------------
    # 2. Dataset identity validation
    # --------------------------------------------------

    identity = registry.identity

    if identity.dataset_id != actual_schema["dataset_id"]:
        add_error(
            "DATASET_ID_MISMATCH",
            "Registry dataset ID does not match the actual dataset.",
            "identity.dataset_id",
        )

    if identity.table_name != actual_schema["table_name"]:
        add_error(
            "TABLE_NAME_MISMATCH",
            "Registry table name does not match the actual table.",
            "identity.table_name",
        )

    if identity.working_version != actual_schema["working_version"]:
        add_error(
            "WORKING_VERSION_MISMATCH",
            "Registry was created for a different working version.",
            "identity.working_version",
        )

    actual_fingerprint = actual_schema.get("schema_fingerprint")

    if actual_fingerprint is not None:
        if identity.schema_fingerprint != actual_fingerprint:
            add_error(
                "SCHEMA_FINGERPRINT_MISMATCH",
                "Registry schema fingerprint does not match the actual schema.",
                "identity.schema_fingerprint",
            )

    # --------------------------------------------------
    # 3. Column validation
    # --------------------------------------------------

    semantic_columns = {
        column.name: column
        for column in registry.columns
    }

    for column in registry.columns:

        target = f"column:{column.name}"

        if column.name not in actual_column_types:
            add_error(
                "COLUMN_NOT_FOUND",
                f"Column '{column.name}' does not exist in the actual dataset.",
                target,
            )
            continue

        actual_type = actual_column_types[column.name]

        declared_type = normalize_type(column.data_type)
        actual_type_normalized = normalize_type(actual_type)

        if declared_type != actual_type_normalized:
            add_error(
                "COLUMN_TYPE_MISMATCH",
                (
                    f"Declared type '{column.data_type}' does not "
                    f"match actual type '{actual_type}'."
                ),
                target,
            )
            continue

        # Role compatibility
        role = column.role

        if role == SemanticRole.DATE:
            compatible = is_date(actual_type)

        elif role == SemanticRole.MEASURE:
            compatible = is_numeric(actual_type)

        elif role == SemanticRole.TEXT:
            compatible = is_text(actual_type)

        elif role in (
            SemanticRole.DIMENSION,
            SemanticRole.ID,
        ):
            compatible = (
                is_numeric(actual_type)
                or is_date(actual_type)
                or is_text(actual_type)
                or is_boolean(actual_type)
            )

        else:
            compatible = False

        if not compatible:
            add_error(
                "ROLE_TYPE_INCOMPATIBLE",
                (
                    f"Role '{role}' is incompatible with "
                    f"data type '{actual_type}'."
                ),
                target,
            )
            continue

        validated_columns.append(column.name)

        # Additivity warning
        if (
            column.additivity is not None
            and column.additivity == "semi_additive"
        ):
            add_warning(
                "SEMI_ADDITIVE_MEASURE",
                (
                    "This measure requires context-aware aggregation. "
                    "Summation across time may be invalid."
                ),
                target,
            )

    # --------------------------------------------------
    # 4. Metric validation helpers
    # --------------------------------------------------

    def get_measure_column(
        column_name: str,
        metric_name: str,
    ):
        column = semantic_columns.get(column_name)

        if column is None:
            add_error(
                "METRIC_COLUMN_NOT_FOUND",
                (
                    f"Metric '{metric_name}' references "
                    f"unknown column '{column_name}'."
                ),
                f"metric:{metric_name}",
            )
            return None

        if column.role != SemanticRole.MEASURE:
            add_error(
                "METRIC_COLUMN_NOT_MEASURE",
                (
                    f"Column '{column_name}' must have "
                    f"the measure role."
                ),
                f"metric:{metric_name}",
            )
            return None

        if column_name not in validated_columns:
            add_error(
                "METRIC_COLUMN_INVALID",
                (
                    f"Column '{column_name}' did not pass "
                    f"column validation."
                ),
                f"metric:{metric_name}",
            )
            return None

        return column

    def validate_aggregation(column, aggregation, metric_name):

        target = f"metric:{metric_name}"

        if (
            aggregation == "sum"
            and column.additivity == "non_additive"
        ):
            add_error(
                "NON_ADDITIVE_SUM",
                f"SUM is not permitted for non-additive measure '{column.name}'.",
                target,
            )
            return

        if (
            column.allowed_aggregations
            and aggregation not in column.allowed_aggregations
        ):
            add_error(
                "AGGREGATION_NOT_ALLOWED",
                f"Aggregation '{aggregation}' is not allowed for column '{column.name}'.",
                target,
            )
            return

        if (
            aggregation == "sum"
            and column.additivity == "semi_additive"
        ):
            add_warning(
                "SEMI_ADDITIVE_SUM",
                f"SUM on '{column.name}' requires context-aware restrictions.",
                target,
            )
    # --------------------------------------------------
    # 5. Metric validation
    # --------------------------------------------------

    for metric in registry.metrics:

        target = f"metric:{metric.name}"
        metric_valid = True

        if isinstance(metric, AggregateMetric):

            column = get_measure_column(
                metric.column,
                metric.name,
            )

            if column is None:
                metric_valid = False
            else:
                validate_aggregation(
                    column,
                    metric.agg,
                    metric.name,
                )

                # Check whether validation added an error
                # specifically for this metric.
                if any(
                    issue.target == target
                    and issue.severity == "error"
                    for issue in errors
                ):
                    metric_valid = False

        elif isinstance(metric, CountDistinctMetric):

            if metric.column not in actual_column_types:
                add_error(
                    "METRIC_COLUMN_NOT_FOUND",
                    (
                        f"Count-distinct metric references "
                        f"unknown column '{metric.column}'."
                    ),
                    target,
                )
                metric_valid = False

            elif metric.column not in validated_columns:
                add_error(
                    "METRIC_COLUMN_INVALID",
                    (
                        f"Column '{metric.column}' did not pass "
                        f"column validation."
                    ),
                    target,
                )
                metric_valid = False

        elif isinstance(metric, RatioMetric):

            for term_name, term in (
                ("numerator", metric.numerator),
                ("denominator", metric.denominator),
            ):
                column = get_measure_column(
                    term.column,
                    metric.name,
                )

                if column is None:
                    metric_valid = False

                else:
                    validate_aggregation(
                        column,
                        term.agg,
                        metric.name,
                    )

                    if any(
                        issue.target == target
                        and issue.severity == "error"
                        for issue in errors
                    ):
                        metric_valid = False

        elif isinstance(metric, WeightedAverageMetric):

            value_column = get_measure_column(
                metric.value,
                metric.name,
            )

            weight_column = get_measure_column(
                metric.weight,
                metric.name,
            )

            if value_column is None or weight_column is None:
                metric_valid = False

        if metric_valid:
            validated_metrics.append(metric.name)

    # --------------------------------------------------
    # 6. Synonym conflict detection
    # --------------------------------------------------

    synonym_owners: dict[str, set[str]] = {}

    for column in registry.columns:

        target = f"column:{column.name}"

        words = [
            column.business_name,
            *[synonym.word for synonym in column.synonyms],
        ]

        for word in words:
            normalized = " ".join(word.casefold().split())

            if normalized:
                synonym_owners.setdefault(
                    normalized, set()
                ).add(target)

    for metric in registry.metrics:

        target = f"metric:{metric.name}"

        words = [
            metric.name,
            metric.label,
            *[synonym.word for synonym in metric.synonyms],
        ]

        for word in words:
            normalized = " ".join(word.casefold().split())

            if normalized:
                synonym_owners.setdefault(
                    normalized, set()
                ).add(target)

    for synonym, owners in synonym_owners.items():

        if len(owners) > 1:
            add_warning(
                "AMBIGUOUS_SYNONYM",
                (
                    f"Term '{synonym}' is associated with "
                    f"multiple semantic targets: "
                    f"{sorted(owners)}."
                ),
                f"synonym:{synonym}",
            )

    # --------------------------------------------------
    # 7. Final report
    # --------------------------------------------------

    return SemanticValidationReport(
        is_valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        validated_columns=validated_columns,
        validated_metrics=validated_metrics,
    )
