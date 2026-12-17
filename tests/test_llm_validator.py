import pytest

from engine.llm.models import OllamaClassificationResponse
from engine.llm.validator import validate_candidate_results


def make_result(candidate_id):
    return {
        "candidate_id": candidate_id,
        "classification": "table_header",
        "confidence": "high",
        "reason": "Contains column labels.",
    }


def test_valid_candidate_ids():
    response = OllamaClassificationResponse(
        results=[
            make_result("candidate_1"),
            make_result("candidate_2"),
        ]
    )

    result = validate_candidate_results(
        response,
        ["candidate_1", "candidate_2"],
    )

    assert len(result) == 2
    assert "candidate_1" in result


def test_duplicate_candidate_ids():
    response = OllamaClassificationResponse(
        results=[
            make_result("candidate_1"),
            make_result("candidate_1"),
        ]
    )

    with pytest.raises(ValueError, match="duplicate"):
        validate_candidate_results(
            response,
            ["candidate_1", "candidate_2"],
        )


def test_unknown_candidate_id():
    response = OllamaClassificationResponse(
        results=[make_result("candidate_99")]
    )

    with pytest.raises(ValueError, match="Unknown IDs"):
        validate_candidate_results(
            response,
            ["candidate_1"],
        )


def test_missing_candidate_id():
    response = OllamaClassificationResponse(
        results=[make_result("candidate_1")]
    )

    with pytest.raises(ValueError, match="Missing IDs"):
        validate_candidate_results(
            response,
            ["candidate_1", "candidate_2"],
        )


def test_duplicate_python_candidate_ids():
    response = OllamaClassificationResponse(
        results=[make_result("candidate_1")]
    )

    with pytest.raises(ValueError, match="Python candidate IDs"):
        validate_candidate_results(
            response,
            ["candidate_1", "candidate_1"],
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])