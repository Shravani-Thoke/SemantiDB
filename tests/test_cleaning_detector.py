
from copy import deepcopy

from engine.cleaning.detector import detect_data_quality


def test_detect_missing_values():
    columns = ["Product", "Revenue"]
    rows = [
        {"Product": "Laptop", "Revenue": 50000},
        {"Product": "Mouse", "Revenue": None},
        {"Product": "Keyboard", "Revenue": ""},
        {"Product": "Monitor", "Revenue": 15000},
    ]

    result = detect_data_quality(columns, rows)

    assert result["missing_values"]["Revenue"]["count"] == 2
    assert result["missing_values"]["Revenue"]["row_indexes"] == [2, 3]


def test_detect_duplicate_rows():
    columns = ["Product", "Revenue"]
    rows = [
        {"Product": "Laptop", "Revenue": 50000},
        {"Product": "Mouse", "Revenue": 10000},
        {"Product": "Laptop", "Revenue": 50000},
    ]

    result = detect_data_quality(columns, rows)

    assert result["duplicate_rows"]["count"] == 1
    assert result["duplicate_rows"]["row_indexes"] == [[1, 3]]


def test_detect_inconsistent_values():
    columns = ["Product", "Revenue"]
    rows = [
        {"Product": "Laptop", "Revenue": 50000},
        {"Product": "Mouse", "Revenue": 10000},
        {"Product": "Keyboard", "Revenue": "unknown"},
    ]

    result = detect_data_quality(columns, rows)

    assert result["inconsistent_values"]["Revenue"]["expected_type"] == "numeric"
    assert result["inconsistent_values"]["Revenue"]["values"] == [
        {"row_index": 3, "value": "unknown"}
    ]


def test_detection_does_not_modify_input():
    columns = ["Product", "Revenue"]
    rows = [
        {"Product": "Laptop", "Revenue": 50000},
        {"Product": "Mouse", "Revenue": None},
        {"Product": "Laptop", "Revenue": 50000},
    ]

    original_rows = deepcopy(rows)

    detect_data_quality(columns, rows)

    assert rows == original_rows


def test_no_quality_issues():
    columns = ["Product", "Revenue"]
    rows = [
        {"Product": "Laptop", "Revenue": 50000},
        {"Product": "Mouse", "Revenue": 10000},
    ]

    result = detect_data_quality(columns, rows)

    assert result["missing_values"] == {}
    assert result["duplicate_rows"]["count"] == 0
    assert result["inconsistent_values"] == {}


def test_column_with_all_missing_values():
    columns = ["Product", "Revenue"]
    rows = [
        {"Product": "Laptop", "Revenue": None},
        {"Product": "Mouse", "Revenue": ""},
    ]

    result = detect_data_quality(columns, rows)

    assert result["missing_values"]["Revenue"]["count"] == 2
    assert result["inconsistent_values"] == {}

def test_detect_multiple_inconsistent_values():
    columns = ["Product", "Revenue"]
    rows = [
        {"Product": "Laptop", "Revenue": 50000},
        {"Product": "Mouse", "Revenue": 10000},
        {"Product": "Keyboard", "Revenue": "unknown"},
        {"Product": "Monitor", "Revenue": "pending"},
        {"Product": "Printer", "Revenue": 15000},
    ]

    result = detect_data_quality(columns, rows)

    assert result["inconsistent_values"]["Revenue"]["expected_type"] == "numeric"

    assert result["inconsistent_values"]["Revenue"]["values"] == [
        {"row_index": 3, "value": "unknown"},
        {"row_index": 4, "value": "pending"},
    ]


def test_numeric_strings_are_not_flagged_as_inconsistent():
    columns = ["Revenue"]
    rows = [
        {"Revenue": "50000"},
        {"Revenue": "10000"},
        {"Revenue": "15000"},
    ]

    result = detect_data_quality(columns, rows)

    assert result["inconsistent_values"] == {}

def test_detect_nan_as_missing_value():
    columns = ["Product", "Revenue"]
    rows = [
        {"Product": "Laptop", "Revenue": 50000},
        {"Product": "Mouse", "Revenue": float("nan")},
        {"Product": "Keyboard", "Revenue": 15000},
    ]

    result = detect_data_quality(columns, rows)

    assert result["missing_values"]["Revenue"]["count"] == 1
    assert result["missing_values"]["Revenue"]["row_indexes"] == [2]

def test_missing_values_include_original_source_rows():
    columns = ["Product", "Revenue"]
    rows = [
        {"Product": "Laptop", "Revenue": 50000},
        {"Product": "Mouse", "Revenue": None},
        {"Product": "Keyboard", "Revenue": 15000},
    ]

    result = detect_data_quality(
        columns,
        rows,
        source_row_numbers=[3, 5, 6],
    )

    assert result["missing_values"]["Revenue"]["row_indexes"] == [2]
    assert result["missing_values"]["Revenue"]["source_row_numbers"] == [5]


def test_duplicate_rows_include_original_source_rows():
    columns = ["Product", "Revenue"]
    rows = [
        {"Product": "Laptop", "Revenue": 50000},
        {"Product": "Mouse", "Revenue": 10000},
        {"Product": "Laptop", "Revenue": 50000},
    ]

    result = detect_data_quality(
        columns,
        rows,
        source_row_numbers=[3, 4, 7],
    )

    assert result["duplicate_rows"]["row_indexes"] == [[1, 3]]
    assert result["duplicate_rows"]["source_row_numbers"] == [[3, 7]]


def test_inconsistent_values_include_original_source_rows():
    columns = ["Revenue"]
    rows = [
        {"Revenue": 50000},
        {"Revenue": "unknown"},
        {"Revenue": 15000},
    ]

    result = detect_data_quality(
        columns,
        rows,
        source_row_numbers=[3, 5, 6],
    )

    assert result["inconsistent_values"]["Revenue"]["values"] == [
        {
            "row_index": 2,
            "source_row": 5,
            "value": "unknown",
        }
    ]


def test_source_row_numbers_length_must_match_rows():
    columns = ["Revenue"]
    rows = [{"Revenue": 50000}, {"Revenue": 10000}]

    try:
        detect_data_quality(
            columns,
            rows,
            source_row_numbers=[3],
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError for mismatched row numbers")
