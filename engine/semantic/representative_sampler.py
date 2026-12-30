
from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any


DEFAULT_SAMPLE_SIZE = 5
MAX_SAMPLE_SIZE = 20

# Conservative defaults: these names may contain personal or confidential data.
SENSITIVE_NAME_TOKENS = {
    "name",
    "email",
    "phone",
    "mobile",
    "address",
    "dob",
    "birth",
    "ssn",
    "national_id",
    "passport",
    "account",
    "iban",
    "card",
    "password",
    "token",
    "secret",
    "ip",
}


def _quote_identifier(value: str) -> str:
    """Quote an identifier after validating its format."""
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z_][A-Za-z0-9_]*", value
    ):
        raise ValueError(f"Invalid SQL identifier: {value!r}")

    return f'"{value}"'


def _is_sensitive_column(column_name: str) -> bool:
    """Conservatively identify columns that should not be sampled by default."""
    tokens = {
        token.lower()
        for token in re.split(r"[^A-Za-z0-9]+", column_name)
        if token
    }

    return bool(tokens & SENSITIVE_NAME_TOKENS)


def _serialize_sample_value(value: Any) -> Any:
    """Convert DuckDB scalar values into JSON-friendly values."""
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, bytes):
        # Binary values should not be passed to the semantic LLM.
        return None

    return value


def sample_representative_values(
    storage_manager,
    table_name: str,
    columns: list[str] | None = None,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
    excluded_columns: set[str] | None = None,
) -> dict:
    """
    Retrieve bounded, deterministic, distinct sample values locally.

    Raw sample values are returned to the caller for temporary evidence
    assembly. This function does not persist them.
    """
    if (
        isinstance(sample_size, bool)
        or not isinstance(sample_size, int)
        or not 1 <= sample_size <= MAX_SAMPLE_SIZE
    ):
        raise ValueError(
            f"sample_size must be an integer between 1 and {MAX_SAMPLE_SIZE}"
        )

    table_identifier = _quote_identifier(table_name)

    # Use the existing storage metadata contract as the source of truth.
    table_info = storage_manager.get_table_info(table_name)

    available_columns = table_info["columns"]
    column_types = table_info["column_types"]

    if not isinstance(available_columns, list) or not isinstance(
        column_types, dict
    ):
        raise ValueError("Invalid table metadata returned by storage manager")

    if len(available_columns) != len(set(available_columns)):
        raise ValueError("Table metadata contains duplicate column names")

    selected_columns = (
        list(available_columns) if columns is None else list(columns)
    )

    if len(selected_columns) != len(set(selected_columns)):
        raise ValueError("Selected columns must be unique")

    unknown_columns = set(selected_columns) - set(available_columns)
    if unknown_columns:
        raise ValueError(
            f"Unknown columns requested: {sorted(unknown_columns)}"
        )

    excluded_columns = excluded_columns or set()

    unknown_exclusions = excluded_columns - set(available_columns)
    if unknown_exclusions:
        raise ValueError(
            f"Unknown excluded columns: {sorted(unknown_exclusions)}"
        )

    results = {}

    for column_name in selected_columns:
        if column_name in excluded_columns:
            results[column_name] = {
                "status": "excluded",
                "reason": "Explicitly excluded by caller",
                "sample_values": [],
                "sample_count": 0,
            }
            continue

        if _is_sensitive_column(column_name):
            results[column_name] = {
                "status": "excluded",
                "reason": "Sensitive column name detected",
                "sample_values": [],
                "sample_count": 0,
            }
            continue

        data_type = str(column_types[column_name]).upper()

        if "BLOB" in data_type or "BIT" in data_type:
            results[column_name] = {
                "status": "unsupported",
                "reason": "Binary column values are not sampled",
                "sample_values": [],
                "sample_count": 0,
            }
            continue

        column_identifier = _quote_identifier(column_name)

        sql = f"""
            SELECT sampled_value
            FROM (
                SELECT DISTINCT {column_identifier} AS sampled_value
                FROM {table_identifier}
                WHERE {column_identifier} IS NOT NULL
            ) AS distinct_values
            ORDER BY
                md5(CAST(sampled_value AS VARCHAR)),
                CAST(sampled_value AS VARCHAR)
            LIMIT {sample_size}
        """
        rows = storage_manager.query_read_only(sql)

        values = [
            _serialize_sample_value(row["sampled_value"])
            for row in rows
        ]

        # Do not expose binary values if encountered unexpectedly.
        values = [value for value in values if value is not None]

        results[column_name] = {
            "status": "sampled" if values else "empty",
            "reason": None if values else "No non-null values available",
            "sample_values": values,
            "sample_count": len(values),
        }

    return {
        "table_name": table_name,
        "dataset_id": table_info["dataset_id"],
        "working_version": table_info["working_version"],
        "sample_size_limit": sample_size,
        "columns": results,
    }
