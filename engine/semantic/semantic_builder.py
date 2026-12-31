from __future__ import annotations

from typing import Any, Iterable

from engine.semantic.models import (
    ConfidenceLevel,
    DatasetIdentity,
    InferenceSource,
    MappingStatus,
    RegistrySettings,
    SemanticColumn,
    SemanticRegistry,
    SemanticRole,
    SemanticSynonym,
    SynonymSource,
)

from engine.semantic.schema_extractor import extract_schema
from engine.semantic.structural_profiler import profile_table
from engine.semantic.representative_sampler import sample_representative_values
from engine.semantic.pattern_detector import detect_patterns
from engine.semantic.evidence_assembler import assemble_semantic_evidence
from engine.semantic.ollama_interpreter import interpret_columns

from engine.semantic.candidate_generator import generate_semantic_candidates
from engine.semantic.schema_mapper import (
    calculate_schema_fingerprint,
    map_schema_to_registry,
)
from engine.semantic.validator import validate_registry


class SemanticBuilderError(Exception):
    """Base exception for semantic builder failures."""


class SemanticBuilderConfigurationError(SemanticBuilderError):
    """Raised when required builder configuration is missing."""


def _validate_schema_identity(schema: dict) -> None:
    required = {
        "dataset_id",
        "table_name",
        "working_version",
        "row_count",
        "columns",
    }

    missing = required - schema.keys()
    if missing:
        raise ValueError(
            f"Extracted schema is missing fields: {sorted(missing)}"
        )


def _build_unresolved_report(schema: dict) -> list[dict]:
    """
    Generate unresolved-column information when the deterministic mapper
    cannot create a registry because no columns were mapped.
    """
    candidates_result = generate_semantic_candidates(schema)

    unresolved = []

    for result in candidates_result["columns"]:
        candidates = result["candidates"]

        # A column is unresolved if it has no candidate, has competing
        # candidates, or has a candidate the mapper cannot safely resolve.
        if len(candidates) != 1:
            reason = "No single unambiguous candidate was found."
        elif candidates[0].get("confidence") not in {"high", "medium"}:
            reason = "Candidate confidence is insufficient for mapping."
        elif candidates[0].get("semantic_type") not in {
            "date",
            "datetime",
            "identifier",
            "dimension",
            "measure",
        }:
            reason = "Candidate semantic role is not supported."
        else:
            continue

        unresolved.append(
            {
                "column_name": result["column_name"],
                "data_type": result["data_type"],
                "candidates": candidates,
                "reason": reason,
            }
        )

    return unresolved




def _model_interpretation_to_column(
    interpretation: Any,
    data_type: str,
) -> SemanticColumn:
    """
    Convert one validated Ollama interpretation into a provisional
    SemanticColumn.

    Model confidence is deliberately not copied into role_confidence.
    That field represents deterministic heuristic confidence in the
    existing registry contract.
    """
    synonyms = []

    for word in interpretation.synonyms:
        cleaned = word.strip()

        if cleaned:
            synonyms.append(
                SemanticSynonym(
                    word=cleaned,
                    source=SynonymSource.MODEL,
                )
            )

    return SemanticColumn(
        name=interpretation.column_name,
        business_name=interpretation.business_name,
        data_type=data_type,
        role=interpretation.role,
        role_source=InferenceSource.MODEL,
        role_confidence=0.0,
        status=MappingStatus.NEEDS_CONFIRM,
        description=interpretation.description,
        synonyms=synonyms,
    )


def _reconcile_interpretations(
    registry: SemanticRegistry | None,
    interpretations: list[Any],
    schema: dict,
) -> SemanticRegistry | None:
    """
    Add model interpretations only for columns not already mapped.

    If no deterministic registry exists, create one only when at least
    one valid model interpretation is available.
    """
    schema_types = {
        column["name"]: column["data_type"]
        for column in schema["columns"]
    }

    existing_names = (
        {column.name for column in registry.columns}
        if registry is not None
        else set()
    )

    additions = []

    for interpretation in interpretations:
        column_name = interpretation.column_name

        if column_name not in schema_types:
            raise SemanticBuilderError(
                f"Model returned unknown column {column_name!r}."
            )

        if column_name in existing_names:
            continue

        additions.append(
            _model_interpretation_to_column(
                interpretation=interpretation,
                data_type=schema_types[column_name],
            )
        )
        existing_names.add(column_name)

    # No deterministic or model mappings exist.
    if registry is None and not additions:
        return None

    if registry is None:
        fingerprint = calculate_schema_fingerprint(schema)

        return SemanticRegistry(
            version=1,
            identity=DatasetIdentity(
                dataset_id=schema["dataset_id"],
                table_name=schema["table_name"],
                working_version=schema["working_version"],
                schema_fingerprint=fingerprint,
            ),
            settings=RegistrySettings(default_date=None),
            columns=additions,
            metrics=[],
        )

    if not additions:
        return registry

    registry_data = registry.model_dump(mode="python")
    registry_data["columns"] = [
        *registry.columns,
        *additions,
    ]

    return SemanticRegistry.model_validate(registry_data)

