from engine.ingest.models import TableCandidateProfile
from engine.ingest.table_detector import TableRegion
from engine.ingest.sheet_profiler import build_table_region_profile


def test_table_region_profile():
    rows = [
        ["Product", "Revenue"],
        ["Laptop", 50000],
        ["Total", 50000],
        ["Phone", 30000],
    ]

    region = TableRegion(
        header_row=1,
        first_data_row=2,
        last_data_row=4,
        column_indexes=[0, 1],
        excluded_rows=[
            {"row": 3, "reason": "possible_total_or_summary_row"}
        ],
        warnings=[],
    )

    candidates = [
        TableCandidateProfile(
            candidate_id="candidate_1",
            header_row=1,
            column_indexes=[0, 1],
            score=90,
            classification="table_header",
        )
    ]

    profile = build_table_region_profile(
        rows,
        region,
        candidates,
    )

    assert profile.column_names == ["Product", "Revenue"]
    assert profile.column_types == {
        "Product": "text",
        "Revenue": "numeric",
    }
    assert profile.data_row_count == 2
    assert profile.data_density == 1.0
    assert profile.header_confidence == 0.9

    print("Table region profiling test passed!")

def test_side_by_side_table_profiles():
    rows = [
        ["Product", "Revenue", None, "City", "Population"],
        ["Laptop", 50000, None, "Pune", 7000000],
        ["Phone", 30000, None, "Mumbai", 12000000],
    ]

    left_region = TableRegion(
        header_row=1,
        first_data_row=2,
        last_data_row=3,
        column_indexes=[0, 1],
    )

    right_region = TableRegion(
        header_row=1,
        first_data_row=2,
        last_data_row=3,
        column_indexes=[3, 4],
    )

    candidates = [
        TableCandidateProfile(
            candidate_id="candidate_1",
            header_row=1,
            column_indexes=[0, 1],
            score=90,
            classification="table_header",
        ),
        TableCandidateProfile(
            candidate_id="candidate_2",
            header_row=1,
            column_indexes=[3, 4],
            score=85,
            classification="table_header",
        ),
    ]

    left = build_table_region_profile(
        rows, left_region, candidates
    )

    right = build_table_region_profile(
        rows, right_region, candidates
    )

    assert left.column_names == ["Product", "Revenue"]
    assert right.column_names == ["City", "Population"]

    assert left.column_types == {
        "Product": "text",
        "Revenue": "numeric",
    }

    assert right.column_types == {
        "City": "text",
        "Population": "numeric",
    }

    assert left.data_row_count == 2
    assert right.data_row_count == 2

    assert left.header_confidence == 0.9
    assert right.header_confidence == 0.85

    assert left.data_density == 1.0
    assert right.data_density == 1.0

    print("Side-by-side table profiling test passed!")

if __name__ == "__main__":
    test_table_region_profile()
    test_side_by_side_table_profiles()