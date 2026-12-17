
from openpyxl import Workbook
from pathlib import Path

from engine.ingest.sheet_profiler import profile_workbook
from engine.ingest.sheet_ranker import rank_sheets


# Create a sample business workbook
workbook = Workbook()

instructions = workbook.active
instructions.title = "Instructions"
instructions.append(["Monthly Sales Report"])
instructions.append(["Prepared for business review"])

sales = workbook.create_sheet("Sales Data")
sales.append(["MONTHLY SALES REPORT"])
sales.append(["Company: ABC Enterprises"])
sales.append(["Date", "Product", "Quantity", "Revenue"])
sales.append(["2026-12-01", "Laptop", 5, 250000])
sales.append(["2026-12-02", "Mouse", 20, 10000])
sales.append(["2026-12-03", "Keyboard", 10, 15000])
sales.append(["2026-12-04", "Monitor", 3, 45000])

summary = workbook.create_sheet("Summary")
summary.append(["Metric", "Value"])
summary.append(["Total Revenue", 320000])
summary.append(["Total Orders", 4])

file_path = Path("tests/sample_sales.xlsx")
workbook.save(file_path)

# Profile every worksheet
profiles = profile_workbook(file_path)

for profile in profiles:
    print("\nSheet:", profile.sheet_name)
    print("Header:", profile.header_row)
    print("Header confidence:", profile.header_confidence)
    print("Rows:", profile.data_row_count)
    print("Columns:", profile.column_names)
    print("Types:", profile.column_types)
    print("Structure:", profile.structure_type)
    print("Analytical columns:", profile.analytical_columns)
    print("Warnings:", profile.warnings)
    print("Preview:", profile.preview)
    print("Context candidates:", profile.context_candidates)
    print("Table detection status:", profile.table_detection_status)
    print("Table candidates:", profile.table_candidates)
    print("Table regions:", profile.table_regions)

print("\nIngestion profiling test completed!")
