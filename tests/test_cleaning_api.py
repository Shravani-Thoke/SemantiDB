
from fastapi.testclient import TestClient

from api.main import app
from api.routes import cleaning


class FakeSessionManager:
    def __init__(self):
        self.states = {}

    def get_or_create_working_state(
        self,
        dataset_id,
        selection,
        initial_rows,
        source_row_numbers,
    ):
        import copy

        import hashlib
        import json

        selection_key = hashlib.sha256(
            json.dumps(
                selection,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

        key = (dataset_id, selection_key)

        if key not in self.states:
            self.states[key] = {
                "dataset_id": dataset_id,
                "selection": copy.deepcopy(selection),
                "version": 0,
                "rows": copy.deepcopy(initial_rows),
                "source_row_numbers": copy.deepcopy(
                    source_row_numbers
                ),
                "history": {
                    "past": [],
                    "future": []
                }
            }

        return copy.deepcopy(self.states[key])

    def save_working_state(self, dataset_id, selection, state):
        import copy
        import hashlib
        import json

        selection_key = hashlib.sha256(
            json.dumps(
                selection,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

        key = (dataset_id, selection_key)
        self.states[key] = copy.deepcopy(state)

def test_cleaning_recommendations_success(monkeypatch):
    dataset_id = "test-dataset"

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": [
                    {"Product": "Laptop", "Revenue": "1000"},
                    {"Product": "Mouse", "Revenue": ""},
                    {"Product": "Keyboard", "Revenue": "500"},
                ],
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )

    monkeypatch.setattr(
    cleaning,
    "session_manager",
    FakeSessionManager(),
)

    client = TestClient(app)

    response = client.post(
        f"/api/cleaning/{dataset_id}/recommendations",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["dataset_id"] == dataset_id
    assert data["filename"] == "sample.csv"
    assert data["row_count"] == 3
    assert data["columns"] == ["Product", "Revenue"]

    assert "quality_report" in data
    assert "recommendations" in data

    assert "Revenue" in data["quality_report"]["missing_values"]

    missing_recommendation = next(
        item for item in data["recommendations"]
        if item["issue_type"] == "missing_values"
    )

    assert missing_recommendation["column"] == "Revenue"
    assert missing_recommendation["affected_source_rows"] == [3]


def test_cleaning_recommendations_rejects_invalid_selection(monkeypatch):
    def fake_get_selected_table_data(dataset_id, selection):
        from fastapi import HTTPException
        raise HTTPException(
            status_code=400,
            detail="Selected table does not match a detected table.",
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
    cleaning,
    "session_manager",
    FakeSessionManager(),
)

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/recommendations",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
        },
    )

    assert response.status_code == 400
    assert "does not match" in response.json()["detail"]


def test_cleaning_recommendations_missing_session(monkeypatch):
    def fake_get_selected_table_data(dataset_id, selection):
        from fastapi import HTTPException
        raise HTTPException(
            status_code=404,
            detail="Dataset session not found or expired.",
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )

    monkeypatch.setattr(
    cleaning,
    "session_manager",
    FakeSessionManager(),
)

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/unknown-dataset/recommendations",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
        },
    )

    assert response.status_code == 404
    assert "not found or expired" in response.json()["detail"]

def test_cleaning_preview_success(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
    cleaning,
    "session_manager",
    FakeSessionManager(),
)

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/preview",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "approvals": [
                {
                    "recommendation_id": "missing:Revenue",
                    "approved": True,
                    "treatment": "mean",
                }
            ],
        },
    )

    
    assert response.status_code == 200

    data = response.json()

    assert data["original_row_count"] == 3
    assert data["proposed_row_count"] == 3

    assert len(data["changed_cells"]) == 1
    assert data["changed_cells"][0]["column"] == "Revenue"
    assert data["changed_cells"][0]["row_index"] == 1
    assert data["changed_cells"][0]["before"] == ""
    assert data["changed_cells"][0]["after"] == 750

    assert data["proposed_cleaned_table"][1]["Revenue"] == 750

    # Original input must remain unchanged.
    assert original_rows[1]["Revenue"] == ""

