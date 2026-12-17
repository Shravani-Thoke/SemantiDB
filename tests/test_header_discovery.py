from engine.ingest.table_detector import discover_header_candidates


def test_side_by_side_header_discovery():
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

    candidates = discover_header_candidates(rows)

    print("Discovered candidates:", candidates)

    assert len(candidates) == 2
    assert candidates[0]["header_row"] == 1
    assert candidates[0]["column_indexes"] == [0, 1, 2]

    assert candidates[1]["header_row"] == 1
    assert candidates[1]["column_indexes"] == [4, 5, 6]

def test_all_text_table():
    rows = [
        ("Customer", "City", "Segment"),
        ("Asha", "Pune", "Retail"),
        ("Riya", "Mumbai", "Corporate"),
        ("Neha", "Delhi", "Retail"),
    ]

    candidates = discover_header_candidates(rows)

    print("All-text candidates:", candidates)

    assert any(
        candidate["header_row"] == 1
        for candidate in candidates
    ), "All-text table header was not detected"

    print("All-text table discovery passed!")


def test_all_text_table_header_discovery():
    rows = [
        ("Customer", "City", "Segment"),
        ("Asha", "Pune", "Retail"),
        ("Riya", "Mumbai", "Corporate"),
        ("Neha", "Delhi", "Retail"),
    ]

    candidates = discover_header_candidates(rows)

    assert len(candidates) >= 1
    assert candidates[0]["header_row"] == 1
    assert candidates[0]["column_indexes"] == [0, 1, 2]

def inspect_all_text_scores():
    from engine.ingest.sheet_profiler import header_candidate_score

    rows = [
        ("Customer", "City", "Segment"),
        ("Asha", "Pune", "Retail"),
        ("Riya", "Mumbai", "Corporate"),
        ("Neha", "Delhi", "Retail"),
    ]

    for index in range(len(rows)):
        score = header_candidate_score(rows, index)
        print(f"Excel row {index + 1}: score = {score}")
    
if __name__ == "__main__":
    test_side_by_side_header_discovery()
    inspect_all_text_scores()
    test_all_text_table()
    test_all_text_table_header_discovery()

    print("Header discovery tests passed!")
