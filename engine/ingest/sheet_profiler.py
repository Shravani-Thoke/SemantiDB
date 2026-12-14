
from pathlib import Path
from collections import Counter
from openpyxl import load_workbook

from datetime import date, datetime
from dateutil.parser import parse

from engine.ingest.models import SheetProfile


MAX_SCAN_ROWS = 1000
MAX_SCAN_COLUMNS = 50
MAX_HEADER_CANDIDATES = 50


def is_date(value):
    return isinstance(value, (date, datetime))


def infer_type(values):
    values = [
        value for value in values
        if value is not None and str(value).strip() != ""
    ]

    if not values:
        return "empty"

    types = []

    for value in values:
        if isinstance(value, bool):
            types.append("boolean")

        elif isinstance(value, (int, float)):
            types.append("numeric")

        elif isinstance(value, (date, datetime)):
            types.append("date")

        elif isinstance(value, str):
            try:
                parse(value.strip(), fuzzy=False)
                types.append("date")
            except (ValueError, OverflowError, TypeError):
                types.append("text")

        else:
            types.append("text")

    return Counter(types).most_common(1)[0][0]

def is_populated(value):
    return value is not None and str(value).strip() != ""


def clean_header(value, index):
    if not is_populated(value):
        return f"Column_{index + 1}"

    return str(value).strip()


def make_unique_headers(values, indexes):
    """Generate unique column names."""
    names = []
    seen = {}

    for index, value in zip(indexes, values):
        name = clean_header(value, index)

        seen[name] = seen.get(name, 0) + 1

        if seen[name] > 1:
            name = f"{name}_{seen[name]}"

        names.append(name)

    return names


def header_candidate_score(rows, row_index):
    """
    Score a possible header row using:
    - Number of populated cells
    - Text-like values
    - Unique values
    - Data consistency in following rows
    """
    header = rows[row_index]

    populated = [
        value for value in header
        if is_populated(value)
    ]

    if len(populated) < 2:
        return 0.0

    text_count = sum(
        isinstance(value, str)
        for value in populated
    )

    unique_count = len({
        str(value).strip().lower()
        for value in populated
    })

    uniqueness = unique_count / len(populated)
    text_ratio = text_count / len(populated)

    next_rows = rows[row_index + 1:row_index + 6]

    consistent_rows = 0

    for row in next_rows:
        populated_count = sum(is_populated(v) for v in row)

        if populated_count >= 2:
            consistent_rows += 1

    consistency = consistent_rows / max(len(next_rows), 1)

    score = (
        text_ratio * 35
        + uniqueness * 30
        + min(len(populated) / 5, 1) * 20
        + consistency * 15
    )

    return round(score, 2)


def detect_header(rows):
    """Find the most likely header row."""
    candidates = []

    for index, row in enumerate(rows[:MAX_HEADER_CANDIDATES]):
        score = header_candidate_score(rows, index)

        if score > 0:
            candidates.append((score, index))

    if not candidates:
        return None, 0.0

    best_score, best_index = max(
        candidates,
        key=lambda item: item[0]
    )

    return best_index, round(best_score / 100, 2)


def classify_structure(
    data_rows,
    column_names,
    column_types
):
    """Classify the overall sheet structure."""

    if not data_rows:
        return "unknown"

    non_empty_rows = [
        row for row in data_rows
        if any(is_populated(value) for value in row)
    ]

    if not non_empty_rows:
        return "unknown"

    row_widths = [
        sum(is_populated(value) for value in row)
        for row in non_empty_rows
    ]

    average_width = sum(row_widths) / len(row_widths)

    consistency = sum(
        1 for width in row_widths
        if width >= max(2, average_width * 0.5)
    ) / len(row_widths)

    numeric_columns = sum(
        1 for value in column_types.values()
        if value == "numeric"
    )

    date_columns = sum(
        1 for value in column_types.values()
        if value == "date"
    )

    text_columns = sum(
        1 for value in column_types.values()
        if value == "text"
    )

    if consistency < 0.5:
        return "descriptive_content"

    if len(non_empty_rows) <= 10 and len(column_names) <= 3:
        if numeric_columns >= 1 and text_columns >= 1:
            return "summary_table"

    if len(non_empty_rows) >= 2 and (
        numeric_columns >= 1 or date_columns >= 1
    ):
        return "transaction_table"

    if text_columns > 0 and numeric_columns == 0 and date_columns == 0:
        return "descriptive_content"

    return "unknown"


