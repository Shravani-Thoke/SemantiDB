
from engine.ingest.table_detector import (
    discover_header_candidates,
    detect_table_regions,
)


def inspect_case(name, rows):
    print(f"\n{'=' * 60}")
    print(name)
    print("=" * 60)

    candidates = discover_header_candidates(rows)

    print("\nHeader candidates:")
    for candidate in candidates:
        print(candidate)

    regions = detect_table_regions(rows)

    print("\nDetected table regions:")
    for region in regions:
        print(region)

    return candidates, regions


def test_all_text_data():
    # Every row contains text. Data rows may look like headers.
    rows = [
        ("Customer", "City", "Segment"),
        ("Asha", "Pune", "Retail"),
        ("Riya", "Mumbai", "Corporate"),
        ("Neha", "Delhi", "Retail"),
        ("Kabir", "Nashik", "Corporate"),
    ]

    candidates, regions = inspect_case(
        "ALL-TEXT DATASET",
        rows,
    )

    assert candidates, "Expected at least one candidate"
    assert regions, "Expected at least one detected region"


def test_title_notes_and_summary():
    rows = [
        ("Monthly Sales Report", None, None),
        ("Prepared for management", None, None),
        (None, None, None),
        ("Product", "Region", "Revenue"),
        ("Laptop", "West", 250000),
        ("Mouse", "East", 10000),
        (None, None, None),
        ("Note: Figures are in INR", None, None),
        ("Grand Total", None, 260000),
    ]

    candidates, regions = inspect_case(
        "TITLE, NOTES AND SUMMARY",
        rows,
    )

    assert candidates, "Expected the real header candidate"
    assert regions, "Expected a detected table region"


def test_two_tables_with_different_widths():
    rows = [
        ("Date", "Product", "Revenue", None,
         "Department", "Target"),
        ("2026-12-01", "Laptop", 250000, None,
         "Sales", 300000),
        ("2026-12-02", "Mouse", 10000, None,
         "Support", 200000),
        ("2026-12-03", "Keyboard", 15000, None,
         "Marketing", 250000),
    ]

    candidates, regions = inspect_case(
        "TWO TABLES WITH DIFFERENT WIDTHS",
        rows,
    )

    assert len(regions) == 2, (
        f"Expected 2 regions, got {len(regions)}"
    )


if __name__ == "__main__":
    test_all_text_data()
    test_title_notes_and_summary()
    test_two_tables_with_different_widths()

    print("\nDiagnostic tests completed.")
