
from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET
from pydantic import BaseModel, Field

from fastapi import APIRouter, UploadFile, File, HTTPException
from openpyxl.utils.exceptions import InvalidFileException

from engine.ingest.sheet_profiler import (
    profile_csv,
    profile_workbook,
)
from engine.ingest.sheet_ranker import rank_sheets
from engine.storage.session_manager import DatasetSessionManager
from engine.ingest.reader import load_selected_table

router = APIRouter(prefix="/api/ingestion", tags=["Ingestion"])

SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xlsm"}
MAX_UPLOAD_SIZE = 50 * 1024 * 1024  # 50 MB

session_manager = DatasetSessionManager()

class TableSelectionRequest(BaseModel):
    sheet_name: str
    header_row: int = Field(ge=1)
    column_indexes: list[int] = Field(min_length=1)

@router.post("/upload")
async def upload_dataset(file: UploadFile = File(...)):
    filename = Path(file.filename or "").name
    extension = Path(filename).suffix.lower()

    if not filename or extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Supported formats: CSV, XLSX and XLSM."
        )

    session = None
    try:
        content = await file.read()

        file_size = len(content)

        if file_size == 0:
            raise HTTPException(
                status_code=400,
                detail="The uploaded file is empty."
            )

        if file_size > MAX_UPLOAD_SIZE:
            raise HTTPException(
                status_code=413,
                detail="File exceeds the 50 MB upload limit."
            )
        session = session_manager.create_session(filename, content)
        original_path = session["original_path"]

        if extension == ".csv":
            profiles = profile_csv(str(original_path))

            # Preserve the original uploaded filename as the CSV label.
            profiles[0].sheet_name = Path(filename).stem

            file_type = "csv"
        else:
            profiles = profile_workbook(str(original_path))
            file_type = "excel"

        recommendations = rank_sheets(profiles)

        warnings = list(dict.fromkeys(
            warning
            for profile in profiles
            for warning in profile.warnings
        ))

        session_manager.save_profile_metadata(
            session["dataset_id"],
            [
                profile.model_dump(mode="json")
                for profile in profiles
            ],
        )

        return {
            "dataset_id": session["dataset_id"],
            "filename": filename,
            "file_type": file_type,
            "profiles": profiles,
            "recommendations": recommendations,
            "warnings": warnings,
        }

    except HTTPException:
        if session:
            session_manager.close_session(session["dataset_id"])
        raise

    except ValueError as error:
        if session:
            session_manager.close_session(session["dataset_id"])

        raise HTTPException(
            status_code=400,
            detail="Unable to process the uploaded file. Please check that it is a valid CSV or Excel file."
        ) from error

    except (
        OSError,
        zipfile.BadZipFile,
        InvalidFileException,
        ET.ParseError,
    ) as error:
        if session:
            session_manager.close_session(session["dataset_id"])

        raise HTTPException(
            status_code=400,
            detail="Unable to process the uploaded file. Please check that it is a valid CSV or Excel file."
        ) from error

    except Exception as error:
        if session:
            session_manager.close_session(session["dataset_id"])

        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while profiling the file."
        ) from error

    finally:
        await file.close()
@router.post("/{dataset_id}/table")
async def load_dataset_table(
    dataset_id: str,
    selection: TableSelectionRequest,
):
    try:
        session = session_manager.get_session(dataset_id)

        profiles = session.get("profiles")
        if not profiles:
            raise HTTPException(
                status_code=409,
                detail="Profiling metadata is unavailable for this dataset.",
            )

        # Find the selected worksheet or CSV profile.
        profile = next(
            (
                item for item in profiles
                if item["sheet_name"] == selection.sheet_name
            ),
            None,
        )

        if profile is None:
            raise HTTPException(
                status_code=400,
                detail="Selected worksheet does not exist.",
            )

        # Validate the selection against detected table regions.
        selected_region = next(
            (
                region for region in profile["table_regions"]
                if (
                    region["header_row"] == selection.header_row
                    and region["column_indexes"] == selection.column_indexes
                )
            ),
            None,
        )

        if selected_region is None:
            raise HTTPException(
                status_code=400,
                detail="Selected table does not match a detected table.",
            )

        # Find the next vertically stacked table sharing columns.
        stop_before_row = None
        selected_columns = set(selection.column_indexes)

        for region in profile["table_regions"]:
            if (
                region["header_row"] > selection.header_row
                and selected_columns.intersection(region["column_indexes"])
            ):
                if (
                    stop_before_row is None
                    or region["header_row"] < stop_before_row
                ):
                    stop_before_row = region["header_row"]

        result = load_selected_table(
            file_path=str(session["original_path"]),
            sheet_name=(
                selection.sheet_name
                if session["file_extension"] != ".csv"
                else None
            ),
            header_row=selection.header_row,
            column_indexes=selection.column_indexes,
            stop_before_row=stop_before_row,
        )

        return {
            "dataset_id": dataset_id,
            "sheet_name": selection.sheet_name,
            **result,
        }

    except HTTPException:
        raise

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    except FileNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="Dataset session not found or expired.",
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail="Invalid dataset ID or table selection.",
        ) from error


@router.delete("/{dataset_id}")
async def close_dataset_session(dataset_id: str):
    try:
        closed = session_manager.close_session(dataset_id)

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail="Invalid dataset ID.",
        ) from error

    if not closed:
        raise HTTPException(
            status_code=404,
            detail="Dataset session not found.",
        )

    return {
        "dataset_id": dataset_id,
        "status": "closed",
    }