def profile_workbook(file_path: str):
    """Profile all worksheets in an Excel workbook."""

    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    if path.suffix.lower() not in [".xlsx", ".xlsm"]:
        raise ValueError("Only .xlsx and .xlsm files are supported")

    workbook = load_workbook(
        path,
        read_only=True,
        data_only=True
    )

    profiles = []

    try:
        for worksheet in workbook.worksheets:

            rows = [
                list(row)
                for row in worksheet.iter_rows(
                    max_row=MAX_SCAN_ROWS,
                    max_col=MAX_SCAN_COLUMNS,
                    values_only=True
                )
            ]

            rows = [
                row[:MAX_SCAN_COLUMNS]
                for row in rows
            ]

            populated_rows = [
                row for row in rows
                if any(is_populated(value) for value in row)
            ]

            if not populated_rows:
                profiles.append(
                    SheetProfile(
                        sheet_name=worksheet.title,
                        is_empty=True,
                        warnings=["Worksheet is empty"]
                    )
                )
                continue

            header_index, header_confidence = detect_header(rows)

            if header_index is None:
                profiles.append(
                    SheetProfile(
                        sheet_name=worksheet.title,
                        total_rows=len(populated_rows),
                        is_empty=False,
                        structure_type="descriptive_content",
                        warnings=["No reliable header row detected"]
                    )
                )
                continue

            header_values = rows[header_index]

            column_indexes = [
                index
                for index in range(len(header_values))
                if is_populated(header_values[index])
            ]

            column_names = make_unique_headers(
                [header_values[index] for index in column_indexes],
                column_indexes
            )

            warnings = []

            if len(set(
                str(header_values[index]).strip().lower()
                for index in column_indexes
                if is_populated(header_values[index])
            )) < len(column_indexes):
                warnings.append("Duplicate column headers detected")

            raw_data_rows = rows[header_index + 1:]

            # Ignore completely blank rows.
            data_rows = [
                row for row in raw_data_rows
                if any(is_populated(value) for value in row)
            ]

            if not data_rows:
                warnings.append("No data rows found below the header")

            column_values = {}

            for index, name in zip(column_indexes, column_names):
                column_values[name] = [
                    row[index] if index < len(row) else None
                    for row in data_rows
                ]

            column_types = {
                name: infer_type(values)
                for name, values in column_values.items()
            }

            analytical_columns = [
                name
                for name, data_type in column_types.items()
                if data_type in ("numeric", "date")
            ]

            preview = []

            for row in data_rows[:5]:
                preview.append({
                    name: row[index] if index < len(row) else None
                    for index, name in zip(column_indexes, column_names)
                })

            non_empty_columns = sum(
                1 for index in column_indexes
                if any(
                    index < len(row) and is_populated(row[index])
                    for row in data_rows
                )
            )

            total_cells = len(data_rows) * len(column_indexes)

            non_empty_cells = sum(
                1
                for row in data_rows
                for index in column_indexes
                if index < len(row) and is_populated(row[index])
            )

            density = (
                non_empty_cells / total_cells
                if total_cells else 0.0
            )

            structure_type = classify_structure(
                data_rows,
                column_names,
                column_types
            )

            profiles.append(
                SheetProfile(
                    sheet_name=worksheet.title,
                    total_rows=len(populated_rows),
                    total_columns=len(column_indexes),
                    non_empty_rows=len(populated_rows),
                    non_empty_columns=non_empty_columns,
                    data_density=round(density, 3),
                    header_row=header_index + 1,
                    header_confidence=header_confidence,
                    column_names=column_names,
                    column_types=column_types,
                    data_row_count=len(data_rows),
                    analytical_columns=analytical_columns,
                    structure_type=structure_type,
                    preview=preview,
                    warnings=warnings,
                    is_empty=False
                )
            )

    finally:
        workbook.close()

    return profiles
