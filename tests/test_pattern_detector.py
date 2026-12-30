
import pytest

from engine.semantic.pattern_detector import detect_patterns


def test_letter_prefix_and_digits():
    result = detect_patterns(
        ["T001", "S010", "T025", "S103"]
    )

    assert result.total_values == 4
    assert result.unmatched_count == 0

    pattern = result.patterns[0]

    assert pattern.description == "1 letter + 3 digits"
    assert pattern.category == "alphanumeric"
    assert pattern.match_count == 4
    assert pattern.frequency == 1.0


def test_multiple_patterns():
    result = detect_patterns(
        ["T001", "123", "AB-45", "S010"]
    )

    assert result.total_values == 4
    assert len(result.patterns) == 3


def test_numeric_values():
    result = detect_patterns([10, 20, 30])

    assert result.patterns[0].description == "integer value"
    assert result.patterns[0].frequency == 1.0


def test_decimal_values():
    result = detect_patterns([10.5, 20.5, 30.5])

    assert result.patterns[0].description == "decimal value"


def test_date_like_values():
    result = detect_patterns(
        ["2026-12-01", "2026-12-02", "2026-12-03"]
    )

    assert result.patterns[0].description == "date-like"
    assert result.patterns[0].category == "date"


def test_invalid_date_is_not_date_like():
    result = detect_patterns(["2026-15-45"])

    assert result.patterns[0].description != "date-like"


def test_null_values_are_ignored():
    result = detect_patterns(["T001", None, "T002", None])

    assert result.total_values == 2
    assert result.patterns[0].match_count == 2


def test_empty_strings_are_counted():
    result = detect_patterns(["", "T001", ""])

    assert result.total_values == 3
    assert result.patterns[0].description == "empty string"
    assert result.patterns[0].match_count == 2


def test_duplicate_values_count_as_observations():
    result = detect_patterns(["T001", "T001", "T001"])

    assert result.patterns[0].match_count == 3
    assert result.patterns[0].frequency == 1.0


def test_empty_input():
    result = detect_patterns([])

    assert result.total_values == 0
    assert result.unmatched_count == 0
    assert result.patterns == []


def test_only_null_values():
    result = detect_patterns([None, None])

    assert result.total_values == 0
    assert result.patterns == []


def test_boolean_values():
    result = detect_patterns([True, False, True])

    assert result.patterns[0].description == "boolean value"
    assert result.patterns[0].match_count == 3


def test_invalid_input_type():
    with pytest.raises(TypeError):
        detect_patterns("T001")
