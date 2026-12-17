
from pathlib import Path
from collections import Counter
from openpyxl import load_workbook

from datetime import date, datetime
from dateutil.parser import parse

from engine.ingest.models import SheetProfile
from engine.ingest.excel_metadata import read_merged_ranges
from engine.ingest.context_detector import discover_context_candidates

from engine.ingest.table_detector import (
    discover_header_candidates,
    detect_table_region,
)

from engine.llm.classifier import classify_candidates
from engine.ingest.models import (
    SheetProfile,
    TableCandidateProfile,
    TableRegionProfile,
)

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

def build_table_region_profile(rows, region, candidate_profiles):
    """Build data-quality metadata for one detected table region."""

    # Match the exact header candidate, including its columns.
    candidate = next(
        (
            item for item in candidate_profiles
            if item.header_row == region.header_row
            and item.column_indexes == region.column_indexes
        ),
        None,
    )

    header_values = rows[region.header_row - 1]

    column_names = make_unique_headers(
        [
            header_values[index]
            if index < len(header_values) else None
            for index in region.column_indexes
        ],
        region.column_indexes,
    )

    # The detector stores excluded Excel row numbers as 1-based values.
    excluded_row_numbers = {
        item["row"]
        for item in region.excluded_rows
        if "row" in item
    }

    data_rows = []

    if (
        region.first_data_row is not None
        and region.last_data_row is not None
    ):
        for excel_row in range(
            region.first_data_row,
            region.last_data_row + 1,
        ):
            if excel_row in excluded_row_numbers:
                continue

            data_rows.append(rows[excel_row - 1])

    column_types = {}

    for index, name in zip(region.column_indexes, column_names):
        values = [
            row[index] if index < len(row) else None
            for row in data_rows
        ]
        column_types[name] = infer_type(values)

    total_cells = len(data_rows) * len(region.column_indexes)

    non_empty_cells = sum(
        1
        for row in data_rows
        for index in region.column_indexes
        if index < len(row) and is_populated(row[index])
    )

    data_density = (
        non_empty_cells / total_cells
        if total_cells else 0.0
    )

    return TableRegionProfile(
        header_row=region.header_row,
        first_data_row=region.first_data_row,
        last_data_row=region.last_data_row,
        column_indexes=region.column_indexes,
        column_names=column_names,
        column_types=column_types,
        data_row_count=len(data_rows),
        data_density=round(data_density, 3),
        header_confidence=(
            round(candidate.score / 100, 2)
            if candidate else 0.0
        ),
        excluded_rows=region.excluded_rows,
        warnings=region.warnings,
    )

def detect_and_classify_tables(rows):
    """
    Discover all header candidates, classify them with Ollama,
    and construct regions only from validated table headers.

    Original candidates are retained even if classification fails.
    """

    candidates = discover_header_candidates(rows)

    if not candidates:
        return [], [], "success", None

    result = classify_candidates(rows, candidates)

    candidate_profiles = []

    for index, candidate in enumerate(candidates):
        candidate_id = f"candidate_{index + 1}"
        classification = result["classifications"].get(candidate_id)

        candidate_profiles.append(
            TableCandidateProfile(
                candidate_id=candidate_id,
                header_row=candidate["header_row"],
                column_indexes=candidate["column_indexes"],
                score=candidate["score"],
                classification=(
                    classification.classification
                    if classification else None
                ),
                confidence=(
                    classification.confidence
                    if classification else None
                ),
                reason=(
                    classification.reason
                    if classification else None
                ),
            )
        )

    if not result["success"]:
        return (
            candidate_profiles,
            [],
            "unavailable",
            result["warning"],
        )

    confirmed = [
        candidate
        for candidate in candidate_profiles
        if candidate.classification == "table_header"
    ]

    confirmed.sort(
        key=lambda item: (
            item.header_row,
            item.column_indexes[0],
        )
    )

    regions = []

    for candidate in confirmed:
        next_header = None
        current_columns = set(candidate.column_indexes)

        for other in confirmed:
            if other.header_row <= candidate.header_row:
                continue

            if current_columns.intersection(other.column_indexes):
                if next_header is None or other.header_row < next_header:
                    next_header = other.header_row

        region = detect_table_region(
            rows=rows,
            header_row=candidate.header_row,
            column_indexes=candidate.column_indexes,
            stop_before_row=next_header,
        )

        regions.append(
            build_table_region_profile(
                rows=rows,
                region=region,
                candidate_profiles=candidate_profiles,
            )
        )

    return candidate_profiles, regions, "success", None

def profile_workbook(file_path: str):
    """Profile all worksheets in an Excel workbook."""

    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    if path.suffix.lower() not in [".xlsx", ".xlsm"]:
        raise ValueError("Only .xlsx and .xlsm files are supported")

    workbook_merged_ranges = read_merged_ranges(str(path))

    workbook = load_workbook(
        path,
        read_only=True,
        data_only=True
    )

    profiles = []

    try:
        for worksheet in workbook.worksheets:

            merged_ranges = workbook_merged_ranges.get(worksheet.title, [])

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
            context_candidates = discover_context_candidates(
                rows,
                merged_ranges
            )
            (
                table_candidates,
                table_regions,
                table_detection_status,
                table_warning,
            ) = detect_and_classify_tables(rows)

            populated_rows = [
                row for row in rows
                if any(is_populated(value) for value in row)
            ]

            if not populated_rows:
                profiles.append(
                    SheetProfile(
                        sheet_name=worksheet.title,
                        is_empty=True,
                        warnings=["Worksheet is empty"],
                        table_candidates=table_candidates,
                        table_regions=table_regions,
                        table_detection_status=table_detection_status,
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
                        warnings=[
                        "No reliable header row detected",
                        *([table_warning] if table_warning else []),
                    ],
                        context_candidates=context_candidates,
                        table_candidates=table_candidates,
                        table_regions=table_regions,
                        table_detection_status=table_detection_status,
                        table_warning=table_warning,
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
                    is_empty=False,
                    context_candidates=context_candidates,
                    table_candidates=table_candidates,
                    table_regions=table_regions,
                    table_detection_status=table_detection_status,
                    )
            )

    finally:
        workbook.close()

    return profiles
