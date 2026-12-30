
import json

import pytest

from engine.semantic.ollama_interpreter import (
    OllamaConfigurationError,
    OllamaConnectionError,
    OllamaResponseError,
    SemanticInterpretationResponse,
    _build_prompt,
    _validate_evidence,
    _validate_local_url,
    interpret_columns,
)


# ---------------------------------------------------------
# Fixtures
# ---------------------------------------------------------

@pytest.fixture
def sample_evidence():
    return {
        "dataset": {
            "dataset_id": "dataset_123",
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
                "sample_values": ["2026-01-01", "2026-01-02"],
            },
            {
                "name": "Revenue",
                "data_type": "BIGINT",
                "structural_evidence": {
                    "non_null_count": 4,
                    "distinct_count": 4,
                },
                "observed_patterns": [],
                "sample_values": [10000, 20000],
            },
        ],
    }


@pytest.fixture
def valid_response():
    return {
        "interpretations": [
            {
                "column_name": "Revenue",
                "business_name": "Revenue",
                "role": "measure",
                "description": "Monetary revenue generated from sales.",
                "synonyms": ["sales revenue", "income"],
                "confidence": "high",
                "reasoning": "The column contains numeric values.",
            }
        ]
    }


# ---------------------------------------------------------
# URL validation
# ---------------------------------------------------------

@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:11434",
        "http://localhost:11434",
        "http://[::1]:11434",
    ],
)
def test_accepts_local_ollama_urls(url):
    assert _validate_local_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://192.168.1.10:11434",
        "http://example.com",
        "http://user:password@localhost:11434",
        "http://localhost:11434?key=value",
    ],
)
def test_rejects_non_local_or_unsafe_urls(url):
    with pytest.raises(OllamaConfigurationError):
        _validate_local_url(url)


# ---------------------------------------------------------
# Evidence validation
# ---------------------------------------------------------

def test_validates_and_filters_requested_columns(sample_evidence):
    result = _validate_evidence(
        sample_evidence,
        ["Revenue"],
    )

    assert len(result) == 1
    assert result[0]["name"] == "Revenue"


def test_rejects_missing_target_column(sample_evidence):
    with pytest.raises(ValueError, match="Unknown target columns"):
        _validate_evidence(
            sample_evidence,
            ["Profit"],
        )


def test_rejects_empty_target_columns(sample_evidence):
    with pytest.raises(ValueError, match="At least one target column"):
        _validate_evidence(
            sample_evidence,
            [],
        )


def test_rejects_duplicate_target_columns(sample_evidence):
    with pytest.raises(ValueError, match="Duplicate target columns"):
        _validate_evidence(
            sample_evidence,
            ["Revenue", "Revenue"],
        )


def test_rejects_duplicate_evidence_columns(sample_evidence):
    sample_evidence["columns"].append(
        sample_evidence["columns"][1].copy()
    )

    with pytest.raises(ValueError, match="Duplicate evidence column"):
        _validate_evidence(
            sample_evidence,
            ["Revenue"],
        )


def test_rejects_empty_evidence_columns(sample_evidence):
    sample_evidence["columns"] = []

    with pytest.raises(ValueError, match="Evidence must contain columns"):
        _validate_evidence(
            sample_evidence,
            ["Revenue"],
        )


# ---------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------

def test_prompt_contains_only_requested_column(sample_evidence):
    selected = _validate_evidence(
        sample_evidence,
        ["Revenue"],
    )

    prompt = _build_prompt(
        sample_evidence["dataset"],
        selected,
    )

    assert "Revenue" in prompt
    assert "Date" not in prompt



def test_prompt_restricts_llm_responsibilities(sample_evidence):
    selected = _validate_evidence(
        sample_evidence,
        ["Revenue"],
    )

    prompt = _build_prompt(
        sample_evidence["dataset"],
        selected,
    )

    assert "Do not create SQL" in prompt
    assert "Do not calculate totals" in prompt
    assert "Do not change or invent physical column names" in prompt


