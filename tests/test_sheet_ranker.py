
from engine.ingest.models import (
    SheetProfile,
    TableRegionProfile,
)
from engine.ingest.sheet_ranker import (
    score_table_region,
    score_sheet,
    rank_sheets,
)


def test_table_scoring():
    region = TableRegionProfile(
        header_row=1,
        column_indexes=[0, 1, 2],
        column_names=["Date", "Product", "Revenue"],
        column_types={
            "Date": "date",
            "Product": "text",
            "Revenue": "numeric",
        },
        data_row_count=10,
        data_density=1.0,
        header_confidence=1.0,
    )

    score, reasons = score_table_region(region)

    assert score == 100.0
    print("Table scoring passed:", score)


def test_sheet_scoring():
    weak = TableRegionProfile(
        header_row=1,
        column_indexes=[0, 1],
        column_names=["Column_1", "Value"],
        column_types={
            "Column_1": "text",
            "Value": "numeric",
        },
        data_row_count=2,
        data_density=0.5,
        header_confidence=0.5,
    )

    strong = TableRegionProfile(
        header_row=5,
        column_indexes=[0, 1, 2],
        column_names=["Date", "Product", "Revenue"],
        column_types={
            "Date": "date",
            "Product": "text",
            "Revenue": "numeric",
        },
        data_row_count=10,
        data_density=1.0,
        header_confidence=1.0,
    )

    sheet = SheetProfile(
        sheet_name="Sales",
        table_regions=[weak, strong],
    )

    score, reasons = score_sheet(sheet)

    assert score == 100.0
    print("Best-table scoring passed:", score)


def test_rank_sheets():
    good_region = TableRegionProfile(
        header_row=1,
        column_indexes=[0, 1, 2],
        column_names=["Date", "Product", "Revenue"],
        column_types={
            "Date": "date",
            "Product": "text",
            "Revenue": "numeric",
        },
        data_row_count=10,
        data_density=1.0,
        header_confidence=1.0,
    )

    good_sheet = SheetProfile(
        sheet_name="Sales",
        table_regions=[good_region],
    )

    empty_sheet = SheetProfile(
        sheet_name="Instructions",
        structure_type="descriptive_content",
    )

    recommendations = rank_sheets([
        empty_sheet,
        good_sheet,
    ])

    assert recommendations[0]["sheet_name"] == "Sales"
    assert recommendations[0]["score"] == 100.0
    assert recommendations[0]["recommended"] is True

    assert recommendations[1]["sheet_name"] == "Instructions"
    assert recommendations[1]["score"] == 0.0
    assert recommendations[1]["recommended"] is False

    print("Worksheet ranking test passed!")


if __name__ == "__main__":
    test_table_scoring()
    test_sheet_scoring()
    test_rank_sheets()

