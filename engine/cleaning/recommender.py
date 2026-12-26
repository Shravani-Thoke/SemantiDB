from engine.cleaning.treatment_options import (
    generate_missing_value_options,
)
def recommend_cleaning_actions(report, rows=None):
    """
    Generate deterministic cleaning recommendations from a
    data-quality report.

    This function only recommends actions. It never modifies data.
    """

    recommendations = []

    # 1. Missing-value recommendations
    for column, details in report.get("missing_values", {}).items():
        row_indexes = details.get("row_indexes", [])
        source_rows = details.get("source_row_numbers", [])

        treatment_options = None

        if rows is not None:
            observed_values = [
                row.get(column)
                for row in rows
            ]

            treatment_options = generate_missing_value_options(
                column,
                [
                    value
                    for value in observed_values
                    if value is not None and not (
                        isinstance(value, str) and value.strip() == ""
                    )
                ],
            )
        recommendations.append({
            "recommendation_id": f"missing:{column}",
            "issue_type": "missing_values",
            "column": column,
            "affected_row_indexes": row_indexes.copy(),
            "execution_row_indexes": [
                row_index - 1 for row_index in row_indexes
            ],
            "affected_source_rows": source_rows.copy(),
            "action": "review_missing_values",
            "treatment_options": treatment_options,
            "explanation": (
                f"{details.get('count', len(row_indexes))} missing "
                f"value(s) were detected in column '{column}'. "
                "Review whether these values should be filled or "
                "whether the affected records should be excluded."
            ),
            "risk": (
                "Replacement values must not be guessed. "
                "The appropriate treatment depends on the data context."
            ),
        })

    # 2. Duplicate-row recommendations
    duplicate_details = report.get("duplicate_rows", {})

    for index, group in enumerate(
        duplicate_details.get("row_indexes", [])
    ):
        source_group = (
            duplicate_details.get("source_row_numbers", [])
        )

        source_rows = (
            source_group[index]
            if index < len(source_group)
            else []
        )

        recommendations.append({
            "recommendation_id": (
                "duplicates:" + "-".join(map(str, group))
            ),
            "issue_type": "duplicate_rows",
            "column": None,
            "affected_row_indexes": group.copy(),
            "execution_row_indexes": [
                row_index - 1 for row_index in group
            ],
            "affected_source_rows": source_rows.copy(),
            "retained_row_index": group[0] if group else None,
            "retained_row_execution_index": group[0] - 1 if group else None,
            "rows_to_remove": group[1:].copy(),
            "execution_rows_to_remove": [
                row_index - 1 for row_index in group[1:]
            ],
            "action": "review_duplicate_removal",
            "explanation": (
                "Exact duplicate records were detected. "
                "Review the group and consider retaining one copy "
                "while removing the remaining copies."
            ),
            "risk": (
                "Identical records may represent legitimate repeated "
                "transactions. Confirm before removing any row."
            ),
        })

    # 3. Inconsistent-value recommendations
    for column, details in report.get(
        "inconsistent_values", {}
    ).items():

        values = details.get("values", [])

        row_indexes = [
            item["row_index"] for item in values
        ]

        source_rows = [
            item["source_row"]
            for item in values
            if "source_row" in item
        ]

        recommendations.append({
            "recommendation_id": (
                f"inconsistent:{column}:"
                + "-".join(map(str, row_indexes))
            ),
            "issue_type": "inconsistent_values",
            "column": column,
            "expected_type": details.get("expected_type"),
            "affected_row_indexes": row_indexes,
            "affected_source_rows": source_rows,
            "action": "manual_review",
            "explanation": (
                f"Values in column '{column}' do not consistently "
                f"match the detected expected type "
                f"'{details.get('expected_type')}'. "
                "Review the flagged values manually."
            ),
            "risk": (
                "The system cannot safely infer the intended "
                "replacement value."
            ),
        })

    return recommendations
