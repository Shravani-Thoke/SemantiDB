
import hashlib
import json

from engine.semantic.models import (
    SemanticRegistry,
    SemanticColumn,
    DatasetIdentity,
    RegistrySettings,
    SemanticRole,
    InferenceSource,
    MappingStatus,
    SemanticSynonym,
    SynonymSource,
)

from engine.semantic.candidate_generator import (
    generate_semantic_candidates,
)


ROLE_MAP = {
    "date": SemanticRole.DATE,
    "datetime": SemanticRole.DATE,
    "identifier": SemanticRole.ID,
    "dimension": SemanticRole.DIMENSION,
    "measure": SemanticRole.MEASURE,
}

CONFIDENCE_MAP = {
    "high": 0.95,
    "medium": 0.65,
}


def calculate_schema_fingerprint(schema: dict) -> str:
    """
    Generate a deterministic fingerprint from ordered column names
    and data types.

    No row data or category values are accessed.
    """

    columns = schema.get("columns")

    if not isinstance(columns, list) or not columns:
        raise ValueError("Schema must contain valid columns.")

    normalized_columns = []

    for column in columns:
        if not isinstance(column, dict):
            raise ValueError("Each column must be a dictionary.")

        name = column.get("name")
        data_type = column.get("data_type")

        if not isinstance(name, str) or not name.strip():
            raise ValueError("Column name must be a non-empty string.")

        if not isinstance(data_type, str) or not data_type.strip():
            raise ValueError("Column data type must be a non-empty string.")

        normalized_columns.append({
            "name": name,
            "data_type": data_type.upper().strip(),
        })

    payload = json.dumps(
        normalized_columns,
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _format_business_name(canonical_name: str) -> str:
    """Convert a canonical concept into a readable label."""

    return canonical_name.replace("_", " ").title()


def _resolve_candidate(candidates: list) -> dict | None:
    """
    Resolve only a single unambiguous candidate.

    Multiple competing candidates remain unresolved.
    """

    if len(candidates) != 1:
        return None

    candidate = candidates[0]

    if candidate.get("confidence") not in CONFIDENCE_MAP:
        return None

    if candidate.get("semantic_type") not in ROLE_MAP:
        return None

    return candidate


def map_schema_to_registry(schema: dict) -> dict:
    """
    Convert extracted schema and generated candidates into:

    1. A proposed SemanticRegistry.
    2. An unresolved-column report.

    Uncertain or competing candidates are never silently approved.
    """

    if not isinstance(schema, dict):
        raise ValueError("Schema must be a dictionary.")

    required_fields = {
        "dataset_id",
        "table_name",
        "working_version",
        "columns",
    }

    missing_fields = required_fields - schema.keys()

    if missing_fields:
        raise ValueError(
            f"Schema is missing required fields: {sorted(missing_fields)}"
        )

    if not isinstance(schema["dataset_id"], str) or not schema["dataset_id"].strip():
        raise ValueError("dataset_id must be a non-empty string.")

    if not isinstance(schema["table_name"], str) or not schema["table_name"].strip():
        raise ValueError("table_name must be a non-empty string.")

    if (
        not isinstance(schema["working_version"], int)
        or isinstance(schema["working_version"], bool)
        or schema["working_version"] < 0
    ):
        raise ValueError("working_version must be a non-negative integer.")

    candidates_result = generate_semantic_candidates(schema)

    fingerprint = calculate_schema_fingerprint(schema)

    semantic_columns = []
    unresolved_columns = []

    for result in candidates_result["columns"]:

        column_name = result["column_name"]
        data_type = result["data_type"]
        candidates = result["candidates"]

        candidate = _resolve_candidate(candidates)

        if candidate is None:
            unresolved_columns.append({
                "column_name": column_name,
                "data_type": data_type,
                "candidates": candidates,
                "reason": (
                    "No unambiguous supported candidate was found."
                ),
            })
            continue

        confidence = candidate["confidence"]
        canonical_name = candidate["canonical_name"]

        role = ROLE_MAP[candidate["semantic_type"]]

        status = (
            MappingStatus.AUTO
            if confidence == "high"
            else MappingStatus.NEEDS_CONFIRM
        )

        semantic_column = SemanticColumn(
            name=column_name,
            business_name=_format_business_name(canonical_name),
            data_type=data_type,
            role=role,
            role_source=InferenceSource.RULE,
            role_confidence=CONFIDENCE_MAP[confidence],
            status=status,
            description=candidate["rationale"],
            synonyms=[
                SemanticSynonym(
                    word=column_name,
                    source=SynonymSource.HEADER,
                )
            ],
        )

        semantic_columns.append(semantic_column)

    if not semantic_columns:
        raise ValueError(
            "No unambiguous semantic columns were found. "
            "A registry cannot be created without mapped columns."
        )

    date_columns = [
        column.name
        for column in semantic_columns
        if column.role == SemanticRole.DATE
        and column.status == MappingStatus.AUTO
    ]

    registry = SemanticRegistry(
        version=1,
        identity=DatasetIdentity(
            dataset_id=schema["dataset_id"],
            table_name=schema["table_name"],
            working_version=schema["working_version"],
            schema_fingerprint=fingerprint,
        ),
        settings=RegistrySettings(
            default_date=date_columns[0] if len(date_columns) == 1 else None
        ),
        columns=semantic_columns,
        metrics=[],
    )

    return {
        "registry": registry,
        "unresolved_columns": unresolved_columns,
        "summary": {
            "total_columns": len(candidates_result["columns"]),
            "mapped_columns": len(semantic_columns),
            "unresolved_columns": len(unresolved_columns),
        },
    }
