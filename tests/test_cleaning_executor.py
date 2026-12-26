
import copy
import pytest

from engine.cleaning.executor import execute_cleaning_actions


def test_approved_mean_replacement_updates_working_copy():
    rows = [
        {"Amount": 100},
        {"Amount": None},
        {"Amount": 200},
    ]

    recommendations = [
    {
        "recommendation_id": "missing:Amount",
        "issue_type": "missing_values",
        "column": "Amount",
        "affected_row_indexes": [1],
        "affected_source_rows": [3],
        "action": "review_missing_values",
        "treatment_options": {
            "recommended_option_id": "mean",
            "options": [
                {
                    "option_id": "mean",
                    "label": "Mean",
                    "value": 150,
                    "explanation": "Replace missing values with the mean.",
                    "limitation": None,
                }
            ],
        },
    }
]

    approvals = [
        {
            "recommendation_id": "missing:Amount",
            "approved": True,
            "treatment": "mean",
            "value": 150,
        }
    ]

    result = execute_cleaning_actions(
        rows, recommendations, approvals
    )

    assert result["rows"] == [
        {"Amount": 100},
        {"Amount": 150},
        {"Amount": 200},
    ]


def test_original_rows_are_not_modified():
    rows = [
        {"Amount": 100},
        {"Amount": None},
    ]

    original_rows = copy.deepcopy(rows)

    recommendations = [
        {
            "recommendation_id": "missing:Amount",
            "issue_type": "missing_values",
            "column": "Amount",
            "affected_row_indexes": [1],
            "affected_source_rows": [3],
            "action": "review_missing_values",
            "treatment_options": {
            "recommended_option_id": "custom",
            "options": [
                {
                    "option_id": "custom",
                    "label": "Custom value",
                    "value": None,
                    "explanation": "Use a user-provided value.",
                    "limitation": None,
                }
            ],
        },
        }
    ]

    approvals = [
        {
            "recommendation_id": "missing:Amount",
            "approved": True,
            "treatment": "custom",
            "value": 50,
        }
    ]

    execute_cleaning_actions(
        rows, recommendations, approvals
    )

    assert rows == original_rows


def test_unapproved_action_is_not_applied():
    rows = [{"Amount": None}]

    recommendations = [
        {
            "recommendation_id": "missing:Amount",
            "issue_type": "missing_values",
            "column": "Amount",
            "affected_row_indexes": [0],
            "affected_source_rows": [2],
            "action": "review_missing_values",
        }
    ]

    approvals = [
        {
            "recommendation_id": "missing:Amount",
            "approved": False,
            "treatment": "custom",
            "value": 10,
        }
    ]

    result = execute_cleaning_actions(
        rows, recommendations, approvals
    )

    assert result["rows"] == rows


def test_duplicate_rows_are_removed_only_after_approval():
    rows = [
        {"Product": "A", "Amount": 100},
        {"Product": "A", "Amount": 100},
        {"Product": "B", "Amount": 200},
    ]

    recommendations = [
        {
            "recommendation_id": "duplicates:0-1",
            "issue_type": "duplicate_rows",
            "affected_row_indexes": [0, 1],
            "retained_row_index": 0,
            "rows_to_remove": [1],
            "action": "review_duplicate_removal",
        }
    ]

    approvals = [
        {
            "recommendation_id": "duplicates:0-1",
            "approved": True,
            "treatment": "remove_duplicates",
        }
    ]

    result = execute_cleaning_actions(
        rows, recommendations, approvals
    )

    assert result["rows"] == [
        {"Product": "A", "Amount": 100},
        {"Product": "B", "Amount": 200},
    ]


def test_inconsistent_values_cannot_be_automatically_cleaned():
    rows = [{"Revenue": "unknown"}]

    recommendations = [
        {
            "recommendation_id": "inconsistent:Revenue:0",
            "issue_type": "inconsistent_values",
            "column": "Revenue",
            "affected_row_indexes": [0],
            "action": "manual_review",
        }
    ]

    approvals = [
        {
            "recommendation_id": "inconsistent:Revenue:0",
            "approved": True,
            "treatment": "custom",
            "value": 100,
        }
    ]

    with pytest.raises(ValueError):
        execute_cleaning_actions(
            rows, recommendations, approvals
        )


def test_audit_log_records_applied_action():
    rows = [{"Amount": None}]

    recommendations = [
    {
        "recommendation_id": "missing:Amount",
        "issue_type": "missing_values",
        "column": "Amount",
        "affected_row_indexes": [0],
        "affected_source_rows": [2],
        "action": "review_missing_values",
        "treatment_options": {
            "recommended_option_id": "custom",
            "options": [
                {
                    "option_id": "custom",
                    "label": "Custom value",
                    "value": None,
                    "explanation": "Use a user-provided value.",
                    "limitation": None,
                }
            ],
        },
    }
]

    approvals = [
        {
            "recommendation_id": "missing:Amount",
            "approved": True,
            "treatment": "custom",
            "value": 75,
        }
    ]

    result = execute_cleaning_actions(
        rows, recommendations, approvals
    )

    assert len(result["audit_log"]) == 1

    audit = result["audit_log"][0]

    assert audit["recommendation_id"] == "missing:Amount"
    assert audit["treatment"] == "custom"
    assert audit["affected_source_rows"] == [2]
    assert audit["changes"][0]["before"] is None
    assert audit["changes"][0]["after"] == 75


