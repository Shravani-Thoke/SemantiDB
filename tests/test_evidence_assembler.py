import pytest

from engine.semantic.evidence_assembler import assemble_semantic_evidence


def _structural_evidence(row_count=3, non_null_count=3, n_unique=2):
    return {
        "row_count": row_count,
        "non_null_count": non_null_count,
        "n_unique": n_unique,
        "unique_ratio": n_unique / non_null_count if non_null_count else 0.0,
        "missing_ratio": (
            (row_count - non_null_count) / row_count if row_count else 0.0
        ),
        "minimum": 10,
        "maximum": 30,
    }


@pytest.fixture
def inputs():
    schema = {
        "table_name": "dataset_abc123",
        "dataset_id": "dataset-1",
        "working_version": 2,
        "row_count": 3,
        "columns": [
            {"name": "Revenue", "data_type": "BIGINT"},
            {"name": "Customer Email", "data_type": "VARCHAR"},
        ],
    }

    structural_profile = {
        "table_name": "dataset_abc123",
        "dataset_id": "dataset-1",
        "working_version": 2,
        "row_count": 3,
        "columns": {
            "Revenue": {
                "data_type": "BIGINT",
                "evidence": _structural_evidence(),
            },
            "Customer Email": {
                "data_type": "VARCHAR",
                "evidence": _structural_evidence(
                    row_count=3, non_null_count=2, n_unique=2
                ),
            },
        },
    }

    pattern_results = {
        "Revenue": {
            "total_values": 2,
            "unmatched_count": 0,
            "patterns": [
                {
                    "description": "numeric integer string",
                    "category": "numeric",
                    "sample_count": 2,
                    "match_count": 2,
                    "frequency": 1.0,
                }
            ],
        }
    }

    representative_samples = {
        "table_name": "dataset_abc123",
        "dataset_id": "dataset-1",
        "working_version": 2,
        "sample_size_limit": 5,
        "columns": {
            "Revenue": {
                "status": "sampled",
                "reason": None,
                "sample_values": [100, 200],
                "sample_count": 2,
            },
            "Customer Email": {
                "status": "excluded",
                "reason": "Sensitive column name detected",
                "sample_values": [],
                "sample_count": 0,
            },
        },
    }

    return schema, structural_profile, pattern_results, representative_samples


def test_assembles_schema_structural_patterns_and_samples(inputs):
    schema, structural, patterns, samples = inputs

    result = assemble_semantic_evidence(
        schema,
        structural,
        patterns,
        samples,
    )

    assert result["dataset"] == {
        "dataset_id": "dataset-1",
        "table_name": "dataset_abc123",
        "working_version": 2,
        "row_count": 3,
    }

    revenue = result["columns"][0]
    assert revenue["name"] == "Revenue"
    assert revenue["sample_values"] == [100, 200]
    assert revenue["observed_patterns"]["total_values"] == 2
    assert revenue["sampling"]["status"] == "sampled"

    email = result["columns"][1]
    assert email["sample_values"] == []
    assert email["sampling"]["status"] == "excluded"


def test_sensitive_excluded_column_does_not_leak_values(inputs):
    schema, structural, patterns, samples = inputs
    result = assemble_semantic_evidence(schema, structural, patterns, samples)

    email = result["columns"][1]
    assert email["sample_values"] == []
    assert email["sampling"]["status"] == "excluded"


def test_rejects_dataset_version_mismatch(inputs):
    schema, structural, patterns, samples = inputs
    samples["working_version"] = 3

    with pytest.raises(ValueError, match="different dataset version"):
        assemble_semantic_evidence(schema, structural, patterns, samples)


def test_rejects_schema_and_profile_column_mismatch(inputs):
    schema, structural, patterns, samples = inputs
    del structural["columns"]["Revenue"]

    with pytest.raises(ValueError, match="columns do not match"):
        assemble_semantic_evidence(schema, structural, patterns, samples)


def test_rejects_pattern_sample_count_mismatch(inputs):
    schema, structural, patterns, samples = inputs
    patterns["Revenue"]["total_values"] = 1

    with pytest.raises(ValueError, match="does not match"):
        assemble_semantic_evidence(schema, structural, patterns, samples)


def test_rejects_sample_count_mismatch(inputs):
    schema, structural, patterns, samples = inputs
    samples["columns"]["Revenue"]["sample_count"] = 1

    with pytest.raises(ValueError, match="sample_count does not match"):
        assemble_semantic_evidence(schema, structural, patterns, samples)


def test_rejects_structural_row_count_mismatch(inputs):
    schema, structural, patterns, samples = inputs
    structural["columns"]["Revenue"]["evidence"]["row_count"] = 4

    with pytest.raises(ValueError, match="row count does not match"):
        assemble_semantic_evidence(schema, structural, patterns, samples)


def test_omits_samples_when_sampling_was_not_requested(inputs):
    schema, structural, patterns, _ = inputs
    result = assemble_semantic_evidence(schema, structural, patterns)

    revenue = result["columns"][0]
    assert revenue["sample_values"] == []
    assert revenue["sampling"]["status"] == "not_requested"
    assert revenue["observed_patterns"]["total_values"] == 2
    assert len(revenue["observed_patterns"]["patterns"]) == 1


def test_rejects_unknown_pattern_column(inputs):
    schema, structural, patterns, samples = inputs
    patterns["Unknown"] = {
        "total_values": 0,
        "unmatched_count": 0,
        "patterns": [],
    }

    with pytest.raises(ValueError, match="unknown columns"):
        assemble_semantic_evidence(schema, structural, patterns, samples)
