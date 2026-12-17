from engine.ingest.table_detector import detect_table_regions


def test_side_by_side_tables():
    rows = [
        ("Date", "Product", "Revenue", None,
         "Region", "Manager", "Target"),

        ("2026-12-01", "Laptop", 250000, None,
         "West", "Amit", 300000),

        ("2026-12-02", "Mouse", 10000, None,
         "East", "Neha", 200000),

        ("2026-12-03", "Keyboard", 15000, None,
         "North", "Riya", 250000),
    ]

    regions = detect_table_regions(rows)

    assert len(regions) == 2
    assert regions[0].column_indexes == [0, 1, 2]
    assert regions[1].column_indexes == [4, 5, 6]

    print("Side-by-side detection passed!")


def test_vertical_tables():
    rows = [
        ("Date", "Product", "Revenue"),
        ("2026-12-01", "Laptop", 250000),
        ("2026-12-02", "Mouse", 10000),
        (None, None, None),
        ("Region", "Manager", "Target"),
        ("West", "Amit", 300000),
        ("East", "Neha", 200000),
    ]

    regions = detect_table_regions(rows)

    from engine.ingest.table_detector import discover_header_candidates

    print("\nDiscovered candidates:")
    print(discover_header_candidates(rows))

    print("\nDetected regions:")
    for region in regions:
        print(region)

    assert len(regions) == 2

    assert regions[0].header_row == 1
    assert regions[0].first_data_row == 2
    assert regions[0].last_data_row == 3

    assert regions[1].header_row == 5
    assert regions[1].first_data_row == 6
    assert regions[1].last_data_row == 7

    print("Vertical detection passed!")


if __name__ == "__main__":
    test_side_by_side_tables()
    test_vertical_tables()

    print("Multiple-table detection tests passed!")