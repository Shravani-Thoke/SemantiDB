from typing import Any
import json
from threading import Lock
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException

import csv
import io
import re

from pathlib import Path
from typing import Literal

from fastapi import Response
from openpyxl import Workbook

from api.routes.ingestion import (
    TableSelectionRequest,
    get_selected_table_data,
    session_manager,
)

from engine.cleaning.detector import detect_data_quality
from engine.cleaning.recommender import recommend_cleaning_actions
from engine.cleaning.executor import execute_cleaning_actions
from engine.cleaning.history_manager import (
    record_operation,
    undo,
    redo,
    initialize_history
)


router = APIRouter(
    prefix="/api/cleaning",
    tags=["Cleaning"],
)

# One lock per dataset and selected table.
_apply_locks: dict[str, Lock] = {}
_apply_locks_guard = Lock()


def _get_apply_lock(
    dataset_id: str,
    selection: TableSelectionRequest,
) -> Lock:
    selection_key = json.dumps(
        selection.model_dump(),
        sort_keys=True,
    )

    lock_key = f"{dataset_id}:{selection_key}"

    with _apply_locks_guard:
        if lock_key not in _apply_locks:
            _apply_locks[lock_key] = Lock()

        return _apply_locks[lock_key]

class CleaningPreviewRequest(TableSelectionRequest):
    approvals: list[dict[str, Any]] = Field(default_factory=list)

class CleaningApplyRequest(CleaningPreviewRequest):
    expected_working_version: int = Field(ge=0)

class CleaningExportRequest(TableSelectionRequest):
    format: Literal["csv", "xlsx"]

def _get_working_table_data(
    dataset_id: str,
    selection: TableSelectionRequest,
):
    """
    Return the persistent working copy for the selected table.

    Initialize it from the uploaded source on the first request.
    Reuse the existing working copy on subsequent requests.
    """
    session, original_table_data = get_selected_table_data(
        dataset_id,
        selection,
    )

    working_state = session_manager.get_or_create_working_state(
        dataset_id=dataset_id,
        selection=selection.model_dump(),
        initial_rows=original_table_data["rows"],
        source_row_numbers=original_table_data["source_row_numbers"],
    )

    table_data = {
        **original_table_data,
        "rows": working_state["rows"],
        "source_row_numbers": working_state["source_row_numbers"],
        "row_count": len(working_state["rows"]),
    }

    return session, table_data, working_state


