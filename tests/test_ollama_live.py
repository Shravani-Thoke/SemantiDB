
from engine.semantic.ollama_interpreter import interpret_columns


def test_qwen_semantic_interpretation():
    evidence = {
        "dataset": {
            "dataset_id": "integration_test",
            "table_name": "sales_data",
            "working_version": 1,
            "row_count": 4,
        },
        "columns": [
            {
                "name": "Date",
                "data_type": "DATE",
                "structural_evidence": {
                    "non_null_count": 4,
                    "distinct_count": 4,
                },
                "observed_patterns": [],
                "sample_values": [
                    "2026-12-01",
                    "2026-12-02",
                ],
            },
            {
                "name": "Revenue",
                "data_type": "BIGINT",
                "structural_evidence": {
                    "non_null_count": 4,
                    "distinct_count": 4,
                },
                "observed_patterns": [],
                "sample_values": [
                    10000,
                    20000,
                ],
            },
        ],
    }

    result = interpret_columns(
        evidence=evidence,
        target_columns=["Date", "Revenue"],
        model="qwen2.5:3b",
    )

    print("\nOllama semantic interpretation:")
    print(result)

    interpretations = result["interpretations"]

    assert len(interpretations) == 2

    returned_columns = {
        item["column_name"]
        for item in interpretations
    }

    assert returned_columns == {"Date", "Revenue"}

    for item in interpretations:
        assert item["business_name"]
        assert item["description"]
        assert item["role"] in {
            "date",
            "measure",
            "dimension",
            "id",
            "text",
        }
        assert item["confidence"] in {
            "low",
            "medium",
            "high",
        }
