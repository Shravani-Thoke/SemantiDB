from __future__ import annotations

import json
import math
from typing import Any, Mapping

from pydantic import ValidationError

from engine.semantic.models import PatternDetectionResult, StructuralEvidence


_ALLOWED_SAMPLE_STATUSES = {"sampled", "empty", "excluded", "unsupported"}


def _require_mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be a dictionary-like object.")
    return value


def _require_identity(
    source: Mapping[str, Any],
    label: str,
) -> tuple[str, str, int]:
    required = {"dataset_id", "table_name", "working_version"}
    missing = required - source.keys()
    if missing:
        raise ValueError(f"{label} is missing identity fields: {sorted(missing)}")

    dataset_id = source["dataset_id"]
    table_name = source["table_name"]
    working_version = source["working_version"]

    if not isinstance(dataset_id, str) or not dataset_id.strip():
        raise ValueError(f"{label}.dataset_id must be a non-empty string.")
    if not isinstance(table_name, str) or not table_name.strip():
        raise ValueError(f"{label}.table_name must be a non-empty string.")
    if (
        isinstance(working_version, bool)
        or not isinstance(working_version, int)
        or working_version < 0
    ):
        raise ValueError(f"{label}.working_version must be a non-negative integer.")

    return dataset_id, table_name, working_version


def _normalize_patterns(value: Any, column_name: str) -> dict:
    try:
        result = PatternDetectionResult.model_validate(value)
    except ValidationError as exc:
        raise ValueError(
            f"Invalid pattern detection result for column {column_name!r}."
        ) from exc

    return result.model_dump(mode="json")


def _validate_json_serializable(payload: dict) -> None:
    try:
        json.dumps(payload, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Assembled semantic evidence must be JSON-serializable "
            "and cannot contain NaN or Infinity."
        ) from exc


