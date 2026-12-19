
import math
from collections import defaultdict

from engine.ingest.sheet_profiler import infer_type


def is_missing(value):
    """Check whether a value represents missing data."""
    if value is None:
        return True

    if isinstance(value, str):
        return value.strip() == ""

    if isinstance(value, float):
        return math.isnan(value)

    return False


def detect_data_quality(columns, rows, source_row_numbers=None):
    """
    Detect missing values, duplicate rows and inconsistent types.

    Row indexes are 1-based positions within the selected table.
    Source row numbers refer to the original CSV or Excel file.

    The input data is never modified.
    """

    has_source_row_numbers = source_row_numbers is not None

    if source_row_numbers is None:
        source_row_numbers = list(range(1, len(rows) + 1))
    if len(source_row_numbers) != len(rows):
        raise ValueError(
            "source_row_numbers must contain one entry per data row."
        )

    missing_values = {}
    inconsistent_values = {}
    duplicate_groups = defaultdict(list)

    # 1. Detect missing values.
    for column in columns:
        missing_indexes = []
        missing_source_rows = []

        for row_index, (row, source_row) in enumerate(
            zip(rows, source_row_numbers),
            start=1,
        ):
            if is_missing(row.get(column)):
                missing_indexes.append(row_index)
                missing_source_rows.append(source_row)

        if missing_indexes:
            missing_values[column] = {
                "count": len(missing_indexes),
                "row_indexes": missing_indexes,
                "source_row_numbers": missing_source_rows,
            }

    # 2. Detect exact duplicate rows.
    for row_index, (row, source_row) in enumerate(
        zip(rows, source_row_numbers),
        start=1,
    ):
        row_key = tuple(
            repr(row.get(column))
            for column in columns
        )

        duplicate_groups[row_key].append({
            "row_index": row_index,
            "source_row": source_row,
        })

    duplicate_rows = []
    duplicate_source_rows = []

    for group in duplicate_groups.values():
        if len(group) > 1:
            duplicate_rows.append([
                item["row_index"] for item in group
            ])
            duplicate_source_rows.append([
                item["source_row"] for item in group
            ])

    # 3. Detect inconsistent column values.
    for column in columns:
        values = [
            row.get(column)
            for row in rows
            if not is_missing(row.get(column))
        ]

        expected_type = infer_type(values)

        if expected_type == "empty":
            continue

        conflicting_values = []

        for row_index, (row, source_row) in enumerate(
            zip(rows, source_row_numbers),
            start=1,
        ):
            value = row.get(column)

            if is_missing(value):
                continue

            actual_type = infer_type([value])

            if actual_type != expected_type:
                issue = {
                    "row_index": row_index,
                    "value": value,
                }

                if has_source_row_numbers:
                    issue["source_row"] = source_row

                conflicting_values.append(issue)

        if conflicting_values:
            inconsistent_values[column] = {
                "expected_type": expected_type,
                "values": conflicting_values,
            }

    return {
        "missing_values": missing_values,
        "duplicate_rows": {
            "count": len(duplicate_rows),
            "row_indexes": duplicate_rows,
            "source_row_numbers": duplicate_source_rows,
        },
        "inconsistent_values": inconsistent_values,
    }