def test_missing_approval_does_not_apply_action():
    rows = [{"Amount": None}]

    recommendations = [
        {
            "recommendation_id": "missing:Amount",
            "issue_type": "missing_values",
            "column": "Amount",
            "affected_row_indexes": [0],
            "action": "review_missing_values",
        }
    ]

    result = execute_cleaning_actions(
        rows, recommendations, []
    )

    assert result["rows"] == rows
    assert result["audit_log"] == []


def test_invalid_row_index_is_rejected():
    rows = [{"Amount": None}]

    recommendations = [
        {
            "recommendation_id": "missing:Amount",
            "issue_type": "missing_values",
            "column": "Amount",
            "affected_row_indexes": [5],
            "action": "review_missing_values",
            "treatment_options": {
                "options": [
                    {
                        "option_id": "custom",
                        "value": None,
                    }
                ]
            },
        }
    ]

    approvals = [
        {
            "recommendation_id": "missing:Amount",
            "approved": True,
            "treatment": "custom",
            "value": 10,
        }
    ]

    with pytest.raises(ValueError):
        execute_cleaning_actions(rows, recommendations, approvals)


def test_unavailable_treatment_is_rejected():
    rows = [{"Amount": None}]

    recommendations = [
        {
            "recommendation_id": "missing:Amount",
            "issue_type": "missing_values",
            "column": "Amount",
            "affected_row_indexes": [0],
            "action": "review_missing_values",
            "treatment_options": {
                "options": [
                    {
                        "option_id": "mean",
                        "value": 100,
                    }
                ]
            },
        }
    ]

    approvals = [
        {
            "recommendation_id": "missing:Amount",
            "approved": True,
            "treatment": "median",
        }
    ]

    with pytest.raises(ValueError):
        execute_cleaning_actions(rows, recommendations, approvals)


def test_unknown_recommendation_approval_is_rejected():
    rows = [{"Amount": None}]

    approvals = [
        {
            "recommendation_id": "missing:Unknown",
            "approved": True,
            "treatment": "custom",
            "value": 10,
        }
    ]

    with pytest.raises(ValueError):
        execute_cleaning_actions(rows, [], approvals)


def test_duplicate_approval_is_rejected():
    rows = [{"Amount": None}]

    recommendations = [
        {
            "recommendation_id": "missing:Amount",
            "issue_type": "missing_values",
            "column": "Amount",
            "affected_row_indexes": [0],
            "action": "review_missing_values",
        }
    ]

    approvals = [
        {
            "recommendation_id": "missing:Amount",
            "approved": False,
        },
        {
            "recommendation_id": "missing:Amount",
            "approved": True,
            "treatment": "custom",
            "value": 10,
        },
    ]

    with pytest.raises(ValueError):
        execute_cleaning_actions(rows, recommendations, approvals)


def test_duplicate_removal_cannot_remove_same_row_twice():
    rows = [
        {"Product": "A", "Amount": 100},
        {"Product": "A", "Amount": 100},
        {"Product": "A", "Amount": 100},
    ]

    recommendations = [
        {
            "recommendation_id": "duplicates:first",
            "issue_type": "duplicate_rows",
            "affected_row_indexes": [0, 1],
            "retained_row_index": 0,
            "rows_to_remove": [1],
            "action": "review_duplicate_removal",
        },
        {
            "recommendation_id": "duplicates:second",
            "issue_type": "duplicate_rows",
            "affected_row_indexes": [1, 2],
            "retained_row_index": 1,
            "rows_to_remove": [1, 2],
            "action": "review_duplicate_removal",
        },
    ]

    approvals = [
        {
            "recommendation_id": "duplicates:first",
            "approved": True,
            "treatment": "remove_duplicates",
        },
        {
            "recommendation_id": "duplicates:second",
            "approved": True,
            "treatment": "remove_duplicates",
        },
    ]

    with pytest.raises(ValueError):
        execute_cleaning_actions(rows, recommendations, approvals)


