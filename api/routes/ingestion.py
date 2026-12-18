
from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET

from fastapi import APIRouter, UploadFile, File, HTTPException
from openpyxl.utils.exceptions import InvalidFileException

from engine.ingest.sheet_profiler import (
    profile_csv,
    profile_workbook,
)
from engine.ingest.sheet_ranker import rank_sheets
from engine.storage.session_manager import DatasetSessionManager


router = APIRouter(prefix="/api/ingestion", tags=["Ingestion"])

SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xlsm"}
MAX_UPLOAD_SIZE = 50 * 1024 * 1024  # 50 MB

session_manager = DatasetSessionManager()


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
