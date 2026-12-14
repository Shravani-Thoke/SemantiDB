from dataclasses import dataclass, field
from typing import Any


@dataclass
class TableRegion:
    header_row: int
    first_data_row: int | None
    last_data_row: int | None
    column_indexes: list[int]
    excluded_rows: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


TOTAL_KEYWORDS = {
    "total",
    "grand total",
    "subtotal",
    "average",
    "avg",
    "overall total",
}


def is_populated(value):
    return value is not None and str(value).strip() != ""


def is_total_row(row):
    """Check whether a row appears to contain a total or summary."""
    values = [
        str(value).strip().lower()
        for value in row
        if is_populated(value)
    ]

    return any(
        value in TOTAL_KEYWORDS
        or value.startswith("grand total")
        or value.startswith("subtotal")
        for value in values
    )


def detect_table_region(
    rows: list[tuple],
    header_row: int,
    column_indexes: list[int] | None = None,
) -> TableRegion:
    """
    Detect the data region below a known header row.

    Row numbers in the returned object are 1-based, matching Excel row numbers.
    """

    header_index = header_row - 1

    if header_index < 0 or header_index >= len(rows):
        raise ValueError("Invalid header row")

    header_values = rows[header_index]

    if column_indexes is None:
        column_indexes = [
            index
            for index, value in enumerate(header_values)
            if is_populated(value)
        ]

    if not column_indexes:
        raise ValueError("No populated header columns found")

    excluded_rows = []
    warnings = []
    data_row_numbers = []

    blank_streak = 0
    stopped_at_boundary = False

    for index in range(header_index + 1, len(rows)):
        row = rows[index]

        selected_values = [
            row[column] if column < len(row) else None
            for column in column_indexes
        ]

        populated_count = sum(
            is_populated(value)
            for value in selected_values
        )

        excel_row = index + 1

        # Ignore completely blank rows, but record them.
        if populated_count == 0:
            blank_streak += 1

            excluded_rows.append({
                "row": excel_row,
                "reason": "blank_row"
            })

            # Two consecutive blank rows mark a possible
            # end of the current table.
            if blank_streak >= 2:
                stopped_at_boundary = True
                break

            continue

        blank_streak = 0

        # Detect total or summary rows.
        if is_total_row(row):
            excluded_rows.append({
                "row": excel_row,
                "reason": "possible_total_or_summary_row"
            })
            continue

        # Require at least half of the expected columns
        # to contain values.
        minimum_values = max(
            1,
            (len(column_indexes) + 1) // 2
        )

        if populated_count < minimum_values:
            excluded_rows.append({
                "row": excel_row,
                "reason": "insufficient_populated_columns"
            })
            continue

        data_row_numbers.append(excel_row)

    if stopped_at_boundary:
        warnings.append(
            "Table boundary inferred after consecutive blank rows"
        )

    if not data_row_numbers:
        warnings.append("No usable data rows detected")

    return TableRegion(
        header_row=header_row,
        first_data_row=(
            data_row_numbers[0] if data_row_numbers else None
        ),
        last_data_row=(
            data_row_numbers[-1] if data_row_numbers else None
        ),
        column_indexes=column_indexes,
        excluded_rows=excluded_rows,
        warnings=warnings
    )
