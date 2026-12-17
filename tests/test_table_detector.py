
from engine.ingest.table_detector import detect_table_region


def test_table_region():
    rows = [
        ("Company Sales Report", None, None, None),
        ("December 2026", None, None, None),
        ("Date", "Product", "Quantity", "Revenue"),
        ("2026-12-01", "Laptop", 5, 250000),
        ("2026-12-02", "Mouse", 20, 10000),
        ("2026-12-03", "Keyboard", 10, 15000),
        ("2026-12-04", "Monitor", 3, 45000),
        (None, None, None, None),
        ("Grand Total", None, None, 320000),
    ]

    result = detect_table_region(
        rows,
        header_row=3
    )

    print("Header row:", result.header_row)
    print("First data row:", result.first_data_row)
    print("Last data row:", result.last_data_row)
    print("Excluded rows:", result.excluded_rows)
    print("Warnings:", result.warnings)

    assert result.header_row == 3
    assert result.first_data_row == 4
    assert result.last_data_row == 7

def test_table_stops_before_next_header():
    rows = [
        ("Date", "Product", "Revenue"),
        ("2026-12-01", "Laptop", 250000),
        ("2026-12-02", "Mouse", 10000),
        (None, None, None),
        ("Region", "Manager", "Target"),
        ("West", "Amit", 300000),
        ("East", "Neha", 200000),
    ]

    result = detect_table_region(
        rows,
        header_row=1,
        stop_before_row=5
    )

    assert result.first_data_row == 2
    assert result.last_data_row == 3

    print("Vertical table boundary test passed!")


if __name__ == "__main__":
    test_table_stops_before_next_header()