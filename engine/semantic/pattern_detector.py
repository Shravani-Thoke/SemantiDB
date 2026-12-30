
import re
from collections import Counter
from datetime import datetime
from typing import Any

from engine.semantic.models import (
    ObservedPattern,
    PatternDetectionResult,
)


# --------------------------------------------------
# Date format detection
# --------------------------------------------------

DATE_FORMATS = [
    (r"^\d{4}-\d{2}-\d{2}$", "%Y-%m-%d"),
    (r"^\d{2}/\d{2}/\d{4}$", "%d/%m/%Y"),
    (r"^\d{4}/\d{2}/\d{2}$", "%Y/%m/%d"),
    (r"^\d{2}-\d{2}-\d{4}$", "%d-%m-%Y"),
]


def _is_valid_date(value: str) -> bool:
    for pattern, date_format in DATE_FORMATS:
        if re.fullmatch(pattern, value):
            try:
                datetime.strptime(value, date_format)
                return True
            except ValueError:
                return False

    return False


# --------------------------------------------------
# Specific format detection
# --------------------------------------------------

def _describe_alphanumeric_format(value: str) -> str:
    """
    Describe recurring character groups without
    assigning business meaning to prefixes or codes.
    """

    groups = re.findall(r"[A-Za-z]+|\d+|[^A-Za-z\d]+", value)

    descriptions = []

    for group in groups:
        if group.isalpha():
            descriptions.append(
                f"{len(group)} letter"
                f"{'s' if len(group) != 1 else ''}"
            )

        elif group.isdigit():
            descriptions.append(
                f"{len(group)} digit"
                f"{'s' if len(group) != 1 else ''}"
            )

        else:
            descriptions.append(
                f"separator '{group}'"
            )

    return " + ".join(descriptions)


def _classify_string(value: str) -> tuple[str, str]:
    value = value.strip()

    if not value:
        return "empty string", "empty"

    if _is_valid_date(value):
        return "date-like", "date"

    if re.fullmatch(r"[+-]?\d+", value):
        return "numeric integer string", "numeric"

    if re.fullmatch(r"[+-]?\d+\.\d+", value):
        return "numeric decimal string", "numeric"

    if value.isalpha():
        return "alphabetic string", "alphabetic"

    if value.isdigit():
        return "numeric integer string", "numeric"

    if re.fullmatch(r"[A-Za-z0-9]+", value):
        return (
            _describe_alphanumeric_format(value),
            "alphanumeric",
        )

    if re.fullmatch(r"[A-Za-z0-9\s\-_./:]+", value):
        return (
            _describe_alphanumeric_format(value),
            "structured string",
        )

    return "other text format", "other"


# --------------------------------------------------
# Value classification
# --------------------------------------------------

def _classify_value(value: Any) -> tuple[str, str]:
    if isinstance(value, bool):
        return "boolean value", "boolean"

    if isinstance(value, int):
        return "integer value", "numeric"

    if isinstance(value, float):
        return "decimal value", "numeric"

    if isinstance(value, str):
        return _classify_string(value)

    if isinstance(value, datetime):
        return "datetime value", "date"

    return "other value format", "other"


# --------------------------------------------------
# Public pattern detection function
# --------------------------------------------------

def detect_patterns(
    sample_values: list[Any],
) -> PatternDetectionResult:
    """
    Detect recurring value formats in locally sampled data.

    This function:
    - Does not infer business meaning.
    - Does not return raw sample values.
    - Does not access DuckDB or Ollama.
    - Counts repeated values as separate observations.
    """

    if not isinstance(sample_values, list):
        raise TypeError("sample_values must be a list.")

    non_null_values = [
        value for value in sample_values
        if value is not None
    ]

    total_values = len(non_null_values)

    if total_values == 0:
        return PatternDetectionResult(
            total_values=0,
            unmatched_count=0,
            patterns=[],
        )

    pattern_counts = Counter()
    category_counts = {}

    for value in non_null_values:
        description, category = _classify_value(value)

        pattern_counts[description] += 1
        category_counts[description] = category

    patterns = []

    for description, match_count in sorted(
        pattern_counts.items(),
        key=lambda item: (-item[1], item[0]),
    ):
        patterns.append(
            ObservedPattern(
                description=description,
                category=category_counts[description],
                sample_count=total_values,
                match_count=match_count,
                frequency=match_count / total_values,
            )
        )

    return PatternDetectionResult(
        total_values=total_values,
        unmatched_count=0,
        patterns=patterns,
    )
