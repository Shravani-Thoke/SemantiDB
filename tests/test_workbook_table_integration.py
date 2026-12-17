
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import Workbook

from engine.ingest.sheet_profiler import profile_workbook



def mock_classify_candidates(rows, candidates, confirmed_header_rows=None):
    """Deterministic stand-in for Ollama during integration tests."""
    classifications = {}

    for index, candidate in enumerate(candidates):
        candidate_id = f"candidate_{index + 1}"

        is_header = (
            confirmed_header_rows is None
            or candidate["header_row"] in confirmed_header_rows
        )

        classifications[candidate_id] = type(
            "Classification",
            (),
            {
                "classification": (
                    "table_header" if is_header else "ambiguous"
                ),
                "confidence": "high" if is_header else "medium",
                "reason": (
                    "Integration test header"
                    if is_header
                    else "Integration test ambiguous candidate"
                ),
            },
        )()

    return {
        "success": True,
        "candidates": candidates,
        "classifications": classifications,
        "warning": None,
    }

def create_workbook(path, sheets):
    workbook = Workbook()
    workbook.remove(workbook.active)

    for sheet_name, rows in sheets.items():
        worksheet = workbook.create_sheet(sheet_name)

        for row in rows:
            worksheet.append(row)

    workbook.save(path)


def get_profile(profiles, sheet_name):
    return next(
        profile for profile in profiles
        if profile.sheet_name == sheet_name
    )


def test_side_by_side_tables():
    with TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "side_by_side.xlsx"

        create_workbook(path, {
            "Sales": [
                ["Date", "Product", "Revenue", None, "Region", "Orders"],
                ["2026-01-01", "Laptop", 50000, None, "Pune", 10],
                ["2026-01-02", "Mobile", 30000, None, "Mumbai", 15],
                ["2026-01-03", "Tablet", 20000, None, "Delhi", 8],
            ]
        })

        with patch(
            "engine.ingest.sheet_profiler.classify_candidates",
            side_effect=mock_classify_candidates,
        ):
            profiles = profile_workbook(path)

        profile = get_profile(profiles, "Sales")

        assert len(profile.table_candidates) == 2
        assert len(profile.table_regions) == 2

        assert profile.table_regions[0].column_indexes == [0, 1, 2]
        assert profile.table_regions[1].column_indexes == [4, 5]

        print("Side-by-side integration test passed!")


def test_vertically_stacked_tables():
    with TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "vertical.xlsx"

        create_workbook(path, {
            "Sales": [
                ["Date", "Product", "Revenue"],
                ["2026-01-01", "Laptop", 50000],
                ["2026-01-02", "Mobile", 30000],
                [None, None, None],
                ["Region", "Orders", "Manager"],
                ["Pune", 10, "Asha"],
                ["Mumbai", 15, "Riya"],
            ]
        })

        with patch(
            "engine.ingest.sheet_profiler.classify_candidates",
            side_effect=mock_classify_candidates,
        ):
            profiles = profile_workbook(path)

        profile = get_profile(profiles, "Sales")

        assert len(profile.table_regions) == 2

        assert profile.table_regions[0].header_row == 1
        assert profile.table_regions[0].first_data_row == 2
        assert profile.table_regions[0].last_data_row == 3

        assert profile.table_regions[1].header_row == 5
        assert profile.table_regions[1].first_data_row == 6
        assert profile.table_regions[1].last_data_row == 7

        print("Vertically stacked integration test passed!")


def test_title_and_description_above_table():
    with TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "title_description.xlsx"

        create_workbook(path, {
            "Sales": [
                ["Monthly Sales Report"],
                ["Company: ABC Enterprises"],
                [None],
                ["Date", "Product", "Revenue"],
                ["2026-01-01", "Laptop", 50000],
                ["2026-01-02", "Mobile", 30000],
            ]
        })

        with patch(
            "engine.ingest.sheet_profiler.classify_candidates",
            side_effect=mock_classify_candidates,
        ):
            profiles = profile_workbook(path)

        profile = get_profile(profiles, "Sales")

        assert len(profile.table_regions) == 1
        assert profile.table_regions[0].header_row == 4
        assert profile.table_regions[0].first_data_row == 5
        assert profile.table_regions[0].last_data_row == 6

        assert len(profile.context_candidates) >= 2

        print("Title and description integration test passed!")



def test_all_text_table():
    with TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "all_text.xlsx"

        create_workbook(path, {
            "Customers": [
                ["Customer", "City", "Segment"],
                ["Asha", "Pune", "Retail"],
                ["Riya", "Mumbai", "Corporate"],
                ["Neha", "Delhi", "Retail"],
                ["Kabir", "Nashik", "Corporate"],
            ]
        })

        with patch(
            "engine.ingest.sheet_profiler.classify_candidates",
            side_effect=lambda rows, candidates: mock_classify_candidates(
                rows, candidates, confirmed_header_rows={1}
            ),
        ):
            profiles = profile_workbook(path)

        profile = get_profile(profiles, "Customers")

        print("Detected candidates:", profile.table_candidates)
        print("Detected regions:", profile.table_regions)

        assert len(profile.table_regions) == 1
        assert profile.table_regions[0].header_row == 1
        assert profile.table_regions[0].first_data_row == 2
        assert profile.table_regions[0].last_data_row == 5

        print("All-text table integration test passed!")


if __name__ == "__main__":
    test_side_by_side_tables()
    test_vertically_stacked_tables()
    test_title_and_description_above_table()
    test_all_text_table()

    print("\nAll workbook integration tests passed!")
