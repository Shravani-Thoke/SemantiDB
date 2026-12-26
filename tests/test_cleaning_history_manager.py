
from engine.cleaning.history_manager import (
    initialize_history,
    record_operation,
    undo,
    redo,
)


def test_initialize_history():
    history = initialize_history()

    assert history == {
        "past": [],
        "future": []
    }


def test_record_operation():
    history = initialize_history()

    rows = [{"Product": "Laptop"}]
    source_rows = [2]

    updated = record_operation(
        history,
        rows,
        source_rows
    )

    assert len(updated["past"]) == 1
    assert updated["future"] == []
    assert updated["past"][0]["rows"] == rows


def test_undo_restores_previous_state():
    history = initialize_history()

    original = [{"Revenue": 100}]
    cleaned = [{"Revenue": 200}]

    history = record_operation(history, original, [2])

    result = undo(history, cleaned, [2])

    updated_history, restored = result

    assert restored["rows"] == original
    assert updated_history["future"][0]["rows"] == cleaned
    assert updated_history["past"] == []


def test_redo_restores_cleaned_state():
    history = initialize_history()

    original = [{"Revenue": 100}]
    cleaned = [{"Revenue": 200}]

    history = record_operation(history, original, [2])
    history, _ = undo(history, cleaned, [2])

    result = redo(history, original, [2])

    updated_history, restored = result

    assert restored["rows"] == cleaned
    assert updated_history["past"][0]["rows"] == original
    assert updated_history["future"] == []


def test_new_operation_clears_redo_history():
    history = initialize_history()

    original = [{"Revenue": 100}]
    cleaned = [{"Revenue": 200}]
    alternative = [{"Revenue": 300}]

    history = record_operation(history, original, [2])
    history, _ = undo(history, cleaned, [2])

    updated = record_operation(history, original, [2])

    assert updated["future"] == []
    assert len(updated["past"]) == 1


def test_undo_unavailable():
    history = initialize_history()

    assert undo(history, [{"Revenue": 100}], [2]) is None


def test_redo_unavailable():
    history = initialize_history()

    assert redo(history, [{"Revenue": 100}], [2]) is None


def test_source_row_mapping_is_restored():
    history = initialize_history()

    original = [{"Product": "Laptop"}, {"Product": "Mouse"}]
    original_source_rows = [2, 3]

    cleaned = [{"Product": "Laptop"}]
    cleaned_source_rows = [2]

    history = record_operation(
        history,
        original,
        original_source_rows
    )

    result = undo(history, cleaned, cleaned_source_rows)
    _, restored = result

    assert restored["rows"] == original
    assert restored["source_row_numbers"] == original_source_rows
