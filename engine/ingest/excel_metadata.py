
import posixpath
import zipfile
import xml.etree.ElementTree as ET


MAIN_NS = (
    "http://schemas.openxmlformats.org/"
    "spreadsheetml/2006/main"
)

REL_NS = (
    "http://schemas.openxmlformats.org/"
    "officeDocument/2006/relationships"
)

PACKAGE_REL_NS = (
    "http://schemas.openxmlformats.org/"
    "package/2006/relationships"
)


def read_merged_ranges(file_path: str) -> dict[str, list[str]]:
    """
    Read merged-cell ranges from an Excel workbook
    without modifying or saving the original file.

    Returns:
        {
            "Sheet1": ["A1:D1", "A5:B5"],
            "Sheet2": []
        }
    """

    merged_ranges = {}

    with zipfile.ZipFile(file_path, "r") as archive:

        workbook_xml = ET.fromstring(
            archive.read("xl/workbook.xml")
        )

        relationships_xml = ET.fromstring(
            archive.read("xl/_rels/workbook.xml.rels")
        )

        relationships = {}

        for relationship in relationships_xml.findall(
            f"{{{PACKAGE_REL_NS}}}Relationship"
        ):
            if relationship.get("TargetMode") == "External":
                continue

            relationship_id = relationship.get("Id")
            target = relationship.get("Target")

            if target.startswith("/"):
                worksheet_path = target.lstrip("/")
            else:
                worksheet_path = posixpath.normpath(
                    posixpath.join("xl", target)
                )

            relationships[relationship_id] = worksheet_path

        sheets = workbook_xml.find(
            f"{{{MAIN_NS}}}sheets"
        )

        for sheet in sheets:

            sheet_name = sheet.get("name")
            relationship_id = sheet.get(
                f"{{{REL_NS}}}id"
            )

            worksheet_path = relationships.get(
                relationship_id
            )

            merged_ranges[sheet_name] = []

            if not worksheet_path:
                continue

            if worksheet_path not in archive.namelist():
                continue

            worksheet_xml = ET.fromstring(
                archive.read(worksheet_path)
            )

            merge_cells = worksheet_xml.find(
                f"{{{MAIN_NS}}}mergeCells"
            )

            if merge_cells is None:
                continue

            for merge_cell in merge_cells.findall(
                f"{{{MAIN_NS}}}mergeCell"
            ):
                cell_range = merge_cell.get("ref")

                if cell_range:
                    merged_ranges[sheet_name].append(
                        cell_range
                    )

    return merged_ranges