def test_cleaning_preview_approved_duplicate_removal(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        FakeSessionManager(),
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/preview",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "approvals": [
                {
                    "recommendation_id": "duplicates:1-2",
                    "approved": True,
                    "treatment": "remove_duplicates",
                }
            ],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["original_row_count"] == 3
    assert data["proposed_row_count"] == 2
    assert len(data["removed_rows"]) == 1

    assert data["proposed_cleaned_table"] == [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    assert data["audit_log"][0]["treatment"] == "remove_duplicates"

    # Original input must remain unchanged.
    assert len(original_rows) == 3

def test_cleaning_preview_leave_unchanged(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,   
        "session_manager",
        FakeSessionManager(),
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/preview",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "approvals": [
                {
                    "recommendation_id": "missing:Revenue",
                    "approved": True,
                    "treatment": "leave_unchanged",
                }
            ],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["changed_cells"] == []
    assert data["removed_rows"] == []
    assert data["audit_log"] == []
    assert data["proposed_cleaned_table"] == original_rows

    # Original input must remain unchanged.
    assert original_rows[1]["Revenue"] == ""

def test_cleaning_preview_rejects_unknown_recommendation(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        FakeSessionManager(),
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/preview",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "approvals": [
                {
                    "recommendation_id": "missing:UnknownColumn",
                    "approved": True,
                    "treatment": "mean",
                }
            ],
        },
    )

    assert response.status_code == 400
    assert "Unknown recommendation ID" in response.json()["detail"]

    # Invalid approval must not modify original data.
    assert original_rows[1]["Revenue"] == ""


def test_cleaning_preview_does_not_persist_changes(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/preview",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "approvals": [
                {
                    "recommendation_id": "missing:Revenue",
                    "approved": True,
                    "treatment": "mean",
                }
            ],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["proposed_cleaned_table"][1]["Revenue"] == 750

    # Preview must not modify the stored working state.
    state = next(iter(fake_manager.states.values()))

    assert state["rows"][1]["Revenue"] == ""
    assert state["version"] == 0


