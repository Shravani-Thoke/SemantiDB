
import csv
from pathlib import Path
from openpyxl import load_workbook

def read_csv_rows(file_path: str):
    """Read a CSV file and return normalized rows."""

    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    if path.suffix.lower() != ".csv":
        raise ValueError("Only .csv files are supported")

    encodings = ["utf-8-sig", "utf-8", "cp1252"]

    last_error = None

    for encoding in encodings:
        try:
            with path.open(
                "r",
                encoding=encoding,
                newline=""
            ) as file:
                sample = file.read(8192)
                file.seek(0)

                try:
                    dialect = csv.Sniffer().sniff(
                        sample,
                        delimiters=",;\t|"
                    )
                except csv.Error:
                    dialect = csv.excel

                reader = csv.reader(file, dialect, strict=True)

                try:
                    rows = [
                        row for row in reader
                        if any(cell.strip() for cell in row)
                    ]
                except csv.Error as error:
                    raise ValueError(
                        "Invalid CSV format. Please check the quotation marks and delimiters."
                    ) from error

                return rows

        except UnicodeDecodeError as error:
            last_error = error

    raise ValueError(
        f"Unable to decode CSV file: {last_error}"
    )


def load_selected_table(
    file_path: str,
    header_row: int,
    column_indexes: list[int],
    sheet_name: str | None = None,
    stop_before_row: int | None = None,
):
    """
    Load the complete selected table from the original CSV or Excel file.

    Row numbers are 1-based.
    Column indexes are 0-based.
    Returns column names and all usable data rows.
    """
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError("Dataset file not found.")

    if header_row < 1:
        raise ValueError("Invalid header row.")

    if not column_indexes or any(index < 0 for index in column_indexes):
        raise ValueError("Invalid column selection.")

    extension = path.suffix.lower()

    if extension == ".csv":
        if sheet_name is not None:
            raise ValueError("CSV files do not have worksheets.")

        rows = read_csv_rows(str(path))

    elif extension in (".xlsx", ".xlsm"):
        if not sheet_name:
            raise ValueError("A worksheet name is required.")

        workbook = load_workbook(
            path,
            read_only=True,
            data_only=True,
        )

        try:
            if sheet_name not in workbook.sheetnames:
                raise ValueError("Selected worksheet does not exist.")

            worksheet = workbook[sheet_name]

            rows = [
                tuple(row)
                for row in worksheet.iter_rows(values_only=True)
            ]
        finally:
            workbook.close()

    else:
        raise ValueError("Unsupported dataset format.")

    if header_row > len(rows):
        raise ValueError("Selected header row does not exist.")

    header_values = rows[header_row - 1]

    if any(index >= len(header_values) for index in column_indexes):
        raise ValueError("Selected column does not exist.")

    from engine.ingest.table_detector import detect_table_region
    from engine.ingest.sheet_profiler import make_unique_headers

    region = detect_table_region(
        rows=rows,
        header_row=header_row,
        column_indexes=column_indexes,
        stop_before_row=stop_before_row,
    )

    headers = make_unique_headers(
        [header_values[index] for index in column_indexes],
        column_indexes,
    )

    excluded_rows = {
        item["row"]
        for item in region.excluded_rows
        if "row" in item
    }

    data = []
    source_row_numbers = []

    if region.first_data_row is not None and region.last_data_row is not None:
        for row_number in range(
            region.first_data_row,
            region.last_data_row + 1,
        ):
            if row_number in excluded_rows:
                continue

            source_row = rows[row_number - 1]

            data.append({
                name: (
                    source_row[index]
                    if index < len(source_row)
                    else None
                )
                for name, index in zip(headers, column_indexes)
            })
            source_row_numbers.append(row_number)

    return {
        "column_names": headers,
        "rows": data,
        "row_count": len(data),
        "source_row_numbers": source_row_numbers,
        "warnings": region.warnings,
    }