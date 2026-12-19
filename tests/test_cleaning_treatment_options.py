
from engine.cleaning.treatment_options import (
    generate_missing_value_options,
)


def test_generates_mean_and_median_options():
    result = generate_missing_value_options(
        "Revenue",
        [100, 200, 300, 400],
    )

    options = {
        option["option_id"]: option
        for option in result["options"]
    }

    assert options["mean"]["value"] == 250
    assert options["median"]["value"] == 250
    assert result["recommended_option_id"] == "mean"


def test_recommends_median_when_outliers_exist():
    result = generate_missing_value_options(
        "Revenue",
        [100, 110, 120, 130, 1000],
    )

    assert result["recommended_option_id"] == "median"
    assert result["options"]


def test_mode_is_offered_when_meaningful():
    result = generate_missing_value_options(
        "Quantity",
        [2, 2, 3, 4, 5],
    )

    options = {
        option["option_id"]: option
        for option in result["options"]
    }

    assert "mode" in options
    assert options["mode"]["value"] == 2


def test_mode_is_not_offered_when_no_repeated_value():
    result = generate_missing_value_options(
        "Quantity",
        [1, 2, 3, 4],
    )

    option_ids = [
        option["option_id"] for option in result["options"]
    ]

    assert "mode" not in option_ids


def test_custom_and_leave_unchanged_options_are_available():
    result = generate_missing_value_options(
        "Revenue",
        [100, 200, 300],
    )

    option_ids = [
        option["option_id"] for option in result["options"]
    ]

    assert "custom" in option_ids
    assert "leave_unchanged" in option_ids


def test_numeric_strings_are_supported():
    result = generate_missing_value_options(
        "Revenue",
        ["100", "200", "300"],
    )

    options = {
        option["option_id"]: option
        for option in result["options"]
    }

    assert options["mean"]["value"] == 200


def test_empty_values_do_not_generate_statistical_options():
    result = generate_missing_value_options("Revenue", [])

    option_ids = [
        option["option_id"] for option in result["options"]
    ]

    assert "mean" not in option_ids
    assert "median" not in option_ids
    assert "mode" not in option_ids
    assert "custom" in option_ids
    assert "leave_unchanged" in option_ids


def test_input_values_are_not_modified():
    values = [100, 200, 300, 400]
    original = values.copy()

    generate_missing_value_options("Revenue", values)

    assert values == original

def test_mixed_invalid_values_do_not_generate_statistical_options():
    result = generate_missing_value_options(
        "Amount",
        [100, 200, "unknown", 300],
    )

    option_ids = [
        option["option_id"] for option in result["options"]
    ]

    assert "mean" not in option_ids
    assert "median" not in option_ids
    assert "mode" not in option_ids
    assert result["recommended_option_id"] is None


def test_boolean_values_do_not_generate_statistical_options():
    result = generate_missing_value_options(
        "Status",
        [True, False, True],
    )

    option_ids = [
        option["option_id"] for option in result["options"]
    ]

    assert "mean" not in option_ids
    assert "median" not in option_ids
    assert result["recommended_option_id"] is None


def test_same_input_produces_same_recommendations():
    values = [100, 110, 120, 130, 1000]

    first_result = generate_missing_value_options("Amount", values)
    second_result = generate_missing_value_options("Amount", values)

    assert first_result == second_result