def test_recommendations_use_existing_working_copy(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    selection = {
        "sheet_name": "Sheet1",
        "header_row": 1,
        "column_indexes": [0, 1],
    }

    fake_manager.get_or_create_working_state(
        dataset_id="test-dataset",
        selection=selection,
        initial_rows=[
            {"Product": "Laptop", "Revenue": 1000},
            {"Product": "Mouse", "Revenue": 750},
            {"Product": "Keyboard", "Revenue": 500},
        ],
        source_row_numbers=[2, 3, 4],
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/recommendations",
        json=selection,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["row_count"] == 3
    assert data["quality_report"]["missing_values"] == {}

def test_cleaning_apply_persists_approved_changes(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/apply",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "expected_working_version": 0,
            "approvals": [
                {
                    "recommendation_id": "missing:Revenue",
                    "approved": True,
                    "treatment": "mean",
                }
            ],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["applied"] is True
    assert data["working_version"] == 1
    assert data["row_count"] == 3

    state = next(iter(fake_manager.states.values()))

    assert state["rows"][1]["Revenue"] == 750
    assert state["source_row_numbers"] == [2, 3, 4]
    assert state["version"] == 1

    # Uploaded source must remain unchanged.
    assert original_rows[1]["Revenue"] == ""

    state = next(iter(fake_manager.states.values()))

    assert len(state["history"]["past"]) == 1
    assert state["history"]["future"] == []

    assert state["history"]["past"][0]["rows"] == original_rows

    assert (
        state["history"]["past"][0]["source_row_numbers"]
        == [2, 3, 4]
    )

def test_cleaning_apply_duplicate_removal_preserves_source_rows(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 500},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/apply",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "expected_working_version": 0,
            "approvals": [
                {
                    "recommendation_id": "duplicates:1-2",
                    "approved": True,
                    "treatment": "remove_duplicates",
                }
            ],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["working_version"] == 1
    assert data["row_count"] == 2

    state = next(iter(fake_manager.states.values()))

    assert len(state["rows"]) == 2
    assert state["source_row_numbers"] == [2, 4]

    assert data["audit_log"][0]["affected_source_rows"] == [3]

    # Original uploaded data remains intact.
    assert len(original_rows) == 3

    state = next(iter(fake_manager.states.values()))

    assert len(state["history"]["past"]) == 1

    previous_state = state["history"]["past"][0]

    assert len(previous_state["rows"]) == 3
    assert previous_state["source_row_numbers"] == [2, 3, 4]

    assert len(state["rows"]) == 2
    assert state["source_row_numbers"] == [2, 4]

def test_cleaning_apply_rejects_stale_version(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/apply",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "expected_working_version": 5,
            "approvals": [
                {
                    "recommendation_id": "missing:Revenue",
                    "approved": True,
                    "treatment": "mean",
                }
            ],
        },
    )

    assert response.status_code == 409

    state = next(iter(fake_manager.states.values()))

    assert state["version"] == 0
    assert state["rows"][1]["Revenue"] == ""

def test_cleaning_apply_rejects_unknown_recommendation(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/apply",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "expected_working_version": 0,
            "approvals": [
                {
                    "recommendation_id": "missing:UnknownColumn",
                    "approved": True,
                    "treatment": "mean",
                }
            ],
        },
    )

    assert response.status_code == 400

    state = next(iter(fake_manager.states.values()))

    assert state["version"] == 0
    assert state["rows"][1]["Revenue"] == ""


def test_cleaning_apply_serializes_concurrent_requests(monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    # Track when the second request attempts to obtain the lock.
    original_get_apply_lock = cleaning._get_apply_lock

    second_lock_attempt = threading.Event()
    attempt_guard = threading.Lock()
    attempt_count = 0

    def tracked_get_apply_lock(dataset_id, selection):
        nonlocal attempt_count

        with attempt_guard:
            attempt_count += 1

            if attempt_count == 2:
                second_lock_attempt.set()

        return original_get_apply_lock(dataset_id, selection)

    monkeypatch.setattr(
        cleaning,
        "_get_apply_lock",
        tracked_get_apply_lock,
    )

    # Pause the first execution until the second request
    # has attempted to acquire the same lock.
    original_execute = cleaning.execute_cleaning_actions

    execute_calls = 0
    execute_guard = threading.Lock()

    def controlled_execute(rows, recommendations, approvals):
        nonlocal execute_calls

        with execute_guard:
            execute_calls += 1
            call_number = execute_calls

        if call_number == 1:
            assert second_lock_attempt.wait(timeout=5)

        return original_execute(rows, recommendations, approvals)

    monkeypatch.setattr(
        cleaning,
        "execute_cleaning_actions",
        controlled_execute,
    )

    client = TestClient(app)

    payload = {
        "sheet_name": "Sheet1",
        "header_row": 1,
        "column_indexes": [0, 1],
        "expected_working_version": 0,
        "approvals": [
            {
                "recommendation_id": "missing:Revenue",
                "approved": True,
                "treatment": "mean",
            }
        ],
    }

    url = "/api/cleaning/concurrency-dataset/apply"

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_request = executor.submit(
            client.post,
            url,
            json=payload,
        )

        second_request = executor.submit(
            client.post,
            url,
            json=payload,
        )

        responses = [
            first_request.result(timeout=10),
            second_request.result(timeout=10),
        ]

    statuses = sorted(
        response.status_code for response in responses
    )

    assert statuses == [200, 409]

    # Only one request should execute the cleaning operation.
    assert execute_calls == 1

    state = next(iter(fake_manager.states.values()))

    assert state["version"] == 1
    assert state["rows"][1]["Revenue"] == 750
    assert state["source_row_numbers"] == [2, 3, 4]


def test_cleaning_reset_restores_original_data_and_clears_history(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]
    original_source_rows = [2, 3, 4]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": original_source_rows,
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    client = TestClient(app)

    selection = {
        "sheet_name": "Sheet1",
        "header_row": 1,
        "column_indexes": [0, 1],
    }

    # First, apply a cleaning operation.
    apply_response = client.post(
        "/api/cleaning/test-dataset/apply",
        json={
            **selection,
            "expected_working_version": 0,
            "approvals": [
                {
                    "recommendation_id": "missing:Revenue",
                    "approved": True,
                    "treatment": "mean",
                }
            ],
        },
    )

    assert apply_response.status_code == 200
    assert apply_response.json()["working_version"] == 1

    state = next(iter(fake_manager.states.values()))
    assert state["rows"][1]["Revenue"] == 750
    assert len(state["history"]["past"]) == 1

    # Now reset the working dataset.
    reset_response = client.post(
        "/api/cleaning/test-dataset/reset",
        json=selection,
    )

    assert reset_response.status_code == 200

    reset_data = reset_response.json()

    assert reset_data["reset"] is True
    assert reset_data["row_count"] == 3
    assert reset_data["working_version"] == 2

    # Original data must be restored.
    state = next(iter(fake_manager.states.values()))

    assert state["rows"] == original_rows
    assert state["source_row_numbers"] == original_source_rows
    assert state["version"] == 2

    # Both history stacks must be empty.
    assert state["history"]["past"] == []
    assert state["history"]["future"] == []

    # Undo must not be possible after Reset.
    undo_response = client.post(
        "/api/cleaning/test-dataset/undo",
        json=selection,
    )

    assert undo_response.status_code == 200
    assert undo_response.json()["undone"] is False

    # Redo must not be possible after Reset.
    redo_response = client.post(
        "/api/cleaning/test-dataset/redo",
        json=selection,
    )

    assert redo_response.status_code == 200
    assert redo_response.json()["redone"] is False

    # Reset must not modify the original uploaded data.
    assert original_rows[1]["Revenue"] == ""


def test_cleaning_reset_without_previous_changes(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": "1000"},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": "500"},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/reset",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["reset"] is True
    assert data["row_count"] == 3
    assert data["working_version"] == 1

    state = next(iter(fake_manager.states.values()))

    assert state["rows"] == original_rows
    assert state["source_row_numbers"] == [2, 3, 4]
    assert state["history"]["past"] == []
    assert state["history"]["future"] == []

def test_cleaning_validation_detects_remaining_issues(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": ""},
        {"Product": "Keyboard", "Revenue": 500},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/validate",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["validation_passed"] is False
    assert data["quality_report"]["missing_values"]["Revenue"]["count"] == 1
    assert data["quality_report"]["missing_values"]["Revenue"]["source_row_numbers"] == [3]
    assert data["working_version"] == 0
    assert data["row_count"] == 3

def test_cleaning_validation_passes_without_issues(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 750},
        {"Product": "Keyboard", "Revenue": 500},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/validate",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["validation_passed"] is True
    assert data["quality_report"]["missing_values"] == {}
    assert data["quality_report"]["duplicate_rows"]["count"] == 0
    assert data["quality_report"]["inconsistent_values"] == {}

def test_cleaning_validation_does_not_modify_working_state(monkeypatch):
    original_rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 750},
        {"Product": "Keyboard", "Revenue": 500},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 3,
                "source_row_numbers": [2, 3, 4],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning,
        "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning,
        "session_manager",
        fake_manager,
    )

    client = TestClient(app)

    selection = {
        "sheet_name": "Sheet1",
        "header_row": 1,
        "column_indexes": [0, 1],
    }

    response = client.post(
        "/api/cleaning/test-dataset/validate",
        json=selection,
    )

    assert response.status_code == 200

    state = next(iter(fake_manager.states.values()))

    assert state["rows"] == original_rows
    assert state["source_row_numbers"] == [2, 3, 4]
    assert state["version"] == 0
    assert state["history"]["past"] == []
    assert state["history"]["future"] == []

def test_cleaning_export_csv(monkeypatch):
    import csv
    import io

    original_rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 750},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 2,
                "source_row_numbers": [2, 3],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning, "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning, "session_manager", fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/export",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "format": "csv",
        },
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert 'filename="sample_cleaned.csv"' in response.headers[
        "content-disposition"
    ]

    exported_rows = list(
        csv.reader(io.StringIO(response.content.decode("utf-8-sig")))
    )

    assert exported_rows == [
        ["Product", "Revenue"],
        ["Laptop", "1000"],
        ["Mouse", "750"],
    ]

    state = next(iter(fake_manager.states.values()))

    assert state["version"] == 0
    assert state["rows"] == original_rows
    assert state["history"]["past"] == []