def assemble_semantic_evidence(
    schema: dict,
    structural_profile: dict,
    pattern_results: dict[str, PatternDetectionResult | dict] | None = None,
    representative_samples: dict | None = None,
) -> dict:
    """
    Combine existing schema, structural, pattern and sampling outputs.

    This function is intentionally pure: it does not query DuckDB, call
    Ollama, infer business meaning, persist sample values or mutate inputs.

    Output keeps observed_patterns separate from sample_values. Sample values
    are included only when the sampler marks a column as "sampled".
    """
    schema = _require_mapping(schema, "schema")
    structural_profile = _require_mapping(
        structural_profile, "structural_profile"
    )

    schema_identity = _require_identity(schema, "schema")
    structural_identity = _require_identity(
        structural_profile, "structural_profile"
    )

    if schema_identity != structural_identity:
        raise ValueError(
            "Schema and structural profile refer to different dataset versions."
        )

    dataset_id, table_name, working_version = schema_identity

    if "row_count" not in schema or "row_count" not in structural_profile:
        raise ValueError("Schema and structural profile must include row_count.")

    row_count = schema["row_count"]
    if (
        isinstance(row_count, bool)
        or not isinstance(row_count, int)
        or row_count < 0
    ):
        raise ValueError("schema.row_count must be a non-negative integer.")

    if structural_profile["row_count"] != row_count:
        raise ValueError(
            "Schema and structural profile row counts do not match."
        )

    schema_columns = schema.get("columns")
    structural_columns = structural_profile.get("columns")

    if not isinstance(schema_columns, list) or not schema_columns:
        raise ValueError("schema.columns must be a non-empty list.")
    if not isinstance(structural_columns, Mapping):
        raise ValueError("structural_profile.columns must be a dictionary.")

    schema_by_name: dict[str, str] = {}
    for item in schema_columns:
        item = _require_mapping(item, "schema column")
        name = item.get("name")
        data_type = item.get("data_type")
        if not isinstance(name, str) or not name:
            raise ValueError("Every schema column must have a non-empty name.")
        if not isinstance(data_type, str) or not data_type:
            raise ValueError(f"Column {name!r} has an invalid data_type.")
        if name in schema_by_name:
            raise ValueError(f"Duplicate schema column: {name!r}.")
        schema_by_name[name] = data_type

    if set(schema_by_name) != set(structural_columns):
        raise ValueError(
            "Schema columns and structural profile columns do not match."
        )

    pattern_results = pattern_results or {}
    representative_samples = representative_samples or {}
    pattern_results = _require_mapping(pattern_results, "pattern_results")
    representative_samples = _require_mapping(
        representative_samples, "representative_samples"
    )

    unknown_pattern_columns = set(pattern_results) - set(schema_by_name)
    if unknown_pattern_columns:
        raise ValueError(
            "pattern_results contains unknown columns: "
            f"{sorted(unknown_pattern_columns)}"
        )

    sample_columns_input = representative_samples.get("columns", {})
    if not isinstance(sample_columns_input, Mapping):
        raise ValueError(
            "representative_samples.columns must be a dictionary."
        )
    unknown_sample_columns = set(sample_columns_input) - set(schema_by_name)
    if unknown_sample_columns:
        raise ValueError(
            "representative_samples contains unknown columns: "
            f"{sorted(unknown_sample_columns)}"
        )

    if representative_samples:
        sample_identity = _require_identity(
            representative_samples, "representative_samples"
        )
        if sample_identity != schema_identity:
            raise ValueError(
                "Representative samples refer to a different dataset version."
            )

    assembled_columns = []

    for column_name, schema_type in schema_by_name.items():
        structural_item = _require_mapping(
            structural_columns[column_name],
            f"structural profile for {column_name!r}",
        )

        structural_type = structural_item.get("data_type")
        if (
            not isinstance(structural_type, str)
            or structural_type.strip().upper() != schema_type.strip().upper()
        ):
            raise ValueError(
                f"Data type mismatch for column {column_name!r}."
            )

        structural_evidence_data = structural_item.get("evidence")
        if not isinstance(structural_evidence_data, Mapping):
            raise ValueError(
                f"Missing structural evidence for column {column_name!r}."
            )

        try:
            validated_structural_evidence = StructuralEvidence.model_validate(
                structural_evidence_data
            )
        except ValidationError as exc:
            raise ValueError(
                f"Invalid structural evidence for column {column_name!r}."
            ) from exc

        if validated_structural_evidence.row_count != row_count:
            raise ValueError(
                f"Structural evidence row count does not match the dataset "
                f"for column {column_name!r}."
            )

        structural_evidence = validated_structural_evidence.model_dump(
            mode="json"
        )

        pattern_data = pattern_results.get(column_name)
        if pattern_data is None:
            observed_patterns = {
                "total_values": 0,
                "unmatched_count": 0,
                "patterns": [],
            }
        else:
            observed_patterns = _normalize_patterns(
                pattern_data, column_name
            )

        sample_data = None
        if representative_samples:
            sample_columns = representative_samples.get("columns")
            if not isinstance(sample_columns, Mapping):
                raise ValueError(
                    "representative_samples.columns must be a dictionary."
                )
            sample_data = sample_columns.get(column_name)

        if sample_data is None:
            sampling = {
                "status": "not_requested",
                "sample_count": 0,
                "reason": None,
            }
            sample_values = []
        else:
            sample_data = _require_mapping(
                sample_data, f"sample data for {column_name!r}"
            )
            status = sample_data.get("status")
            if status not in _ALLOWED_SAMPLE_STATUSES:
                raise ValueError(
                    f"Invalid sampling status for column {column_name!r}."
                )

            raw_values = sample_data.get("sample_values", [])
            sample_count = sample_data.get("sample_count", 0)

            if not isinstance(raw_values, list):
                raise ValueError(
                    f"sample_values for {column_name!r} must be a list."
                )
            if (
                isinstance(sample_count, bool)
                or not isinstance(sample_count, int)
                or sample_count < 0
            ):
                raise ValueError(
                    f"sample_count for {column_name!r} must be non-negative."
                )
            if sample_count != len(raw_values):
                raise ValueError(
                    f"sample_count does not match sample_values for "
                    f"column {column_name!r}."
                )

            if status == "sampled" and not raw_values:
                raise ValueError(
                    f"Column {column_name!r} is marked sampled but has no values."
                )
            if status != "sampled" and raw_values:
                raise ValueError(
                    f"Column {column_name!r} has values despite sampling "
                    f"status {status!r}."
                )

            sampling = {
                "status": status,
                "sample_count": sample_count,
                "reason": sample_data.get("reason"),
            }
            sample_values = raw_values if status == "sampled" else []

        if pattern_data is not None and sampling["status"] == "sampled":
            if observed_patterns["total_values"] != len(sample_values):
                raise ValueError(
                    f"Pattern count does not match the available sample "
                    f"values for column {column_name!r}."
                )

        assembled_columns.append(
            {
                "name": column_name,
                "data_type": schema_type,
                "structural_evidence": structural_evidence,
                "observed_patterns": observed_patterns,
                "sampling": sampling,
                "sample_values": sample_values,
            }
        )

    payload = {
        "dataset": {
            "dataset_id": dataset_id,
            "table_name": table_name,
            "working_version": working_version,
            "row_count": row_count,
        },
        "columns": assembled_columns,
    }

    _validate_json_serializable(payload)
    return payload