def test_multiple_approved_cleaning_actions_work_together():
    rows = [
        {"Product": "A", "Amount": 100},
        {"Product": "A", "Amount": 100},
        {"Product": "B", "Amount": None},
    ]

    recommendations = [
        {
            "recommendation_id": "missing:Amount",
            "issue_type": "missing_values",
            "column": "Amount",
            "affected_row_indexes": [2],
            "affected_source_rows": [4],
            "action": "review_missing_values",
            "treatment_options": {
                "recommended_option_id": "custom",
                "options": [
                    {
                        "option_id": "custom",
                        "label": "Custom value",
                        "value": None,
                        "explanation": "User-provided value.",
                        "limitation": None,
                    }
                ],
            },
        },
        {
            "recommendation_id": "duplicates:0-1",
            "issue_type": "duplicate_rows",
            "affected_row_indexes": [0, 1],
            "affected_source_rows": [2, 3],
            "retained_row_index": 0,
            "rows_to_remove": [1],
            "action": "review_duplicate_removal",
        },
    ]

    approvals = [
        {
            "recommendation_id": "missing:Amount",
            "approved": True,
            "treatment": "custom",
            "value": 200,
        },
        {
            "recommendation_id": "duplicates:0-1",
            "approved": True,
            "treatment": "remove_duplicates",
        },
    ]

    result = execute_cleaning_actions(
        rows, recommendations, approvals
    )

    assert result["rows"] == [
        {"Product": "A", "Amount": 100},
        {"Product": "B", "Amount": 200},
    ]

    assert len(result["audit_log"]) == 2

    # Original input must remain unchanged.
    assert rows[1] == {"Product": "A", "Amount": 100}
    assert rows[2] == {"Product": "B", "Amount": None}


def test_audit_records_only_source_rows_actually_changed():
    rows = [
        {"Amount": None},
        {"Amount": 100},
    ]

    recommendations = [
        {
            "recommendation_id": "missing:Amount",
            "issue_type": "missing_values",
            "column": "Amount",
            "affected_row_indexes": [0, 1],
            "affected_source_rows": [2, 3],
            "action": "review_missing_values",
            "treatment_options": {
                "options": [
                    {
                        "option_id": "custom",
                        "value": None,
                    }
                ]
            },
        }
    ]

    approvals = [
        {
            "recommendation_id": "missing:Amount",
            "approved": True,
            "treatment": "custom",
            "value": 150,
        }
    ]

    result = execute_cleaning_actions(
        rows, recommendations, approvals
    )

    audit = result["audit_log"][0]

    assert audit["affected_source_rows"] == [2]
    assert len(audit["changes"]) == 1
    assert audit["changes"][0]["row_index"] == 0


def test_duplicate_audit_records_only_removed_source_rows():
    rows = [
        {"Product": "A", "Amount": 100},
        {"Product": "A", "Amount": 100},
    ]

    recommendations = [
        {
            "recommendation_id": "duplicates:0-1",
            "issue_type": "duplicate_rows",
            "affected_row_indexes": [0, 1],
            "affected_source_rows": [2, 3],
            "retained_row_index": 0,
            "rows_to_remove": [1],
            "action": "review_duplicate_removal",
        }
    ]

    approvals = [
        {
            "recommendation_id": "duplicates:0-1",
            "approved": True,
            "treatment": "remove_duplicates",
        }
    ]

    result = execute_cleaning_actions(
        rows, recommendations, approvals
    )

    audit = result["audit_log"][0]

    assert audit["affected_source_rows"] == [3]
    assert audit["removed_row_indexes"] == [1]
    assert audit["retained_row_index"] == 0

def test_retained_duplicate_row_must_belong_to_group():
    rows = [
        {"Product": "A"},
        {"Product": "A"},
    ]

    recommendations = [
        {
            "recommendation_id": "duplicates:0-1",
            "issue_type": "duplicate_rows",
            "affected_row_indexes": [0, 1],
            "retained_row_index": 5,
            "rows_to_remove": [1],
            "action": "review_duplicate_removal",
        }
    ]

    approvals = [
        {
            "recommendation_id": "duplicates:0-1",
            "approved": True,
            "treatment": "remove_duplicates",
        }
    ]

    with pytest.raises(ValueError):
        execute_cleaning_actions(rows, recommendations, approvals)


def test_original_rows_remain_unchanged_if_later_action_fails():
    rows = [
        {"Amount": None},
        {"Product": "A"},
        {"Product": "B"},
    ]

    original_rows = copy.deepcopy(rows)

    recommendations = [
        {
            "recommendation_id": "missing:Amount",
            "issue_type": "missing_values",
            "column": "Amount",
            "affected_row_indexes": [0],
            "action": "review_missing_values",
            "treatment_options": {
                "options": [
                    {
                        "option_id": "custom",
                        "value": None,
                    }
                ]
            },
        },
        {
            "recommendation_id": "duplicates:1-2",
            "issue_type": "duplicate_rows",
            "affected_row_indexes": [1, 2],
            "retained_row_index": 5,
            "rows_to_remove": [2],
            "action": "review_duplicate_removal",
        },
    ]

    approvals = [
        {
            "recommendation_id": "missing:Amount",
            "approved": True,
            "treatment": "custom",
            "value": 100,
        },
        {
            "recommendation_id": "duplicates:1-2",
            "approved": True,
            "treatment": "remove_duplicates",
        },
    ]

    with pytest.raises(ValueError):
        execute_cleaning_actions(rows, recommendations, approvals)

    assert rows == original_rows
