from __future__ import annotations
from datetime import date, datetime

from typing import Any
from decimal import Decimal
from engine.semantic.models import StructuralEvidence


NUMERIC_TYPES = {
    "TINYINT", "SMALLINT", "INTEGER", "BIGINT",
    "UTINYINT", "USMALLINT", "UINTEGER", "UBIGINT",
    "HUGEINT", "UHUGEINT", "FLOAT", "REAL", "DOUBLE",
    "DECIMAL",
}

TEXT_TYPES = {"VARCHAR", "CHAR", "BPCHAR", "TEXT"}


def _quote_identifier(identifier: str) -> str:
    """Safely quote a DuckDB identifier."""
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("Invalid SQL identifier.")

    return '"' + identifier.replace('"', '""') + '"'


def _is_numeric(data_type: str) -> bool:
    normalized = data_type.upper().strip()
    return (
        normalized in NUMERIC_TYPES
        or normalized.startswith("DECIMAL(")
    )


def _is_text(data_type: str) -> bool:
    normalized = data_type.upper().strip()
    return normalized in TEXT_TYPES or normalized.startswith(
        ("VARCHAR(", "CHAR(", "BPCHAR(")
    )

def _normalize_range_value(value: Any) -> int | float | str | None:
    """Convert DuckDB range values into supported evidence values."""

    if value is None:
        return None

    if isinstance(value, Decimal):
        return float(value)

    if isinstance(value, (date, datetime)):
        return value.isoformat()

    if isinstance(value, (bytes, bytearray, memoryview)):
        return None

    if isinstance(value, bool):
        return str(value).lower()

    if isinstance(value, (int, float, str)):
        return value

    # Handles values such as datetime.time and timedelta.
    return str(value)


def _build_column_query(
    table_name: str,
    column_name: str,
    data_type: str,
) -> str:
    table = _quote_identifier(table_name)
    column = _quote_identifier(column_name)

    expressions = [
        "COUNT(*) AS row_count",
        f"COUNT({column}) AS non_null_count",
        f"COUNT(DISTINCT {column}) AS n_unique",
        f"MIN({column}) AS minimum",
        f"MAX({column}) AS maximum",
    ]

    if _is_numeric(data_type):
        expressions.extend([
            (
                f"BOOL_AND({column} = TRUNC({column})) "
                f"FILTER (WHERE {column} IS NOT NULL) "
                f"AS integer_valued"
            ),
            (
                f"AVG(CASE WHEN {column} < 0 "
                f"THEN 1.0 ELSE 0.0 END) "
                f"FILTER (WHERE {column} IS NOT NULL) "
                f"AS share_negative"
            ),
        ])

        # A sequential score is meaningful for integer-valued data.
        # Measures integer range density, not sequential row ordering.
        expressions.append(
            f"""
            CASE
                WHEN COUNT(DISTINCT {column}) = 0 THEN NULL
                WHEN COUNT(*) FILTER (
                    WHERE {column} IS NOT NULL
                    AND {column} != TRUNC({column})
                ) > 0 THEN NULL
                WHEN MAX({column}) - MIN({column}) + 1 <= 0
                    THEN NULL
                ELSE
                    COUNT(DISTINCT {column}) * 1.0
                    / (MAX({column}) - MIN({column}) + 1)
            END AS sequential
            """
        )

    elif _is_text(data_type):
        expressions.extend([
            f"AVG(LENGTH({column})) AS average_text_length",
            (
                f"AVG(CASE "
                f"WHEN REGEXP_REPLACE("
                f"{column}, '[[:space:]]', '', 'g') = '' THEN 0 "
                f"ELSE ARRAY_LENGTH("
                f"REGEXP_SPLIT_TO_ARRAY("
                f"TRIM(REGEXP_REPLACE("
                f"{column}, '^[[:space:]]+|[[:space:]]+$', '', 'g')), "
                f"'[[:space:]]+')) "
                f"END) AS average_word_count"
            ),
            (
                f"BOOL_OR(REGEXP_MATCHES({column}, '^0[0-9]+$')) "
                f"AS leading_zeros"
            ),
        ])

    return (
        "SELECT "
        + ", ".join(expressions)
        + f" FROM {table}"
    )


def profile_table(
    storage_manager: Any,
    table_name: str,
) -> dict:
    """
    Generate deterministic structural evidence for every
    column in an already-loaded DuckDB analytical table.

    Does not retrieve or retain raw cell values.
    """
    table_info = storage_manager.get_table_info(table_name)

    columns = table_info["columns"]
    column_types = table_info["column_types"]
    total_rows = table_info["row_count"]

    if not isinstance(columns, list):
        raise ValueError("Invalid column metadata.")

    if not isinstance(column_types, dict):
        raise ValueError("Invalid column type metadata.")

    if len(columns) != len(set(columns)):
        raise ValueError("Duplicate columns in table metadata.")

    if set(columns) != set(column_types):
        raise ValueError("Column names and types do not match.")

    column_evidence = {}

    for column_name in columns:
        data_type = column_types[column_name]

        sql = _build_column_query(
            table_name,
            column_name,
            data_type,
        )

        results = storage_manager.query_read_only(sql)

        if len(results) != 1:
            raise ValueError(
                f"Could not profile column: {column_name}"
            )

        stats = results[0]

        row_count = int(stats["row_count"])
        non_null_count = int(stats["non_null_count"])
        n_unique = int(stats["n_unique"])

        if row_count != total_rows:
            raise ValueError(
                "Profiler row count does not match table metadata."
            )

        unique_ratio = (
            n_unique / non_null_count
            if non_null_count else 0.0
        )

        missing_ratio = (
            (row_count - non_null_count) / row_count
            if row_count else 0.0
        )

        minimum = _normalize_range_value(stats["minimum"])
        maximum = _normalize_range_value(stats["maximum"])

        evidence_data = {
            "row_count": row_count,
            "non_null_count": non_null_count,
            "n_unique": n_unique,
            "unique_ratio": unique_ratio,
            "missing_ratio": missing_ratio,
            "minimum": minimum,
            "maximum": maximum,
        }

        for optional_field in (
            "integer_valued",
            "sequential",
            "share_negative",
            "average_text_length",
            "average_word_count",
            "leading_zeros",
        ):
            if optional_field in stats:
                value = stats[optional_field]

                if optional_field == "integer_valued":
                    evidence_data[optional_field] = (
                        None if value is None else bool(value)
                    )
                elif optional_field == "leading_zeros":
                    evidence_data[optional_field] = (
                        None if value is None else bool(value)
                    )
                else:
                    evidence_data[optional_field] = (
                        None if value is None else float(value)
                    )

        evidence = StructuralEvidence(**evidence_data)

        column_evidence[column_name] = {
            "data_type": data_type,
            "evidence": evidence.model_dump(),
        }

    return {
        "table_name": table_info["table_name"],
        "dataset_id": table_info["dataset_id"],
        "working_version": table_info["working_version"],
        "row_count": total_rows,
        "columns": column_evidence,
    }