@router.post("/{dataset_id}/recommendations")
def get_cleaning_recommendations(
    dataset_id: str,
    selection: TableSelectionRequest,
):
    try:
        session, table_data, working_state = _get_working_table_data(
            dataset_id,
            selection,
        )

        quality_report = detect_data_quality(
            columns=table_data["column_names"],
            rows=table_data["rows"],
            source_row_numbers=table_data["source_row_numbers"],
        )

        recommendations = recommend_cleaning_actions(
            report=quality_report,
            rows=table_data["rows"],
        )

        return {
            "dataset_id": dataset_id,
            "filename": session["original_filename"],
            "sheet_name": selection.sheet_name,
            "row_count": table_data["row_count"],
            "working_version": working_state["version"],
            "columns": table_data["column_names"],
            "quality_report": quality_report,
            "recommendations": recommendations,
            "warnings": table_data.get("warnings", []),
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


@router.post("/{dataset_id}/preview")
def preview_cleaning_actions(
    dataset_id: str,
    request: CleaningPreviewRequest,
):
    try:
        session, table_data, working_state = _get_working_table_data(
            dataset_id,
            request,
        )

        quality_report = detect_data_quality(
            columns=table_data["column_names"],
            rows=table_data["rows"],
            source_row_numbers=table_data["source_row_numbers"],
        )

        recommendations = recommend_cleaning_actions(
            report=quality_report,
            rows=table_data["rows"],
        )

        # Skipping an issue is not an executable operation.
        approvals = [
            approval
            for approval in request.approvals
            if not (
                approval.get("approved") is True
                and approval.get("treatment") == "leave_unchanged"
            )
        ]

        result = execute_cleaning_actions(
            rows=table_data["rows"],
            recommendations=recommendations,
            approvals=approvals,
        )

        changed_cells = []
        removed_rows = []

        for operation in result["audit_log"]:
            for change in operation["changes"]:

                if operation["issue_type"] == "missing_values":
                    changed_cells.append({
                        "recommendation_id": operation["recommendation_id"],
                        "row_index": change["row_index"],
                        "column": operation["column"],
                        "before": change["before"],
                        "after": change["after"],
                    })

                elif operation["issue_type"] == "duplicate_rows":
                    removed_rows.append({
                        "recommendation_id": operation["recommendation_id"],
                        "row_index": change["row_index"],
                        "original_row": change["before"],
                    })

        return {
            "dataset_id": dataset_id,
            "filename": session["original_filename"],
            "sheet_name": request.sheet_name,
            "working_version": working_state["version"],
            "columns": table_data["column_names"],
            "original_row_count": table_data["row_count"],
            "proposed_row_count": len(result["rows"]),
            "changed_cells": changed_cells,
            "removed_rows": removed_rows,
            "proposed_cleaned_table": result["rows"],
            "audit_log": result["audit_log"],
            "warnings": table_data.get("warnings", []),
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


@router.post("/{dataset_id}/apply")
def apply_cleaning_actions(
    dataset_id: str,
    request: CleaningApplyRequest,
):
    try:
        selection = TableSelectionRequest.model_validate(
            request.model_dump()
        )
        apply_lock = _get_apply_lock(dataset_id, selection)

        with apply_lock:

            session, table_data, working_state = _get_working_table_data(
                dataset_id,
                selection,
            )

            # Reject a preview based on an outdated working copy.
            if request.expected_working_version != working_state["version"]:
                raise HTTPException(
                    status_code=409,
                    detail="Working dataset has changed. Generate a new preview.",
                )

            quality_report = detect_data_quality(
                columns=table_data["column_names"],
                rows=table_data["rows"],
                source_row_numbers=table_data["source_row_numbers"],
            )

            recommendations = recommend_cleaning_actions(
                report=quality_report,
                rows=table_data["rows"],
            )

            approvals = [
                approval
                for approval in request.approvals
                if not (
                    approval.get("approved") is True
                    and approval.get("treatment") == "leave_unchanged"
                )
            ]

            result = execute_cleaning_actions(
                rows=table_data["rows"],
                recommendations=recommendations,
                approvals=approvals,
            )

            # Find the original source rows removed by duplicate removal.
            removed_indexes = {
                index
                for operation in result["audit_log"]
                if operation["issue_type"] == "duplicate_rows"
                for index in operation["removed_row_indexes"]
            }

            updated_source_rows = [
                source_row
                for index, source_row in enumerate(
                    table_data["source_row_numbers"]
                )
                if index not in removed_indexes
            ]

            # Only record history when an operation changes the dataset.
            if result["audit_log"]:

                updated_history = record_operation(
                    history=working_state["history"],
                    current_rows=table_data["rows"],
                    current_source_row_numbers=table_data["source_row_numbers"],
                )

                updated_state = {
                    **working_state,
                    "version": working_state["version"] + 1,
                    "rows": result["rows"],
                    "source_row_numbers": updated_source_rows,
                    "history": updated_history,
                }

                session_manager.save_working_state(
                    dataset_id=dataset_id,
                    selection=selection.model_dump(),
                    state=updated_state,
                )

                working_state = updated_state

            return {
                "dataset_id": dataset_id,
                "filename": session["original_filename"],
                "sheet_name": selection.sheet_name,
                "working_version": working_state["version"],
                "row_count": len(working_state["rows"]),
                "columns": table_data["column_names"],
                "applied": bool(result["audit_log"]),
                "audit_log": result["audit_log"],
                "warnings": table_data.get("warnings", []),
                "rows": working_state["rows"],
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

   

@router.post("/{dataset_id}/undo")

def undo_cleaning_action(
    dataset_id: str,
    selection: TableSelectionRequest,
):
    try:
        # Use the same lock as Apply to prevent
        # simultaneous modifications to the working dataset.
        apply_lock = _get_apply_lock(dataset_id, selection)

        with apply_lock:

            session, table_data, working_state = _get_working_table_data(
                dataset_id,
                selection,
            )

           
            # Attempt to restore the previous dataset state.
            undo_result = undo(
                history=working_state["history"],
                current_rows=working_state["rows"],
                current_source_row_numbers=working_state["source_row_numbers"],
            )

            # Nothing available to undo.
            if undo_result is None:
                return {
                    "dataset_id": dataset_id,
                    "filename": session["original_filename"],
                    "sheet_name": selection.sheet_name,
                    "undone": False,
                    "message": "Nothing to undo. No previous cleaning operation exists.",
                    "working_version": working_state["version"],
                    "row_count": len(working_state["rows"]),
                    "columns": table_data["column_names"],
                    "rows": working_state["rows"],
                }

            updated_history, restored_state = undo_result

            # Construct the complete updated working state.
            updated_state = {
                **working_state,
                "version": working_state["version"] + 1,
                "rows": restored_state["rows"],
                "source_row_numbers": restored_state["source_row_numbers"],
                "history": updated_history,
            }

            # Persist dataset and history together.
            session_manager.save_working_state(
                dataset_id=dataset_id,
                selection=selection.model_dump(),
                state=updated_state,
            )

            return {
                "dataset_id": dataset_id,
                "filename": session["original_filename"],
                "sheet_name": selection.sheet_name,
                "undone": True,
                "message": "Previous cleaning operation successfully undone.",
                "working_version": updated_state["version"],
                "row_count": len(updated_state["rows"]),
                "columns": table_data["column_names"],
                "rows": updated_state["rows"],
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

@router.post("/{dataset_id}/redo")
def redo_cleaning_action(
    dataset_id: str,
    selection: TableSelectionRequest,
):
    try:
        # Use the same lock as Apply and Undo.
        apply_lock = _get_apply_lock(dataset_id, selection)

        with apply_lock:

            session, table_data, working_state = _get_working_table_data(
                dataset_id,
                selection,
            )

            # Attempt to restore the next operation from future history.
            redo_result = redo(
                history=working_state["history"],
                current_rows=working_state["rows"],
                current_source_row_numbers=working_state["source_row_numbers"],
            )

            # Nothing available to redo.
            if redo_result is None:
                return {
                    "dataset_id": dataset_id,
                    "filename": session["original_filename"],
                    "sheet_name": selection.sheet_name,
                    "redone": False,
                    "message": "Nothing to redo. No previous undo operation exists.",
                    "working_version": working_state["version"],
                    "row_count": len(working_state["rows"]),
                    "columns": table_data["column_names"],
                    "rows": working_state["rows"],
                }

            updated_history, restored_state = redo_result

            # Construct the complete updated working state.
            updated_state = {
                **working_state,
                "version": working_state["version"] + 1,
                "rows": restored_state["rows"],
                "source_row_numbers": restored_state["source_row_numbers"],
                "history": updated_history,
            }

            # Persist dataset and history together.
            session_manager.save_working_state(
                dataset_id=dataset_id,
                selection=selection.model_dump(),
                state=updated_state,
            )

            return {
                "dataset_id": dataset_id,
                "filename": session["original_filename"],
                "sheet_name": selection.sheet_name,
                "redone": True,
                "message": "Previously undone cleaning operation successfully redone.",
                "working_version": updated_state["version"],
                "row_count": len(updated_state["rows"]),
                "columns": table_data["column_names"],
                "rows": updated_state["rows"],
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

@router.post("/{dataset_id}/reset")
def reset_cleaning_changes(
    dataset_id: str,
    selection: TableSelectionRequest,
):
    try:
        # Use the same lock as Apply, Undo and Redo.
        apply_lock = _get_apply_lock(dataset_id, selection)

        with apply_lock:

            session, table_data, working_state = _get_working_table_data(
                dataset_id,
                selection,
            )

            # Fetch the original selected table from ingestion.
            original_session, original_table_data = get_selected_table_data(
                dataset_id,
                selection,
            )

            original_rows = original_table_data["rows"]
            original_source_row_numbers = (
                original_table_data["source_row_numbers"]
            )

            # Restore original data and clear operation history.
            updated_state = {
                **working_state,
                "version": working_state["version"] + 1,
                "rows": original_rows,
                "source_row_numbers": original_source_row_numbers,
                "history": initialize_history(),
            }

            # Persist restored data and cleared history together.
            session_manager.save_working_state(
                dataset_id=dataset_id,
                selection=selection.model_dump(),
                state=updated_state,
            )

            return {
                "dataset_id": dataset_id,
                "filename": session["original_filename"],
                "sheet_name": selection.sheet_name,
                "reset": True,
                "message": "Working dataset successfully restored to its original state.",
                "working_version": updated_state["version"],
                "row_count": len(updated_state["rows"]),
                "columns": table_data["column_names"],
                "rows": updated_state["rows"],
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

@router.post("/{dataset_id}/validate")
def validate_cleaning_result(
    dataset_id: str,
    selection: TableSelectionRequest,
):
    try:
        apply_lock = _get_apply_lock(dataset_id, selection)

        with apply_lock:
            session, table_data, working_state = _get_working_table_data(
                dataset_id,
                selection,
            )

            quality_report = detect_data_quality(
                columns=table_data["column_names"],
                rows=table_data["rows"],
                source_row_numbers=table_data["source_row_numbers"],
            )

            missing_values_found = bool(
                quality_report["missing_values"]
            )

            duplicate_rows_found = (
                quality_report["duplicate_rows"]["count"] > 0
            )

            inconsistent_values_found = bool(
                quality_report["inconsistent_values"]
            )

            validation_passed = not any([
                missing_values_found,
                duplicate_rows_found,
                inconsistent_values_found,
            ])

            message = (
                "Validation passed. No remaining data-quality issues detected."
                if validation_passed
                else "Validation completed. Remaining data-quality issues were detected."
            )

            return {
                "dataset_id": dataset_id,
                "filename": session["original_filename"],
                "sheet_name": selection.sheet_name,
                "working_version": working_state["version"],
                "row_count": len(table_data["rows"]),
                "validation_passed": validation_passed,
                "quality_report": quality_report,
                "message": message,
                "warnings": table_data.get("warnings", []),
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
    
@router.post("/{dataset_id}/export")
def export_cleaned_data(
    dataset_id: str,
    request: CleaningExportRequest,
):
    try:
        # Extract the table selection details.
        selection = TableSelectionRequest.model_validate(
            request.model_dump()
        )

        # Use the same lock as Apply, Undo, Redo and Reset.
        apply_lock = _get_apply_lock(dataset_id, selection)

        with apply_lock:

            # Retrieve the current working copy.
            session, table_data, working_state = _get_working_table_data(
                dataset_id,
                selection,
            )

            columns = table_data["column_names"]
            rows = table_data["rows"]

            # Create a safe output filename.
            original_name = Path(
                session["original_filename"]
            ).stem

            safe_name = re.sub(
                r"[^A-Za-z0-9_-]+",
                "_",
                original_name,
            ).strip("_") or "dataset"

            filename = f"{safe_name}_cleaned.{request.format}"

            # CSV export.
            if request.format == "csv":

                output = io.StringIO(newline="")

                writer = csv.writer(output)

                writer.writerow(columns)

                for row in rows:
                    writer.writerow([
                        row.get(column)
                        for column in columns
                    ])

                content = output.getvalue().encode("utf-8-sig")

                media_type = "text/csv"

            # Excel export.
            else:

                workbook = Workbook()
                worksheet = workbook.active

                worksheet.title = (
                    re.sub(
                        r"[\[\]:*?/\\]",
                        "_",
                        selection.sheet_name,
                    )[:31] or "Cleaned Data"
                )

                worksheet.append(columns)

                for row in rows:
                    worksheet.append([
                        row.get(column)
                        for column in columns
                    ])

                output = io.BytesIO()

                workbook.save(output)

                content = output.getvalue()

                media_type = (
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet"
                )

            return Response(
                content=content,
                media_type=media_type,
                headers={
                    "Content-Disposition": (
                        f'attachment; filename="{filename}"'
                    )
                },
            )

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
        