# ---------------------------------------------------------
# Structured response validation
# ---------------------------------------------------------

def test_valid_structured_response(valid_response):
    result = SemanticInterpretationResponse.model_validate(
        valid_response
    )

    assert len(result.interpretations) == 1
    assert result.interpretations[0].column_name == "Revenue"


def test_rejects_invalid_semantic_role(valid_response):
    valid_response["interpretations"][0]["role"] = "unknown"

    with pytest.raises(Exception):
        SemanticInterpretationResponse.model_validate(
            valid_response
        )


def test_rejects_missing_required_fields():
    with pytest.raises(Exception):
        SemanticInterpretationResponse.model_validate(
            {"interpretations": [{"column_name": "Revenue"}]}
        )


# ---------------------------------------------------------
# Interpreter response validation
# ---------------------------------------------------------

def test_interpreter_accepts_valid_response(
    sample_evidence,
    valid_response,
    monkeypatch,
):
    from engine.semantic import ollama_interpreter

    monkeypatch.setattr(
        ollama_interpreter,
        "_call_ollama",
        lambda *args, **kwargs: json.dumps(valid_response),
    )

    result = interpret_columns(
        evidence=sample_evidence,
        target_columns=["Revenue"],
        model="test-model",
    )

    assert result["interpretations"][0]["column_name"] == "Revenue"
    assert result["interpretations"][0]["role"] == "measure"


def test_interpreter_rejects_missing_interpretation(
    sample_evidence,
    monkeypatch,
):
    from engine.semantic import ollama_interpreter

    monkeypatch.setattr(
        ollama_interpreter,
        "_call_ollama",
        lambda *args, **kwargs: json.dumps(
            {"interpretations": []}
        ),
    )

    with pytest.raises(OllamaResponseError):
        interpret_columns(
            evidence=sample_evidence,
            target_columns=["Revenue"],
            model="test-model",
        )


def test_interpreter_rejects_extra_interpretation(
    sample_evidence,
    monkeypatch,
):
    from engine.semantic import ollama_interpreter

    response = {
        "interpretations": [
            {
                "column_name": "Revenue",
                "business_name": "Revenue",
                "role": "measure",
                "description": "Revenue amount.",
                "synonyms": [],
                "confidence": "high",
                "reasoning": "Numeric values.",
            },
            {
                "column_name": "Date",
                "business_name": "Date",
                "role": "date",
                "description": "Transaction date.",
                "synonyms": [],
                "confidence": "high",
                "reasoning": "Date values.",
            },
        ]
    }

    monkeypatch.setattr(
        ollama_interpreter,
        "_call_ollama",
        lambda *args, **kwargs: json.dumps(response),
    )

    with pytest.raises(OllamaResponseError):
        interpret_columns(
            evidence=sample_evidence,
            target_columns=["Revenue"],
            model="test-model",
        )


def test_interpreter_rejects_invalid_json(
    sample_evidence,
    monkeypatch,
):
    from engine.semantic import ollama_interpreter

    monkeypatch.setattr(
        ollama_interpreter,
        "_call_ollama",
        lambda *args, **kwargs: "not valid json",
    )

    with pytest.raises(OllamaResponseError):
        interpret_columns(
            evidence=sample_evidence,
            target_columns=["Revenue"],
            model="test-model",
        )


# ---------------------------------------------------------
# Connection error handling
# ---------------------------------------------------------

def test_interpreter_handles_connection_failure(
    sample_evidence,
    monkeypatch,
):
    from engine.semantic import ollama_interpreter

    def fake_call_ollama(*args, **kwargs):
        raise OllamaConnectionError("Ollama unavailable")

    monkeypatch.setattr(
        ollama_interpreter,
        "_call_ollama",
        fake_call_ollama,
    )

    with pytest.raises(OllamaConnectionError):
        interpret_columns(
            evidence=sample_evidence,
            target_columns=["Revenue"],
            model="test-model",
        )