def test_cleaning_export_xlsx(monkeypatch):
    from io import BytesIO
    from openpyxl import load_workbook

    original_rows = [
        {"Product": "Laptop", "Revenue": 1000},
        {"Product": "Mouse", "Revenue": 750},
    ]

    fake_manager = FakeSessionManager()

    def fake_get_selected_table_data(dataset_id, selection):
        return (
            {"original_filename": "sample.csv"},
            {
                "column_names": ["Product", "Revenue"],
                "rows": original_rows,
                "row_count": 2,
                "source_row_numbers": [2, 3],
                "warnings": [],
            },
        )

    monkeypatch.setattr(
        cleaning, "get_selected_table_data",
        fake_get_selected_table_data,
    )
    monkeypatch.setattr(
        cleaning, "session_manager", fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/export",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "format": "xlsx",
        },
    )

    assert response.status_code == 200
    assert "spreadsheetml" in response.headers["content-type"]
    assert 'filename="sample_cleaned.xlsx"' in response.headers[
        "content-disposition"
    ]

    workbook = load_workbook(BytesIO(response.content))
    worksheet = workbook.active

    assert worksheet.title == "Sheet1"
    assert list(worksheet.values) == [
        ("Product", "Revenue"),
        ("Laptop", 1000),
        ("Mouse", 750),
    ]

def test_cleaning_export_rejects_invalid_format(monkeypatch):
    fake_manager = FakeSessionManager()

    monkeypatch.setattr(
        cleaning, "session_manager", fake_manager,
    )

    client = TestClient(app)

    response = client.post(
        "/api/cleaning/test-dataset/export",
        json={
            "sheet_name": "Sheet1",
            "header_row": 1,
            "column_indexes": [0, 1],
            "format": "pdf",
        },
    )

    assert response.status_code == 422