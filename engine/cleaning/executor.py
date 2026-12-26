
import copy
from numbers import Number

from engine.cleaning.detector import is_missing


def execute_cleaning_actions(rows, recommendations, approvals):
    """
    Apply explicitly approved cleaning actions to a working copy.

    Supported actions:
    - Missing-value replacement: mean, median, mode, custom
    - Exact duplicate-row removal

    Inconsistent values are not automatically modified.
    Original input rows remain unchanged.
    """

    if not isinstance(rows, list):
        raise ValueError("Rows must be provided as a list.")

    if not isinstance(recommendations, list):
        raise ValueError("Recommendations must be provided as a list.")

    if not isinstance(approvals, list):
        raise ValueError("Approvals must be provided as a list.")

    working_rows = copy.deepcopy(rows)

    recommendation_map = {}

    for recommendation in recommendations:
        recommendation_id = recommendation.get("recommendation_id")

        if not recommendation_id:
            raise ValueError("Every recommendation must have an ID.")

        if recommendation_id in recommendation_map:
            raise ValueError(
                f"Duplicate recommendation ID: {recommendation_id}"
            )

        recommendation_map[recommendation_id] = recommendation

    approval_map = {}

    for approval in approvals:
        recommendation_id = approval.get("recommendation_id")

        if not recommendation_id:
            raise ValueError("Every approval must have a recommendation ID.")

        if recommendation_id not in recommendation_map:
            raise ValueError(
                f"Unknown recommendation ID: {recommendation_id}"
            )

        if recommendation_id in approval_map:
            raise ValueError(
                f"Duplicate approval for: {recommendation_id}"
            )

        approval_map[recommendation_id] = approval

    audit_log = []
    rows_to_remove = set()

    for recommendation_id, approval in approval_map.items():

        # An unapproved recommendation must never change the data.
        if approval.get("approved") is not True:
            continue

        recommendation = recommendation_map[recommendation_id]
        issue_type = recommendation.get("issue_type")

        # -----------------------------------------
        # 1. Missing-value replacement
        # -----------------------------------------
        if issue_type == "missing_values":

            column = recommendation.get("column")
            affected_indexes = recommendation.get(
                "execution_row_indexes",
                recommendation.get("affected_row_indexes", []),
            )

            treatment = approval.get("treatment")

            if not column:
                raise ValueError("Missing-value recommendation has no column.")

            if treatment not in {"mean", "median", "mode", "custom"}:
                raise ValueError("Unsupported missing-value treatment.")

            # Find the selected treatment in generated options.
            treatment_options = recommendation.get("treatment_options", {})
            options = treatment_options.get("options", [])

            selected_option = next(
                (
                    option
                    for option in options
                    if option.get("option_id") == treatment
                ),
                None,
            )

            if selected_option is None:
                raise ValueError(
                    f"Treatment '{treatment}' is not available "
                    f"for recommendation '{recommendation_id}'."
                )

            if treatment == "custom":
                if "value" not in approval:
                    raise ValueError(
                        "A custom treatment requires an explicit value."
                    )

                replacement_value = approval["value"]

            else:
                replacement_value = selected_option.get("value")

                if is_missing(replacement_value):
                    raise ValueError(
                        f"The selected treatment '{treatment}' "
                        "does not have a valid replacement value."
                    )

            if not isinstance(affected_indexes, list):
                raise ValueError("Affected row indexes must be a list.")

            changes = []
            changed_source_rows = []
            source_row_map = dict(
                zip(
                    affected_indexes,
                    recommendation.get("affected_source_rows", [])
                )
            )

            for row_index in affected_indexes:

                if (
                    not isinstance(row_index, int)
                    or isinstance(row_index, bool)
                    or row_index < 0
                    or row_index >= len(working_rows)
                ):
                    raise ValueError("Invalid affected row index.")

                row = working_rows[row_index]

                if column not in row:
                    raise ValueError(
                        f"Column '{column}' not found in row {row_index}."
                    )

                before_value = row[column]

                # Replace only cells that are actually missing.
                if not is_missing(before_value):
                    continue

                row[column] = copy.deepcopy(replacement_value)

                changes.append({
                    "row_index": row_index,
                    "before": before_value,
                    "after": copy.deepcopy(replacement_value),
                })
                if row_index in source_row_map:
                 changed_source_rows.append(source_row_map[row_index])

            if changes:
                audit_log.append({
                    "recommendation_id": recommendation_id,
                    "issue_type": issue_type,
                    "treatment": treatment,
                    "column": column,
                    "affected_source_rows": changed_source_rows,
                    "changes": changes,
                })

        # -----------------------------------------
        # 2. Exact duplicate-row removal
        # -----------------------------------------
        elif issue_type == "duplicate_rows":

            if approval.get("treatment") != "remove_duplicates":
                raise ValueError(
                    "Duplicate removal requires the "
                    "'remove_duplicates' treatment."
                )

            affected_indexes = recommendation.get(
                "execution_row_indexes",
                recommendation.get("affected_row_indexes", []),
            )

            indexes_to_remove = recommendation.get(
                "execution_rows_to_remove",
                recommendation.get("rows_to_remove", []),
            )

            retained_index = recommendation.get(
                "retained_row_execution_index",
                recommendation.get("retained_row_index"),
            )

            if not isinstance(indexes_to_remove, list):
                raise ValueError("Rows to remove must be a list.")

            if not indexes_to_remove:
                continue

            if retained_index in indexes_to_remove:
                raise ValueError(
                    "The retained duplicate row cannot be removed."
                )
            if retained_index not in affected_indexes:
                raise ValueError(
                    "The retained row must belong to the affected duplicate group."
                )

            if len(set(affected_indexes)) != len(affected_indexes):
                raise ValueError(
                    "Duplicate group contains repeated row indexes."
                )

            if not set(indexes_to_remove).issubset(set(affected_indexes)):
                raise ValueError(
                    "Rows to remove must belong to the affected duplicate group."
                )

            for row_index in indexes_to_remove:

                if (
                    not isinstance(row_index, int)
                    or isinstance(row_index, bool)
                    or row_index < 0
                    or row_index >= len(working_rows)
                ):
                    raise ValueError("Invalid duplicate row index.")

                if row_index in rows_to_remove:
                    raise ValueError(
                        "A row cannot be removed by multiple recommendations."
                    )

            rows_to_remove.update(indexes_to_remove)

            source_row_map = dict(
                zip(
                    affected_indexes,
                    recommendation.get("affected_source_rows", [])
                )
            )

            removed_source_rows = [
                source_row_map[index]
                for index in indexes_to_remove
                if index in source_row_map
            ]

            audit_log.append({
                "recommendation_id": recommendation_id,
                "issue_type": issue_type,
                "treatment": "remove_duplicates",
                "retained_row_index": retained_index,
                "removed_row_indexes": indexes_to_remove.copy(),
                "affected_source_rows": removed_source_rows,
                "changes": [
                    {
                        "row_index": index,
                        "before": copy.deepcopy(working_rows[index]),
                        "after": None,
                    }
                    for index in indexes_to_remove
                ],
            })
            

        # -----------------------------------------
        # 3. Inconsistent values: manual review only
        # -----------------------------------------
        elif issue_type == "inconsistent_values":

            raise ValueError(
                "Inconsistent values require manual review. "
                "Automatic cleaning is not supported."
            )

        else:
            raise ValueError(
                f"Unsupported cleaning issue type: {issue_type}"
            )

    # Remove duplicate rows only after all row-index-based
    # missing-value replacements have been processed.
    cleaned_rows = [
        row
        for index, row in enumerate(working_rows)
        if index not in rows_to_remove
    ]

    return {
        "rows": cleaned_rows,
        "audit_log": audit_log,
    }
