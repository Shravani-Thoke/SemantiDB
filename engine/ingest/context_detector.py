
from openpyxl.utils.cell import range_boundaries


def discover_context_candidates(rows, merged_ranges=None):
    """
    Discover possible title and description rows in a worksheet.

    This function does not classify content.
    It preserves the original Excel row and column coordinates.

    Args:
        rows: Worksheet values as a list of rows.
        merged_ranges: Merged cell ranges, e.g. ["A1:D1", "A5:B5"].

    Returns:
        A list of contextual candidate dictionaries.
    """

    merged_ranges = merged_ranges or []

    # Map merged ranges to their starting Excel row.
    merged_by_row = {}

    for cell_range in merged_ranges:
        min_col, min_row, max_col, max_row = range_boundaries(
            cell_range
        )

        merged_by_row.setdefault(min_row, []).append({
            "range": cell_range,
            "start_column": min_col,
            "end_column": max_col,
        })

    candidates = []

    for row_index, row in enumerate(rows):
        excel_row = row_index + 1

        populated_cells = [
            (column_index + 1, value)
            for column_index, value in enumerate(row)
            if value is not None and str(value).strip()
        ]

        if not populated_cells:
            continue

        # Context candidates are rows containing a single populated
        # text cell, or rows anchored by a merged range.
        row_merges = merged_by_row.get(excel_row, [])

        has_single_text_cell = (
            len(populated_cells) == 1
            and isinstance(populated_cells[0][1], str)
        )

        has_merged_text = any(
            isinstance(value, str)
            for _, value in populated_cells
        ) and bool(row_merges)

        if not (has_single_text_cell or has_merged_text):
            continue

        candidates.append({
            "row": excel_row,
            "column_indexes": [
                column_index - 1
                for column_index, _ in populated_cells
            ],
            "values": [
                value for _, value in populated_cells
            ],
            "merged_ranges": [
                item["range"] for item in row_merges
            ],
        })

    return candidates
