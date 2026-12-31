from engine.semantic.models import (
    DatasetIdentity,
    InferenceSource,
    MappingStatus,
    RegistrySettings,
    SemanticColumn,
    SemanticRegistry,
    SemanticRole,
)

from engine.semantic.semantic_builder import (
    _model_interpretation_to_column,
    _reconcile_interpretations,
)


def sample_schema():
    return {
        "dataset_id": "dataset-123",
        "table_name": "sales_data",
        "working_version": 1,
        "row_count": 10,
        "columns": [
            {"name": "Revenue", "data_type": "BIGINT"},
            {"name": "Region", "data_type": "VARCHAR"},
        ],
    }


def test_model_interpretation_is_not_automatically_confirmed():
    class FakeInterpretation:
        column_name = "Revenue"
        business_name = "Sales Revenue"
        role = SemanticRole.MEASURE
        description = "Revenue generated from sales."
        synonyms = ["sales income"]

    column = _model_interpretation_to_column(
        FakeInterpretation(),
        "BIGINT",
    )

    assert column.role == SemanticRole.MEASURE
    assert column.role_source == InferenceSource.MODEL
    assert column.status == MappingStatus.NEEDS_CONFIRM
    assert column.role_confidence == 0.0


def test_reconciliation_does_not_overwrite_existing_mapping():
    existing_column = SemanticColumn(
        name="Revenue",
        business_name="Revenue",
        data_type="BIGINT",
        role=SemanticRole.MEASURE,
        role_source=InferenceSource.RULE,
        role_confidence=0.95,
        status=MappingStatus.AUTO,
    )

    registry = SemanticRegistry(
        version=1,
        identity=DatasetIdentity(
            dataset_id="dataset-123",
            table_name="sales_data",
            working_version=1,
            schema_fingerprint="test-fingerprint",
        ),
        settings=RegistrySettings(default_date=None),
        columns=[existing_column],
        metrics=[],
    )

    class FakeInterpretation:
        column_name = "Revenue"
        business_name = "Total Sales"
        role = SemanticRole.MEASURE
        description = "A model-generated description."
        synonyms = ["total sales"]

    updated = _reconcile_interpretations(
        registry=registry,
        interpretations=[FakeInterpretation()],
        schema=sample_schema(),
    )

    assert len(updated.columns) == 1
    assert updated.columns[0].business_name == "Revenue"
    assert updated.columns[0].role_source == InferenceSource.RULE


def test_reconciliation_creates_registry_from_model_interpretation():
    class FakeInterpretation:
        column_name = "Region"
        business_name = "Sales Region"
        role = SemanticRole.DIMENSION
        description = "Geographical sales region."
        synonyms = ["territory"]

    updated = _reconcile_interpretations(
        registry=None,
        interpretations=[FakeInterpretation()],
        schema=sample_schema(),
    )

    assert isinstance(updated, SemanticRegistry)
    assert len(updated.columns) == 1
    assert updated.columns[0].name == "Region"
    assert updated.columns[0].role_source == InferenceSource.MODEL
    assert updated.columns[0].status == MappingStatus.NEEDS_CONFIRM

    assert updated.identity.dataset_id == "dataset-123"
    assert updated.identity.table_name == "sales_data"


def test_reconciliation_returns_none_when_no_mapping_exists():
    updated = _reconcile_interpretations(
        registry=None,
        interpretations=[],
        schema=sample_schema(),
    )

    assert updated is None


def test_reconciliation_preserves_existing_and_adds_unmapped_column():
    existing_column = SemanticColumn(
        name="Revenue",
        business_name="Revenue",
        data_type="BIGINT",
        role=SemanticRole.MEASURE,
        role_source=InferenceSource.RULE,
        role_confidence=0.95,
        status=MappingStatus.AUTO,
    )

    registry = SemanticRegistry(
        version=1,
        identity=DatasetIdentity(
            dataset_id="dataset-123",
            table_name="sales_data",
            working_version=1,
            schema_fingerprint="test-fingerprint",
        ),
        settings=RegistrySettings(default_date=None),
        columns=[existing_column],
        metrics=[],
    )

    class FakeInterpretation:
        column_name = "Region"
        business_name = "Sales Region"
        role = SemanticRole.DIMENSION
        description = "Geographical sales region."
        synonyms = ["territory"]

    updated = _reconcile_interpretations(
        registry=registry,
        interpretations=[FakeInterpretation()],
        schema=sample_schema(),
    )

    assert len(updated.columns) == 2

    revenue = next(c for c in updated.columns if c.name == "Revenue")
    region = next(c for c in updated.columns if c.name == "Region")

    assert revenue.role_source == InferenceSource.RULE
    assert revenue.business_name == "Revenue"

    assert region.role_source == InferenceSource.MODEL
    assert region.status == MappingStatus.NEEDS_CONFIRM

