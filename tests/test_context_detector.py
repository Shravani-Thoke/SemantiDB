
from engine.ingest.context_detector import (
    discover_context_candidates,
)


def test_basic_context_candidates():
    rows = [
        ("Monthly Sales Report", None, None, None),
        ("Sales performance for January 2026", None, None, None),
        (None, None, None, None),
        ("Date", "Product", "Revenue", None),
        ("2026-01-01", "Laptop", 55000, None),
        ("2026-01-02", "Mobile", 25000, None),
        ("Prepared by Finance Team", None, None, None),
    ]

    candidates = discover_context_candidates(
        rows,
        ["A1:D1"]
    )

    assert len(candidates) == 3
    assert candidates[0]["row"] == 1
    assert candidates[0]["merged_ranges"] == ["A1:D1"]
    assert candidates[1]["row"] == 2
    assert candidates[2]["row"] == 7


def test_multiple_text_cells_in_merged_row():
    rows = [
        ("Quarterly Report", "Q4 2026", None, None),
        ("Revenue", "Profit", "Region", None),
    ]

    candidates = discover_context_candidates(
        rows,
        ["A1:D1"]
    )

    assert len(candidates) == 1
    assert candidates[0]["row"] == 1
    assert candidates[0]["values"] == [
        "Quarterly Report",
        "Q4 2026"
    ]


def test_single_column_descriptive_content():
    rows = [
        ("Sales Overview",),
        ("This report contains monthly sales figures.",),
        ("Prepared by Finance Department.",),
    ]

    candidates = discover_context_candidates(rows)

    assert len(candidates) == 3


def test_blank_rows_between_content():
    rows = [
        ("Sales Report", None),
        (None, None),
        ("January 2026 Report", None),
        (None, None),
        ("Prepared by Finance", None),
    ]

    candidates = discover_context_candidates(rows)

    assert [item["row"] for item in candidates] == [
        1, 3, 5
    ]


def test_numeric_only_rows_are_ignored():
    rows = [
        (100, 200, 300),
        (400, 500, 600),
        ("Sales Report", None, None),
    ]

    candidates = discover_context_candidates(rows)

    assert len(candidates) == 1
    assert candidates[0]["row"] == 3


def test_table_header_remains_separate():
    rows = [
        ("Date", "Product", "Revenue"),
        ("2026-01-01", "Laptop", 55000),
        ("2026-01-02", "Mobile", 25000),
    ]

    candidates = discover_context_candidates(rows)

    # Header discovery belongs to table_detector.py.
    # Context detector should not treat it as a title.
    assert candidates == []


if __name__ == "__main__":
    test_basic_context_candidates()
    test_multiple_text_cells_in_merged_row()
    test_single_column_descriptive_content()
    test_blank_rows_between_content()
    test_numeric_only_rows_are_ignored()
    test_table_header_remains_separate()

    print("All context detector tests passed!")
