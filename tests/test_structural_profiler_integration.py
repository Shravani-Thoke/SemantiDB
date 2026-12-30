
from datetime import date

import pytest

from engine.storage.duckdb_manager import DuckDBManager
from engine.semantic.structural_profiler import profile_table


@pytest.fixture
def storage(tmp_path):
    return DuckDBManager(
        database_path=tmp_path / "structural_test.duckdb"
    )


def test_profiles_numeric_columns(storage):
    storage.load_dataset(
        table_name="sales_data",
        columns=["Revenue"],
        rows=[
            {"Revenue": 100.0},
            {"Revenue": -50.0},
            {"Revenue": 200.0},
            {"Revenue": None},
        ],
        dataset_id="test_numeric",
        working_version=1,
    )

    result = profile_table(storage, "sales_data")
    evidence = result["columns"]["Revenue"]["evidence"]

    assert evidence["row_count"] == 4
    assert evidence["non_null_count"] == 3
    assert evidence["n_unique"] == 3
    assert evidence["unique_ratio"] == 1.0
    assert evidence["missing_ratio"] == 0.25
    assert evidence["minimum"] == -50.0
    assert evidence["maximum"] == 200.0
    assert evidence["share_negative"] == pytest.approx(1 / 3)


def test_profiles_text_and_leading_zeros(storage):
    storage.load_dataset(
        table_name="product_data",
        columns=["ProductCode"],
        rows=[
            {"ProductCode": "00125"},
            {"ProductCode": "T001"},
            {"ProductCode": "S010"},
        ],
        dataset_id="test_text",
        working_version=1,
    )

    result = profile_table(storage, "product_data")
    evidence = result["columns"]["ProductCode"]["evidence"]

    assert evidence["row_count"] == 3
    assert evidence["non_null_count"] == 3
    assert evidence["n_unique"] == 3
    assert evidence["leading_zeros"] is True
    assert evidence["average_text_length"] == pytest.approx(13/3)


def test_profiles_empty_table(storage):
    storage.load_dataset(
        table_name="empty_data",
        columns=["Revenue"],
        rows=[],
        dataset_id="test_empty",
        working_version=0,
    )

    result = profile_table(storage, "empty_data")
    evidence = result["columns"]["Revenue"]["evidence"]

    assert evidence["row_count"] == 0
    assert evidence["non_null_count"] == 0
    assert evidence["n_unique"] == 0
    assert evidence["unique_ratio"] == 0
    assert evidence["missing_ratio"] == 0
    assert evidence["minimum"] is None
    assert evidence["maximum"] is None


def test_profiles_null_only_column(storage):
    storage.load_dataset(
        table_name="null_data",
        columns=["Revenue"],
        rows=[
            {"Revenue": None},
            {"Revenue": None},
            {"Revenue": None},
        ],
        dataset_id="test_null",
        working_version=0,
    )

    result = profile_table(storage, "null_data")
    evidence = result["columns"]["Revenue"]["evidence"]

    assert evidence["row_count"] == 3
    assert evidence["non_null_count"] == 0
    assert evidence["n_unique"] == 0
    assert evidence["missing_ratio"] == 1.0
    assert evidence["minimum"] is None
    assert evidence["maximum"] is None


def test_profiles_date_column(storage):
    storage.load_dataset(
        table_name="date_data",
        columns=["OrderDate"],
        rows=[
            {"OrderDate": date(2026, 12, 1)},
            {"OrderDate": date(2026, 12, 2)},
            {"OrderDate": date(2026, 12, 3)},
        ],
        dataset_id="test_dates",
        working_version=1,
    )

    result = profile_table(storage, "date_data")
    evidence = result["columns"]["OrderDate"]["evidence"]

    assert evidence["row_count"] == 3
    assert evidence["minimum"] == "2026-12-01"
    assert evidence["maximum"] == "2026-12-03"


def test_profiles_constant_column(storage):
    storage.load_dataset(
        table_name="constant_data",
        columns=["Status"],
        rows=[
            {"Status": "Active"},
            {"Status": "Active"},
            {"Status": "Active"},
        ],
        dataset_id="test_constant",
        working_version=1,
    )

    result = profile_table(storage, "constant_data")
    evidence = result["columns"]["Status"]["evidence"]

    assert evidence["n_unique"] == 1
    assert evidence["unique_ratio"] == pytest.approx(1 / 3)
    assert evidence["minimum"] == "Active"
    assert evidence["maximum"] == "Active"


def test_profiles_sequential_numeric_column(storage):
    storage.load_dataset(
        table_name="sequence_data",
        columns=["SequenceNumber"],
        rows=[
            {"SequenceNumber": 1},
            {"SequenceNumber": 2},
            {"SequenceNumber": 3},
            {"SequenceNumber": 4},
        ],
        dataset_id="test_sequence",
        working_version=1,
    )

    result = profile_table(storage, "sequence_data")
    evidence = result["columns"]["SequenceNumber"]["evidence"]

    assert evidence["integer_valued"] is True
    assert evidence["sequential"] == pytest.approx(1.0)


