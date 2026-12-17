
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import Workbook

from engine.ingest.excel_metadata import read_merged_ranges
from engine.ingest.sheet_profiler import profile_workbook



from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import Workbook

from engine.ingest.excel_metadata import read_merged_ranges
from engine.ingest.sheet_profiler import profile_workbook


def test_read_merged_ranges():

    with TemporaryDirectory() as temp_dir:

        file_path = Path(temp_dir) / "sample.xlsx"

        # Create a temporary test workbook.
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "Sales"

        worksheet.merge_cells("A1:D1")
        worksheet["A1"] = "Monthly Sales Report"

        worksheet.merge_cells("A3:A4")
        worksheet["A3"] = "Description"

        worksheet["A6"] = "Date"
        worksheet["B6"] = "Revenue"

        workbook.save(file_path)
        workbook.close()

        # Inspect its merged-cell metadata.
        result = read_merged_ranges(str(file_path))

        assert result["Sales"] == ["A1:D1", "A3:A4"]

        print("Merged-cell metadata test passed!")
        print(result)


def test_merged_ranges_in_profile_workbook():

    with TemporaryDirectory() as temp_dir:

        file_path = Path(temp_dir) / "profile_test.xlsx"

        # Create a workbook with merged contextual cells.
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "Sales"

        worksheet.merge_cells("A1:D1")
        worksheet["A1"] = "Monthly Sales Report"

        worksheet.merge_cells("A3:A4")
        worksheet["A3"] = "Description"

        # Add a normal table.
        worksheet["A6"] = "Date"
        worksheet["B6"] = "Product"
        worksheet["C6"] = "Quantity"
        worksheet["D6"] = "Revenue"

        worksheet.append(["", "", "", ""])
        worksheet.append(["2026-12-01", "Laptop", 5, 250000])

        workbook.save(file_path)
        workbook.close()

        # Run the complete workbook profiling pipeline.
        profiles = profile_workbook(str(file_path))

        sales_profile = next(
            profile for profile in profiles
            if profile.sheet_name == "Sales"
        )

        candidates = sales_profile.context_candidates

        # Verify the merged title.
        title_candidate = next(
            candidate for candidate in candidates
            if candidate["row"] == 1
        )

        assert title_candidate["values"] == [
            "Monthly Sales Report"
        ]

        assert title_candidate["merged_ranges"] == ["A1:D1"]

        # Verify the vertically merged description.
        description_candidate = next(
            candidate for candidate in candidates
            if candidate["row"] == 3
        )

        assert description_candidate["merged_ranges"] == ["A3:A4"]

        print("Merged-cell profiling integration test passed!")
        print("Context candidates:", candidates)


if __name__ == "__main__":
    test_read_merged_ranges()
    test_merged_ranges_in_profile_workbook()
