
from copy import deepcopy
from typing import Any


def initialize_history() -> dict[str, list[dict[str, Any]]]:
    """
    Initialize empty operation history.

    The current working dataset is maintained separately
    by the session manager.
    """
    return {
        "past": [],
        "future": []
    }


def _create_snapshot(
    rows: list,
    source_row_numbers: list
) -> dict[str, list]:
    """
    Create an independent snapshot of a dataset state.
    """
    if not isinstance(rows, list):
        raise ValueError("Rows must be a list.")

    if not isinstance(source_row_numbers, list):
        raise ValueError("Source row numbers must be a list.")

    if len(rows) != len(source_row_numbers):
        raise ValueError(
            "Rows and source row numbers must have equal lengths."
        )

    return {
        "rows": deepcopy(rows),
        "source_row_numbers": deepcopy(source_row_numbers)
    }


def record_operation(
    history: dict,
    current_rows: list,
    current_source_row_numbers: list,
) -> dict:
    """
    Save the current state before a new operation.

    A new operation clears the future history because
    the user has created a new history branch.
    """
    snapshot = _create_snapshot(
        current_rows,
        current_source_row_numbers
    )

    updated_history = deepcopy(history)

    updated_history["past"].append(snapshot)
    updated_history["future"] = []

    return updated_history


def undo(
    history: dict,
    current_rows: list,
    current_source_row_numbers: list,
):
    """
    Restore the previous dataset state.

    Returns:
        (updated_history, restored_state)
        or None when Undo is unavailable.
    """
    if not history["past"]:
        return None

    updated_history = deepcopy(history)

    current_snapshot = _create_snapshot(
        current_rows,
        current_source_row_numbers
    )

    restored_state = updated_history["past"].pop()
    updated_history["future"].append(current_snapshot)

    return updated_history, restored_state


def redo(
    history: dict,
    current_rows: list,
    current_source_row_numbers: list,
):
    """
    Restore the next dataset state.

    Returns:
        (updated_history, restored_state)
        or None when Redo is unavailable.
    """
    if not history["future"]:
        return None

    updated_history = deepcopy(history)

    current_snapshot = _create_snapshot(
        current_rows,
        current_source_row_numbers
    )

    restored_state = updated_history["future"].pop()
    updated_history["past"].append(current_snapshot)

    return updated_history, restored_state
