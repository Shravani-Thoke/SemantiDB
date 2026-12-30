
import json

from engine.semantic.evidence_assembler import assemble_semantic_evidence
from engine.semantic.ollama_interpreter import interpret_columns


def test_evidence_assembler_to_ollama_interpreter(monkeypatch):
    from engine.semantic import ollama_interpreter

    # 1. Schema extraction output
    schema = {
        "dataset_id": "integration_dataset",
        "table_name": "sales_data",
        "working_version": 1,
        "row_count": 4,
        "columns": [
            {"name": "Date", "data_type": "DATE"},
            {"name": "Revenue", "data_type": "BIGINT"},
        ],
    }

    # 2. Structural profiler output
    structural_profile = {
        "dataset_id": "integration_dataset",
        "table_name": "sales_data",
        "working_version": 1,
        "row_count": 4,
        "columns": {
            "Date": {
                "data_type": "DATE",
                "evidence": {
                    "row_count": 4,
                    "non_null_count": 4,
                    "n_unique": 4,
                    "unique_ratio": 1.0,
                    "missing_ratio": 0.0,
                    "integer_valued": None,
                    "sequential": None,
                    "minimum": "2026-12-01",
                    "maximum": "2026-12-04",
                    "share_negative": None,
                    "average_text_length": None,
                    "average_word_count": None,
                    "leading_zeros": None,
                },
            },
            "Revenue": {
                "data_type": "BIGINT",
                "evidence": {
                    "row_count": 4,
                    "non_null_count": 4,
                    "n_unique": 4,
                    "unique_ratio": 1.0,
                    "missing_ratio": 0.0,
                    "integer_valued": True,
                    "sequential": None,
                    "minimum": 10000,
                    "maximum": 40000,
                    "share_negative": 0.0,
                    "average_text_length": None,
                    "average_word_count": None,
                    "leading_zeros": None,
                },
            },
        },
    }

    # 3. Representative sampler output
    representative_samples = {
        "dataset_id": "integration_dataset",
        "table_name": "sales_data",
        "working_version": 1,
        "sample_size_limit": 2,
        "columns": {
            "Date": {
                "status": "sampled",
                "reason": None,
                "sample_values": [
                    "2026-12-01",
                    "2026-12-02",
                ],
                "sample_count": 2,
            },
            "Revenue": {
                "status": "sampled",
                "reason": None,
                "sample_values": [10000, 20000],
                "sample_count": 2,
            },
        },
    }

    # 4. Assemble semantic evidence
    evidence = assemble_semantic_evidence(
        schema=schema,
        structural_profile=structural_profile,
        representative_samples=representative_samples,
    )

    # Verify assembled evidence identity
    assert evidence["dataset"]["dataset_id"] == "integration_dataset"
    assert evidence["dataset"]["working_version"] == 1

    # 5. Mock local Ollama response
    fake_response = {
        "interpretations": [
            {
                "column_name": "Date",
                "business_name": "Transaction Date",
                "role": "date",
                "description": "Date associated with a sales transaction.",
                "synonyms": ["sales date"],
                "confidence": "medium",
                "reasoning": "Supported by DATE type and date samples.",
            },
            {
                "column_name": "Revenue",
                "business_name": "Revenue",
                "role": "measure",
                "description": "Numeric value associated with revenue.",
                "synonyms": ["sales revenue"],
                "confidence": "medium",
                "reasoning": "Numeric evidence supports a measure role.",
            },
        ]
    }

    monkeypatch.setattr(
        ollama_interpreter,
        "_call_ollama",
        lambda *args, **kwargs: json.dumps(fake_response),
    )

    # 6. Pass assembler output directly into interpreter
    result = interpret_columns(
        evidence=evidence,
        target_columns=["Date", "Revenue"],
        model="test-model",
    )

    # 7. Verify final result
    assert len(result["interpretations"]) == 2

    returned_columns = {
        item["column_name"]
        for item in result["interpretations"]
    }

    assert returned_columns == {"Date", "Revenue"}

    roles = {
        item["column_name"]: item["role"]
        for item in result["interpretations"]
    }

    assert roles["Date"] == "date"
    assert roles["Revenue"] == "measure"

    # Assembler evidence should remain unchanged.
    assert evidence["dataset"]["working_version"] == 1
    assert len(evidence["columns"]) == 2
