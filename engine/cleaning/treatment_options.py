
from collections import Counter
from statistics import mean, median
import math


def _to_number(value):
    """Convert a valid numeric value to a finite float."""
    if isinstance(value, bool) or value is None:
        return None

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(number):
        return None

    return number


def _format_number(value):
    """Return whole numbers as integers for cleaner results."""
    if value.is_integer():
        return int(value)

    return round(value, 6)


def _percentile(values, fraction):
    """Calculate a percentile using linear interpolation."""
    ordered = sorted(values)

    if len(ordered) == 1:
        return ordered[0]

    position = (len(ordered) - 1) * fraction
    lower_index = int(position)
    upper_index = min(lower_index + 1, len(ordered) - 1)

    weight = position - lower_index

    return (
        ordered[lower_index] * (1 - weight)
        + ordered[upper_index] * weight
    )


def _has_outliers(values):
    """Detect outliers using the 1.5 × IQR rule."""
    if len(values) < 4:
        return False

    q1 = _percentile(values, 0.25)
    q3 = _percentile(values, 0.75)
    iqr = q3 - q1

    lower_bound = q1 - 1.5 * iqr
    upper_bound = q3 + 1.5 * iqr

    return any(
        value < lower_bound or value > upper_bound
        for value in values
    )


def generate_missing_value_options(column_name, observed_values):
    """
    Generate treatment options for missing values in a column.

    This function only calculates recommendations.
    It does not modify the supplied values or dataset.
    """

    numeric_values = []
    has_invalid_values = False

    for value in observed_values:
        number = _to_number(value)

        if number is None:
            has_invalid_values = True
        else:
            numeric_values.append(number)

    options = []

    if numeric_values and not has_invalid_values:
        mean_value = mean(numeric_values)
        median_value = median(numeric_values)

        has_outliers = _has_outliers(numeric_values)

        options.append({
            "option_id": "mean",
            "label": "Replace with mean",
            "value": _format_number(mean_value),
            "explanation": (
                "Calculated as the average of the observed numeric values."
            ),
            "limitation": (
                "Can be influenced by unusually high or low values."
            ),
        })

        options.append({
            "option_id": "median",
            "label": "Replace with median",
            "value": _format_number(median_value),
            "explanation": (
                "Calculated as the middle value of the observed numeric values."
            ),
            "limitation": (
                "May not represent the distribution well when values "
                "have multiple distinct groups."
            ),
        })

        frequencies = Counter(numeric_values)
        highest_frequency = max(frequencies.values())

        modes = [
            value
            for value, count in frequencies.items()
            if count == highest_frequency
        ]

        if highest_frequency > 1 and len(modes) == 1:
            options.append({
                "option_id": "mode",
                "label": "Replace with mode",
                "value": _format_number(modes[0]),
                "explanation": (
                    "Uses the most frequently occurring observed value."
                ),
                "limitation": (
                    "May not be representative when the data has "
                    "multiple groups or a weak frequency pattern."
                ),
            })

        if has_outliers:
            recommended_option_id = "median"
            recommendation_explanation = (
                "The observed values contain potential outliers. "
                "The median is suggested because it is less sensitive "
                "to extreme values than the mean."
            )
        else:
            recommended_option_id = "mean"
            recommendation_explanation = (
                "No potential outliers were detected using the IQR rule. "
                "The mean is suggested as a starting option."
            )

    else:
        recommended_option_id = None
        recommendation_explanation = (
            "No valid numeric observations are available. "
            "Statistical replacement options cannot be calculated."
        )

    options.extend([
        {
            "option_id": "custom",
            "label": "Enter a custom value",
            "value": None,
            "explanation": (
                "Allows the user to provide their own replacement value."
            ),
            "limitation": (
                "The custom value must be validated against the column type."
            ),
        },
        {
            "option_id": "leave_unchanged",
            "label": "Leave missing values unchanged",
            "value": None,
            "explanation": (
                "Keeps the missing values without applying a replacement."
            ),
            "limitation": (
                "Missing values remain in the dataset."
            ),
        },
    ])

    return {
        "issue_type": "missing_values",
        "column": column_name,
        "options": options,
        "recommended_option_id": recommended_option_id,
        "recommendation_explanation": recommendation_explanation,
    }