def build_semantic_registry(
    *,
    storage_manager: Any,
    table_info: dict,
    model: str | None = None,
    sample_size: int = 5,
    excluded_columns: Iterable[str] | None = None,
    target_columns: Iterable[str] | None = None,
    base_url: str = "http://127.0.0.1:11434",
    timeout: int = 120,
) -> dict:
    """
    Build and validate a proposed semantic registry for one selected table.

    Pipeline:
        1. Extract selected-table schema.
        2. Profile the table structurally.
        3. Collect bounded representative samples.
        4. Detect patterns from permitted samples.
        5. Assemble evidence.
        6. Generate deterministic mappings.
        7. Ask local Ollama to interpret unresolved columns.
        8. Reconcile model suggestions without overwriting deterministic
           mappings.
        9. Validate the resulting registry against the actual schema.

    This function does not persist the registry, modify the dataset,
    execute generated SQL, or return representative sample values.

    Args:
        storage_manager:
            Existing DuckDB manager instance.
        table_info:
            Metadata returned by DuckDBManager.get_table_info().
        model:
            Installed local Ollama model name.
        sample_size:
            Maximum representative values requested per eligible column.
        excluded_columns:
            Additional columns excluded from representative sampling.
        target_columns:
            Optional explicit subset of columns to interpret with Ollama.
            When omitted, all unresolved columns are considered.
        base_url:
            Local Ollama base URL. The interpreter enforces loopback-only
            configuration.
        timeout:
            Ollama request timeout in seconds.

    Returns:
        A dictionary containing the proposed registry, model interpretations,
        unresolved columns, validation report and summary.
    """
    if not isinstance(table_info, dict):
        raise ValueError("table_info must be a dictionary.")


    if (
        isinstance(sample_size, bool)
        or not isinstance(sample_size, int)
        or sample_size < 1
    ):
        raise ValueError("sample_size must be a positive integer.")

    # --------------------------------------------------
    # 1. Extract selected-table schema
    # --------------------------------------------------

    schema = extract_schema(table_info)
    _validate_schema_identity(schema)

    schema_fingerprint = calculate_schema_fingerprint(schema)
    schema["schema_fingerprint"] = schema_fingerprint

    # --------------------------------------------------
    # 2. Collect deterministic structural evidence
    # --------------------------------------------------

    structural_profile = profile_table(
        storage_manager=storage_manager,
        table_name=schema["table_name"],
    )

    # --------------------------------------------------
    # 3. Collect bounded representative samples locally
    # --------------------------------------------------

    representative_samples = sample_representative_values(
        storage_manager=storage_manager,
        table_name=schema["table_name"],
        columns=None,
        sample_size=sample_size,
        excluded_columns=excluded_columns,
    )

    # --------------------------------------------------
    # 4. Detect patterns separately from sample values
    # --------------------------------------------------

    pattern_results = {}

    sampled_columns = representative_samples.get("columns", {})

    for column_name, sample_info in sampled_columns.items():
        if sample_info.get("status") != "sampled":
            continue

        values = sample_info.get("sample_values", [])

        if values:
            pattern_results[column_name] = detect_patterns(values)

    # --------------------------------------------------
    # 5. Assemble constrained evidence for local Ollama
    # --------------------------------------------------

    evidence = assemble_semantic_evidence(
        schema=schema,
        structural_profile=structural_profile,
        pattern_results=pattern_results,
        representative_samples=representative_samples,
    )

    # --------------------------------------------------
    # 6. Generate deterministic mappings first
    # --------------------------------------------------

    try:
        mapping_result = map_schema_to_registry(schema)

        registry = mapping_result["registry"]
        unresolved_columns = mapping_result["unresolved_columns"]

    except ValueError as exc:
        # The mapper currently raises when zero columns can be mapped.
        # That is a recoverable semantic state, not a fatal build failure.
        if "No unambiguous semantic columns were found" not in str(exc):
            raise

        registry = None
        unresolved_columns = _build_unresolved_report(schema)

    # --------------------------------------------------
    # 7. Decide which columns may be interpreted by Ollama
    # --------------------------------------------------

    unresolved_names = {
        item["column_name"]
        for item in unresolved_columns
    }

    if target_columns is None:
        requested_targets = sorted(unresolved_names)
    else:
        requested_targets = list(target_columns)

        if len(requested_targets) != len(set(requested_targets)):
            raise ValueError("target_columns must not contain duplicates.")

        unknown_targets = set(requested_targets) - set(
            column["name"] for column in schema["columns"]
        )

        if unknown_targets:
            raise ValueError(
                "target_columns contains unknown columns: "
                f"{sorted(unknown_targets)}"
            )

        already_mapped = set(requested_targets) - unresolved_names

        if already_mapped:
            raise ValueError(
                "Only unresolved columns may be sent for model interpretation "
                "in this builder version. Already mapped columns: "
                f"{sorted(already_mapped)}"
            )

    # --------------------------------------------------
    # 8. Interpret unresolved columns with local Ollama
    # --------------------------------------------------

    interpretations = []

    if requested_targets:
        if not isinstance(model, str) or not model.strip():
            raise SemanticBuilderConfigurationError(
                "Unresolved columns exist, but no Ollama model was provided."
            )

        interpretations_result = interpret_columns(
            evidence=evidence,
            target_columns=requested_targets,
            model=model,
            base_url=base_url,
            timeout=timeout,
        )

        interpretations = interpretations_result["interpretations"]

    # --------------------------------------------------
    # 9. Reconcile model suggestions with deterministic registry
    # --------------------------------------------------

    registry = _reconcile_interpretations(
        registry=registry,
        interpretations=interpretations,
        schema=schema,
    )

    # --------------------------------------------------
    # 10. Validate registry against actual schema
    # --------------------------------------------------

    validation = None

    if registry is not None:
        validation = validate_registry(
            registry=registry,
            actual_schema=schema,
        )

        # Remove model-assisted columns that failed validation.
        invalid_model_columns = {
            issue.target.removeprefix("column:")
            for issue in validation.errors
            if issue.target.startswith("column:")
        }

        if invalid_model_columns:
            retained_columns = [
                column
                for column in registry.columns
                if not (
                    column.name in invalid_model_columns
                    and column.role_source == InferenceSource.MODEL
                )
            ]

            if retained_columns:
                registry_data = registry.model_dump(mode="python")
                registry_data["columns"] = retained_columns
                registry = SemanticRegistry.model_validate(registry_data)
            else:
                registry = None

            if registry is not None:
                validation = validate_registry(
                    registry=registry,
                    actual_schema=schema,
                )
            else:
                validation = None

    # --------------------------------------------------
    # 11. Build final unresolved report without duplicates
    # --------------------------------------------------

    mapped_names = (
        {column.name for column in registry.columns}
        if registry is not None
        else set()
    )

    unresolved_by_name = {}

    for item in unresolved_columns:
        column_name = item["column_name"]

        if column_name not in mapped_names:
            unresolved_by_name[column_name] = dict(item)

    for interpretation in interpretations:
        column_name = interpretation.column_name

        if column_name not in mapped_names:
            data_type = next(
                column["data_type"]
                for column in schema["columns"]
                if column["name"] == column_name
            )

            unresolved_by_name[column_name] = {
                "column_name": column_name,
                "data_type": data_type,
                "candidates": [],
                "reason": (
                    "The model interpretation did not pass registry "
                    "validation or could not be reconciled."
                ),
            }

    final_unresolved = list(unresolved_by_name.values())
    # --------------------------------------------------
    # 12. Build final summary
    # --------------------------------------------------

    deterministic_count = (
        sum(
            column.role_source == InferenceSource.RULE
            for column in registry.columns
        )
        if registry is not None
        else 0
    )

    model_count = (
        sum(
            column.role_source == InferenceSource.MODEL
            for column in registry.columns
        )
        if registry is not None
        else 0
    )

    return {
        "registry": registry,
        "interpretations": interpretations,
        "unresolved_columns": final_unresolved,
        "validation": validation,
        "summary": {
            "total_columns": len(schema["columns"]),
            "mapped_columns": len(mapped_names),
            "deterministic_mappings": deterministic_count,
            "model_assisted_mappings": model_count,
            "confirmation_required": (
                sum(
                    column.status == MappingStatus.NEEDS_CONFIRM
                    for column in registry.columns
                )
                if registry is not None
                else 0
            ),
            "unresolved_columns": len(final_unresolved),
            "validation_passed": (
                validation.is_valid
                if validation is not None
                else False
            ),
            "validation_errors": (
                len(validation.errors)
                if validation is not None
                else 0
            ),
            "validation_warnings": (
                len(validation.warnings)
                if validation is not None
                else 0
            ),
        },
    }