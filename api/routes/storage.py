
import hashlib
import json

from fastapi import APIRouter, HTTPException, Depends,Query

from pydantic import BaseModel, Field

from api.routes.ingestion import TableSelectionRequest
from api.routes.cleaning import (
    _get_apply_lock,
    _get_working_table_data,
)

from engine.storage.duckdb_manager import DuckDBManager

from engine.semantic.schema_extractor import extract_schema

from engine.semantic.semantic_builder import (
    build_semantic_registry,
    SemanticBuilderConfigurationError,
)

from engine.semantic.ollama_interpreter import OllamaInterpreterError

router = APIRouter(
    prefix="/api/storage",
    tags=["Storage"],
)

# One manager instance shared by storage API requests.
duckdb_manager = DuckDBManager()

class SemanticBuildRequest(BaseModel):
    model: str | None = None
    sample_size: int = Field(default=5, ge=1, le=20)
    excluded_columns: list[str] = Field(default_factory=list)
    timeout: int = Field(default=120, ge=10, le=300)

def get_table_selection(
    sheet_name: str,
    header_row: int = Query(ge=1),
    column_indexes: list[int] = Query(min_length=1),
) -> TableSelectionRequest:
    return TableSelectionRequest(
        sheet_name=sheet_name,
        header_row=header_row,
        column_indexes=column_indexes,
    )

def _generate_table_name(
    dataset_id: str,
    selection: TableSelectionRequest,
) -> str:
    """Generate a stable, safe table name for a selected dataset."""

    selection_json = json.dumps(
        selection.model_dump(),
        sort_keys=True,
    )

    identity = f"{dataset_id}:{selection_json}"

    digest = hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()[:16]

    return f"dataset_{digest}"


@router.post("/{dataset_id}/load")
def load_dataset_into_storage(
    dataset_id: str,
    selection: TableSelectionRequest,
):
    """
    Load the latest cleaned working copy into persistent DuckDB storage.
    """

    lock = _get_apply_lock(dataset_id, selection)

    try:
        with lock:
            session, table_data, working_state = (
                _get_working_table_data(
                    dataset_id,
                    selection,
                )
            )

            table_name = _generate_table_name(
                dataset_id,
                selection,
            )

            result = duckdb_manager.load_dataset(
                table_name=table_name,
                columns=table_data["column_names"],
                rows=table_data["rows"],
                dataset_id=dataset_id,
                working_version=working_state["version"],
            )

            return {
                "message": "Dataset loaded into DuckDB successfully.",
                "dataset_id": dataset_id,
                "filename": session["original_filename"],
                "sheet_name": selection.sheet_name,
                "storage": result,
            }

    except HTTPException:
        raise

    except FileNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="Dataset session not found or expired.",
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail="Failed to load dataset into analytical storage.",
        ) from error


@router.get("/{dataset_id}/schema")
def get_dataset_schema(
    dataset_id: str,
    selection: TableSelectionRequest = Depends(get_table_selection),
):
    """
    Return the schema of a dataset already loaded into DuckDB.
    Does not return raw dataset rows.
    """

    table_name = _generate_table_name(
        dataset_id,
        selection,
    )

    try:
        table_info = duckdb_manager.get_table_info(table_name)

        schema = extract_schema(table_info)

        return {
            "message": "Dataset schema retrieved successfully.",
            "schema": schema,
        }

    except ValueError as error:
        if str(error) == "Analytical table not found.":
            raise HTTPException(
                status_code=404,
                detail="Dataset has not been loaded into analytical storage.",
            ) from error

        raise HTTPException(
            status_code=500,
            detail="Stored dataset schema is invalid.",
        ) from error

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve dataset schema.",
        ) from error
@router.post("/{dataset_id}/semantic/build")
def build_dataset_semantics(
    dataset_id: str,
    request: SemanticBuildRequest,
    selection: TableSelectionRequest = Depends(get_table_selection),
):
    """
    Build a proposed semantic registry for the selected DuckDB dataset.

    Does not modify the dataset or persist the semantic registry.
    """

    table_name = _generate_table_name(dataset_id, selection)

    try:
        table_info = duckdb_manager.get_table_info(table_name)

        if table_info.get("dataset_id") != dataset_id:
            raise HTTPException(
                status_code=400,
                detail="Dataset identity does not match the selected table.",
            )

        result = build_semantic_registry(
            storage_manager=duckdb_manager,
            table_info=table_info,
            model=request.model,
            sample_size=request.sample_size,
            excluded_columns=request.excluded_columns,
            timeout=request.timeout,
        )

        registry = result["registry"]
        validation = result["validation"]

        return {
            "message": "Semantic analysis completed.",
            "dataset_id": dataset_id,
            "table_name": table_name,

            "registry": (
                registry.model_dump(mode="json")
                if registry is not None
                else None
            ),

            "unresolved_columns": result["unresolved_columns"],

            "validation": (
                validation.model_dump(mode="json")
                if validation is not None
                else None
            ),

            "summary": result["summary"],
        }

    except HTTPException:
        raise

    except SemanticBuilderConfigurationError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error

    except OllamaInterpreterError as error:
        raise HTTPException(
            status_code=503,
            detail="Local Ollama interpretation failed.",
        ) from error

    except ValueError as error:
        if str(error) == "Analytical table not found.":
            raise HTTPException(
                status_code=404,
                detail="Dataset has not been loaded into analytical storage.",
            ) from error

        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail="Failed to build semantic registry.",
        ) from error