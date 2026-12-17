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

def get_column_groups(row):
    """
    Find groups of populated columns separated by blank columns.

    Useful for identifying side-by-side tables.
    """
    groups = []
    current_group = []

    for index, value in enumerate(row):
        if is_populated(value):
            current_group.append(index)
        elif current_group:
            groups.append(current_group)
            current_group = []

    if current_group:
        groups.append(current_group)

    return groups

def has_header_type_contrast(rows, row_index, columns):
    """
    Check whether a candidate row looks like a header
    rather than an ordinary data row.

    Returns False when there is insufficient data below it.
    """
    from engine.ingest.sheet_profiler import infer_type

    following_rows = rows[row_index + 1:row_index + 4]

    if len(following_rows) < 2:
        return False

    mismatches = 0
    comparable_columns = 0

    for column in columns:
        header_value = (
            rows[row_index][column]
            if column < len(rows[row_index])
            else None
        )

        data_values = [
            row[column] if column < len(row) else None
            for row in following_rows
        ]

        data_type = infer_type(data_values)

        if data_type == "empty":
            continue

        header_type = infer_type([header_value])

        comparable_columns += 1

        if header_type != data_type:
            mismatches += 1

    if comparable_columns < 2:
        return False

    return mismatches >= 1 and mismatches / comparable_columns >= 0.30

def has_header_labels(row, columns):
    """
    Reject rows that contain actual data values
    instead of column labels.
    """
    from engine.ingest.sheet_profiler import infer_type

    populated_values = [
        row[column]
        for column in columns
        if column < len(row) and is_populated(row[column])
    ]

    if len(populated_values) < 2:
        return False

    text_labels = sum(
        infer_type([value]) == "text"
        for value in populated_values
    )

    text_ratio = text_labels / len(populated_values)

    return text_ratio >= 0.80

def discover_header_candidates(rows, minimum_score=60):
    """
    Discover possible table headers across a worksheet.

    Returns:
        List of dictionaries containing:
        - header_row: 1-based Excel row number
        - column_indexes: columns belonging to the candidate
        - score: header confidence score out of 100
    """
    from engine.ingest.sheet_profiler import header_candidate_score

    candidates = []

    for row_index, row in enumerate(rows):
        column_groups = get_column_groups(row)

        for columns in column_groups:
            if len(columns) < 2:
                continue

            # Project the worksheet onto this column group.
            projected_rows = [
                tuple(
                    current_row[column]
                    if column < len(current_row)
                    else None
                    for column in columns
                )
                for current_row in rows
            ]

            score = header_candidate_score(
                projected_rows,
                row_index
            )

            if (
                score >= minimum_score
                and has_header_labels(row, columns)
                and (
                    has_header_type_contrast(rows, row_index, columns)
                    or score >= 80
                )
            ):
                candidates.append({
                    "header_row": row_index + 1,
                    "column_indexes": columns,
                    "score": score
                })

    return candidates

def detect_table_region(
    rows: list[tuple],
    header_row: int,
    column_indexes: list[int] | None = None,
    stop_before_row: int | None = None,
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
    boundary_warning = None

    for index in range(header_index + 1, len(rows)):

        excel_row = index + 1

        # Stop before the next detected table header.
        if stop_before_row is not None and excel_row >= stop_before_row:
            boundary_warning = "Table stopped before the next detected header"
            break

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
                boundary_warning = "Table boundary inferred after consecutive blank rows"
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

    if boundary_warning:
        warnings.append(boundary_warning)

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

def detect_table_regions(rows: list[tuple]) -> list[TableRegion]:
    """
    Detect multiple table regions within one worksheet.

    Supports:
    - Vertically stacked tables
    - Side-by-side tables
    - Mixed layouts

    Returns all detected candidate regions.
    """

    candidates = discover_header_candidates(rows)

    # Sort candidates by header row and starting column.
    candidates.sort(
        key=lambda candidate: (
            candidate["header_row"],
            candidate["column_indexes"][0]
        )
    )

    regions = []

    for candidate in candidates:
        current_header = candidate["header_row"]
        current_columns = set(candidate["column_indexes"])

        # Find the next candidate below this header
        # that overlaps the current table's columns.
        next_header = None

        for other in candidates:
            if other["header_row"] <= current_header:
                continue

            other_columns = set(other["column_indexes"])

            if current_columns.intersection(other_columns):
                if (
                    next_header is None
                    or other["header_row"] < next_header
                ):
                    next_header = other["header_row"]

        region = detect_table_region(
            rows=rows,
            header_row=current_header,
            column_indexes=candidate["column_indexes"],
            stop_before_row=next_header
        )

        regions.append(region)

    return regions