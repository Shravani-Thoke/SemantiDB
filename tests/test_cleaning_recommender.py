import copy

from engine.cleaning.recommender import recommend_cleaning_actions
from engine.cleaning.detector import detect_data_quality

def test_recommends_action_for_missing_values():
    report = {
        "missing_values": {
            "Quantity": {
                "count": 2,
                "row_indexes": [2, 4],
                "source_row_numbers": [5, 7],
            }
        },
        "duplicate_rows": {
            "count": 0,
            "row_indexes": [],
            "source_row_numbers": [],
        },
        "inconsistent_values": {},
    }

    recommendations = recommend_cleaning_actions(report)

    assert len(recommendations) == 1
    assert recommendations[0]["issue_type"] == "missing_values"
    assert recommendations[0]["column"] == "Quantity"
    assert recommendations[0]["affected_source_rows"] == [5, 7]


def test_recommends_removing_duplicate_rows():
    report = {
        "missing_values": {},
        "duplicate_rows": {
            "count": 1,
            "row_indexes": [[1, 3]],
            "source_row_numbers": [[4, 6]],
        },
        "inconsistent_values": {},
    }

    recommendations = recommend_cleaning_actions(report)

    assert len(recommendations) == 1
    assert recommendations[0]["issue_type"] == "duplicate_rows"
    assert recommendations[0]["affected_source_rows"] == [4, 6]


def test_inconsistent_values_require_manual_review():
    report = {
        "missing_values": {},
        "duplicate_rows": {
            "count": 0,
            "row_indexes": [],
            "source_row_numbers": [],
        },
        "inconsistent_values": {
            "Revenue": {
                "expected_type": "numeric",
                "values": [
                    {
                        "row_index": 4,
                        "source_row": 7,
                        "value": "unknown",
                    }
                ],
            }
        },
    }

    recommendations = recommend_cleaning_actions(report)

    assert len(recommendations) == 1
    assert recommendations[0]["issue_type"] == "inconsistent_values"
    assert recommendations[0]["action"] == "manual_review"
    assert recommendations[0]["affected_source_rows"] == [7]


def test_empty_report_returns_no_recommendations():
    report = {
        "missing_values": {},
        "duplicate_rows": {
            "count": 0,
            "row_indexes": [],
            "source_row_numbers": [],
        },
        "inconsistent_values": {},
    }

    assert recommend_cleaning_actions(report) == []


def test_recommendations_do_not_modify_report():
    report = {
        "missing_values": {
            "Quantity": {
                "count": 1,
                "row_indexes": [2],
                "source_row_numbers": [5],
            }
        },
        "duplicate_rows": {
            "count": 0,
            "row_indexes": [],
            "source_row_numbers": [],
        },
        "inconsistent_values": {},
    }

    original_report = copy.deepcopy(report)

    recommend_cleaning_actions(report)

    assert report == original_report


def test_recommendation_ids_are_deterministic():
    report = {
        "missing_values": {
            "Quantity": {
                "count": 1,
                "row_indexes": [2],
                "source_row_numbers": [5],
            }
        },
        "duplicate_rows": {
            "count": 0,
            "row_indexes": [],
            "source_row_numbers": [],
        },
        "inconsistent_values": {},
    }

    first = recommend_cleaning_actions(report)
    second = recommend_cleaning_actions(report)

    assert first[0]["recommendation_id"] == second[0]["recommendation_id"]


def test_recommendations_follow_deterministic_order():
    report = {
        "missing_values": {
            "Quantity": {
                "count": 1,
                "row_indexes": [2],
                "source_row_numbers": [5],
            }
        },
        "duplicate_rows": {
            "count": 1,
            "row_indexes": [[1, 3]],
            "source_row_numbers": [[4, 6]],
        },
        "inconsistent_values": {
            "Revenue": {
                "expected_type": "numeric",
                "values": [
                    {
                        "row_index": 4,
                        "source_row": 7,
                        "value": "unknown",
                    }
                ],
            }
        },
    }

    recommendations = recommend_cleaning_actions(report)

    assert [item["issue_type"] for item in recommendations] == [
        "missing_values",
        "duplicate_rows",
        "inconsistent_values",
    ]


def test_source_row_references_are_preserved():
    report = {
        "missing_values": {
            "Quantity": {
                "count": 1,
                "row_indexes": [2],
                "source_row_numbers": [5],
            }
        },
        "duplicate_rows": {
            "count": 1,
            "row_indexes": [[1, 3]],
            "source_row_numbers": [[4, 6]],
        },
        "inconsistent_values": {
            "Revenue": {
                "expected_type": "numeric",
                "values": [
                    {
                        "row_index": 4,
                        "source_row": 7,
                        "value": "unknown",
                    }
                ],
            }
        },
    }

    recommendations = recommend_cleaning_actions(report)

    assert recommendations[0]["affected_source_rows"] == [5]
    assert recommendations[1]["affected_source_rows"] == [4, 6]
    assert recommendations[2]["affected_source_rows"] == [7]

def test_recommender_works_with_actual_detector_output():
    columns = ["Product", "Quantity"]

    rows = [
        {"Product": "A", "Quantity": 10},
        {"Product": "A", "Quantity": 10},
        {"Product": "B", "Quantity": None},
        {"Product": "C", "Quantity": "unknown"},
    ]

    source_rows = [4, 5, 6, 7]

    report = detect_data_quality(
        columns,
        rows,
        source_row_numbers=source_rows,
    )

    recommendations = recommend_cleaning_actions(report)

    assert len(recommendations) == 3

    issue_types = [
        item["issue_type"] for item in recommendations
    ]

    assert issue_types == [
        "missing_values",
        "duplicate_rows",
        "inconsistent_values",
    ]

    assert recommendations[0]["affected_source_rows"] == [6]
    assert recommendations[1]["affected_source_rows"] == [4, 5]
    assert recommendations[2]["affected_source_rows"] == [7]

def test_missing_value_recommendation_includes_treatment_options():
    report = {
        "missing_values": {
            "Amount": {
                "count": 1,
                "row_indexes": [2],
                "source_row_numbers": [4],
            }
        },
        "duplicate_rows": {
            "count": 0,
            "row_indexes": [],
            "source_row_numbers": [],
        },
        "inconsistent_values": {},
    }

    rows = [
        {"Amount": 100},
        {"Amount": None},
        {"Amount": 200},
        {"Amount": 300},
    ]

    recommendations = recommend_cleaning_actions(report, rows)

    recommendation = recommendations[0]

    assert recommendation["column"] == "Amount"
    assert recommendation["treatment_options"] is not None

    option_ids = [
        option["option_id"]
        for option in recommendation["treatment_options"]["options"]
    ]

    assert "mean" in option_ids
    assert "median" in option_ids
    assert "custom" in option_ids
    assert "leave_unchanged" in option_ids