from types import SimpleNamespace

import engine.semantic.semantic_builder as builder


def _patch_builder_pipeline(monkeypatch, schema):
    """Mock external pipeline dependencies for builder orchestration tests."""

    monkeypatch.setattr(
        builder,
        "extract_schema",
        lambda table_info: schema,
    )

    monkeypatch.setattr(
        builder,
        "profile_table",
        lambda **kwargs: {},
    )

    monkeypatch.setattr(
        builder,
        "sample_representative_values",
        lambda **kwargs: {"columns": {}},
    )

    monkeypatch.setattr(
        builder,
        "assemble_semantic_evidence",
        lambda **kwargs: {"columns": {}},
    )


def _valid_registry(schema):
    column = SemanticColumn(
        name="Revenue",
        business_name="Revenue",
        data_type="BIGINT",
        role=SemanticRole.MEASURE,
        role_source=InferenceSource.RULE,
        role_confidence=0.95,
        status=MappingStatus.AUTO,
    )

    return SemanticRegistry(
        version=1,
        identity=DatasetIdentity(
            dataset_id=schema["dataset_id"],
            table_name=schema["table_name"],
            working_version=schema["working_version"],
            schema_fingerprint="test-fingerprint",
        ),
        settings=RegistrySettings(default_date=None),
        columns=[column],
        metrics=[],
    )


def test_builder_does_not_require_ollama_when_all_columns_are_mapped(
    monkeypatch,
):
    schema = sample_schema()
    _patch_builder_pipeline(monkeypatch, schema)

    registry = _valid_registry(schema)

    monkeypatch.setattr(
        builder,
        "map_schema_to_registry",
        lambda schema: {
            "registry": registry,
            "unresolved_columns": [],
            "summary": {},
        },
    )

    validation = SimpleNamespace(
        is_valid=True,
        errors=[],
        warnings=[],
    )

    monkeypatch.setattr(
        builder,
        "validate_registry",
        lambda **kwargs: validation,
    )

    def ollama_must_not_be_called(**kwargs):
        raise AssertionError("Ollama should not be called.")

    monkeypatch.setattr(
        builder,
        "interpret_columns",
        ollama_must_not_be_called,
    )

    result = builder.build_semantic_registry(
        storage_manager=object(),
        table_info={},
        model=None,
    )

    assert result["registry"] is registry
    assert result["interpretations"] == []
    assert result["unresolved_columns"] == []
    assert result["validation"].is_valid is True
    assert result["summary"]["deterministic_mappings"] == 1
    assert result["summary"]["model_assisted_mappings"] == 0


def test_builder_returns_no_registry_when_model_returns_no_interpretations(
    monkeypatch,
):
    schema = sample_schema()
    _patch_builder_pipeline(monkeypatch, schema)

    monkeypatch.setattr(
        builder,
        "map_schema_to_registry",
        lambda schema: (_ for _ in ()).throw(
            ValueError(
                "No unambiguous semantic columns were found. "
                "A registry cannot be created without mapped columns."
            )
        ),
    )

    unresolved = [
        {
            "column_name": "Region",
            "data_type": "VARCHAR",
            "candidates": [],
            "reason": "No single unambiguous candidate was found.",
        }
    ]

    monkeypatch.setattr(
        builder,
        "_build_unresolved_report",
        lambda schema: unresolved,
    )

    monkeypatch.setattr(
        builder,
        "interpret_columns",
        lambda **kwargs: {"interpretations": []},
    )

    def validator_must_not_be_called(**kwargs):
        raise AssertionError("Cannot validate a missing registry.")

    monkeypatch.setattr(
        builder,
        "validate_registry",
        validator_must_not_be_called,
    )

    result = builder.build_semantic_registry(
        storage_manager=object(),
        table_info={},
        model="qwen2.5:3b",
    )

    assert result["registry"] is None
    assert result["interpretations"] == []
    assert len(result["unresolved_columns"]) == 1
    assert result["unresolved_columns"][0]["column_name"] == "Region"
    assert result["validation"] is None

    assert result["summary"]["mapped_columns"] == 0
    assert result["summary"]["unresolved_columns"] == 1
    assert result["summary"]["validation_passed"] is False


