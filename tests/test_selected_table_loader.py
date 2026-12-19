
import csv

from openpyxl import Workbook

from engine.ingest.reader import load_selected_table


def test_load_complete_csv(tmp_path):
    path = tmp_path / "sales.csv"

    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["Date", "Product", "Revenue"])
        for index in range(1200):
            writer.writerow([f"2026-01-{index + 1}", f"Product {index}", index * 100])

    result = load_selected_table(
        file_path=str(path),
        header_row=1,
        column_indexes=[0, 1, 2],
    )

    assert result["row_count"] == 1200
    assert result["column_names"] == ["Date", "Product", "Revenue"]
    assert result["rows"][-1]["Revenue"] == "119900"


def test_load_selected_excel_table(tmp_path):
    path = tmp_path / "sales.xlsx"

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Sales"

    worksheet.append(["Date", "Product", "Revenue"])
    worksheet.append(["2026-01-01", "Laptop", 50000])
    worksheet.append(["2026-01-02", "Mouse", 10000])

    workbook.save(path)

    result = load_selected_table(
        file_path=str(path),
        sheet_name="Sales",
        header_row=1,
        column_indexes=[0, 1, 2],
    )

    assert result["row_count"] == 2
    assert result["rows"][0]["Product"] == "Laptop"
    assert result["rows"][1]["Revenue"] == 10000


def test_load_side_by_side_excel_table(tmp_path):
    path = tmp_path / "side_by_side.xlsx"

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Sales"

    worksheet.append(["Date", "Product", "Revenue", None, "Region", "Orders"])
    worksheet.append(["2026-01-01", "Laptop", 50000, None, "Pune", 10])
    worksheet.append(["2026-01-02", "Mouse", 10000, None, "Mumbai", 15])

    workbook.save(path)

    result = load_selected_table(
        file_path=str(path),
        sheet_name="Sales",
        header_row=1,
        column_indexes=[4, 5],
    )

    assert result["column_names"] == ["Region", "Orders"]
    assert result["row_count"] == 2
    assert result["rows"][0] == {"Region": "Pune", "Orders": 10}


def test_invalid_header_row(tmp_path):
    path = tmp_path / "sales.csv"
    path.write_text("Date,Product\n2026-01-01,Laptop\n", encoding="utf-8")

    try:
        load_selected_table(
            file_path=str(path),
            header_row=10,
            column_indexes=[0, 1],
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError for invalid header row")
def test_stop_before_next_vertical_table(tmp_path):
    path = tmp_path / "vertical.xlsx"

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Sales"

    worksheet.append(["Date", "Product", "Revenue"])
    worksheet.append(["2026-01-01", "Laptop", 50000])
    worksheet.append(["2026-01-02", "Mouse", 10000])
    worksheet.append([None, None, None])
    worksheet.append(["Region", "Orders", "Manager"])
    worksheet.append(["Pune", 10, "Asha"])

    workbook.save(path)

    result = load_selected_table(
        file_path=str(path),
        sheet_name="Sales",
        header_row=1,
        column_indexes=[0, 1, 2],
        stop_before_row=5,
    )

    assert result["row_count"] == 2
    assert result["rows"][-1]["Product"] == "Mouse"

def test_source_row_numbers_preserve_original_positions(tmp_path):
    path = tmp_path / "sales.xlsx"

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Sales"

    worksheet.append(["Title"])
    worksheet.append(["Date", "Product", "Revenue"])
    worksheet.append(["2026-01-01", "Laptop", 50000])
    worksheet.append([None, None, None])
    worksheet.append(["2026-01-02", "Mouse", 10000])

    workbook.save(path)

    result = load_selected_table(
        file_path=str(path),
        sheet_name="Sales",
        header_row=2,
        column_indexes=[0, 1, 2],
    )

    assert result["row_count"] == 2
    assert result["source_row_numbers"] == [3, 5]
