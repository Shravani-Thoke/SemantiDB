
import csv
from pathlib import Path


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