def test_profiler_does_not_change_dataset(storage):
    storage.load_dataset(
        table_name="read_only_data",
        columns=["Revenue"],
        rows=[
            {"Revenue": 100},
            {"Revenue": 200},
        ],
        dataset_id="test_read_only",
        working_version=1,
    )

    before = storage.get_table_info("read_only_data")

    profile_table(storage, "read_only_data")

    after = storage.get_table_info("read_only_data")

    assert after == before

def test_word_count_handles_repeated_whitespace(storage):
    storage.load_dataset(
        table_name="description_data",
        columns=["Description"],
        rows=[
            {"Description": "Laptop    Pro"},
            {"Description": "Wireless\tMouse"},
            {"Description": "  Gaming   Keyboard  "},
            {"Description": "   "},
        ],
        dataset_id="test_word_count",
        working_version=1,
    )

    result = profile_table(storage, "description_data")
    evidence = result["columns"]["Description"]["evidence"]

    assert evidence["average_word_count"] == pytest.approx(1.5)

def test_sequential_score_is_none_for_fractional_values(storage):
    storage.load_dataset(
        table_name="fractional_data",
        columns=["Value"],
        rows=[
            {"Value": 1.0},
            {"Value": 1.5},
            {"Value": 2.0},
        ],
        dataset_id="test_fractional",
        working_version=1,
    )

    result = profile_table(storage, "fractional_data")
    evidence = result["columns"]["Value"]["evidence"]

    assert evidence["integer_valued"] is False
    assert evidence["sequential"] is None

def test_profiles_time_column(storage):
    from datetime import time

    storage.load_dataset(
        table_name="time_data",
        columns=["StartTime"],
        rows=[
            {"StartTime": time(9, 0)},
            {"StartTime": time(12, 30)},
            {"StartTime": time(18, 0)},
        ],
        dataset_id="test_time",
        working_version=1,
    )

    result = profile_table(storage, "time_data")
    evidence = result["columns"]["StartTime"]["evidence"]

    assert evidence["minimum"] == "09:00:00"
    assert evidence["maximum"] == "18:00:00"

def test_profiles_time_column(storage):
    from datetime import time

    storage.load_dataset(
        table_name="time_data",
        columns=["StartTime"],
        rows=[
            {"StartTime": time(9, 0)},
            {"StartTime": time(12, 30)},
            {"StartTime": time(18, 0)},
        ],
        dataset_id="test_time",
        working_version=1,
    )

    result = profile_table(storage, "time_data")
    evidence = result["columns"]["StartTime"]["evidence"]

    assert evidence["minimum"] == "09:00:00"
    assert evidence["maximum"] == "18:00:00"

def test_profiles_interval_column(storage):
    from datetime import timedelta

    storage.load_dataset(
        table_name="interval_data",
        columns=["Duration"],
        rows=[
            {"Duration": timedelta(hours=1)},
            {"Duration": timedelta(hours=2)},
            {"Duration": timedelta(hours=3)},
        ],
        dataset_id="test_interval",
        working_version=1,
    )

    result = profile_table(storage, "interval_data")
    evidence = result["columns"]["Duration"]["evidence"]

    assert isinstance(evidence["minimum"], str)
    assert isinstance(evidence["maximum"], str)

def test_profiles_blob_column_without_exposing_binary_values(storage):
    storage.load_dataset(
        table_name="blob_data",
        columns=["Payload"],
        rows=[
            {"Payload": b"\x00\x01"},
            {"Payload": b"\x02\x03"},
        ],
        dataset_id="test_blob",
        working_version=1,
    )

    result = profile_table(storage, "blob_data")
    evidence = result["columns"]["Payload"]["evidence"]

    assert evidence["minimum"] is None
    assert evidence["maximum"] is None

def test_profiles_boolean_column(storage):
    storage.load_dataset(
        table_name="boolean_data",
        columns=["IsActive"],
        rows=[
            {"IsActive": False},
            {"IsActive": True},
            {"IsActive": True},
        ],
        dataset_id="test_boolean",
        working_version=1,
    )

    result = profile_table(storage, "boolean_data")
    evidence = result["columns"]["IsActive"]["evidence"]

    assert evidence["minimum"] == "false"
    assert evidence["maximum"] == "true"

def test_profiles_decimal_range_values(storage):
    from decimal import Decimal

    storage.load_dataset(
        table_name="decimal_data",
        columns=["Revenue"],
        rows=[
            {"Revenue": Decimal("125.50")},
            {"Revenue": Decimal("250.75")},
        ],
        dataset_id="test_decimal",
        working_version=1,
    )

    result = profile_table(storage, "decimal_data")
    evidence = result["columns"]["Revenue"]["evidence"]

    assert evidence["minimum"] == pytest.approx(125.50)
    assert evidence["maximum"] == pytest.approx(250.75)

def test_word_count_handles_tabs_newlines_and_whitespace_only(storage):
    storage.load_dataset(
        table_name="whitespace_data",
        columns=["Description"],
        rows=[
            {"Description": "Laptop\tPro\nEdition"},
            {"Description": "Wireless\nMouse"},
            {"Description": "\t\n  "},
        ],
        dataset_id="test_whitespace",
        working_version=1,
    )

    result = profile_table(storage, "whitespace_data")
    evidence = result["columns"]["Description"]["evidence"]

    assert evidence["average_word_count"] == pytest.approx(5 / 3)    

    