def test_builder_creates_provisional_registry_from_model_interpretation(
    monkeypatch,
):
    schema = sample_schema()
    _patch_builder_pipeline(monkeypatch, schema)

    monkeypatch.setattr(
        builder,
        "map_schema_to_registry",
        lambda schema: (_ for _ in ()).throw(
            ValueError(
                "No unambiguous semantic columns were found. "
                "A registry cannot be created without mapped columns."
            )
        ),
    )

    unresolved = [
        {
            "column_name": "Region",
            "data_type": "VARCHAR",
            "candidates": [],
            "reason": "No single unambiguous candidate was found.",
        }
    ]

    monkeypatch.setattr(
        builder,
        "_build_unresolved_report",
        lambda schema: unresolved,
    )

    class FakeInterpretation:
        column_name = "Region"
        business_name = "Sales Region"
        role = SemanticRole.DIMENSION
        description = "Geographical sales region."
        synonyms = ["territory"]

    interpretation = FakeInterpretation()

    monkeypatch.setattr(
        builder,
        "interpret_columns",
        lambda **kwargs: {
            "interpretations": [interpretation],
        },
    )

    validation = SimpleNamespace(
        is_valid=True,
        errors=[],
        warnings=[],
    )

    monkeypatch.setattr(
        builder,
        "validate_registry",
        lambda **kwargs: validation,
    )

    result = builder.build_semantic_registry(
        storage_manager=object(),
        table_info={},
        model="qwen2.5:3b",
    )

    registry = result["registry"]

    assert isinstance(registry, SemanticRegistry)
    assert len(registry.columns) == 1

    region = registry.columns[0]

    assert region.name == "Region"
    assert region.business_name == "Sales Region"
    assert region.role_source == InferenceSource.MODEL
    assert region.status == MappingStatus.NEEDS_CONFIRM
    assert region.role_confidence == 0.0

    assert result["validation"].is_valid is True
    assert result["unresolved_columns"] == []

    assert result["summary"]["mapped_columns"] == 1
    assert result["summary"]["model_assisted_mappings"] == 1
    assert result["summary"]["confirmation_required"] == 1

def test_builder_rejects_invalid_model_interpretation(
    monkeypatch,
):
    schema = sample_schema()
    _patch_builder_pipeline(monkeypatch, schema)

    monkeypatch.setattr(
        builder,
        "map_schema_to_registry",
        lambda schema: (_ for _ in ()).throw(
            ValueError(
                "No unambiguous semantic columns were found. "
                "A registry cannot be created without mapped columns."
            )
        ),
    )

    monkeypatch.setattr(
        builder,
        "_build_unresolved_report",
        lambda schema: [
            {
                "column_name": "Region",
                "data_type": "VARCHAR",
                "candidates": [],
                "reason": "No single unambiguous candidate was found.",
            }
        ],
    )

    class FakeInterpretation:
        column_name = "Region"
        business_name = "Sales Region"
        role = SemanticRole.DIMENSION
        description = "Geographical sales region."
        synonyms = ["territory"]

    monkeypatch.setattr(
        builder,
        "interpret_columns",
        lambda **kwargs: {
            "interpretations": [FakeInterpretation()],
        },
    )

    invalid_validation = SimpleNamespace(
        is_valid=False,
        errors=[
            SimpleNamespace(target="column:Region"),
        ],
        warnings=[],
    )

    monkeypatch.setattr(
        builder,
        "validate_registry",
        lambda **kwargs: invalid_validation,
    )

    result = builder.build_semantic_registry(
        storage_manager=object(),
        table_info={},
        model="qwen2.5:3b",
    )

    assert result["registry"] is None
    assert result["validation"] is None
    assert len(result["unresolved_columns"]) == 1
    assert result["unresolved_columns"][0]["column_name"] == "Region"
    assert result["summary"]["mapped_columns"] == 0
    
     