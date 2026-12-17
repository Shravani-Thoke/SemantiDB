import pytest
from pydantic import ValidationError

from engine.llm.models import (
    CandidateClassification,
    OllamaClassificationResponse,
)


def test_valid_classification():
    response = OllamaClassificationResponse(
        results=[
            {
                "candidate_id": "candidate_1",
                "classification": "table_header",
                "confidence": "high",
                "reason": "Contains labels describing the columns below.",
            }
        ]
    )

    assert len(response.results) == 1
    assert response.results[0].classification == "table_header"


def test_invalid_classification():
    with pytest.raises(ValidationError):
        CandidateClassification(
            candidate_id="candidate_1",
            classification="maybe_header",
            confidence="high",
            reason="Unclear row.",
        )


def test_invalid_confidence():
    with pytest.raises(ValidationError):
        CandidateClassification(
            candidate_id="candidate_1",
            classification="table_header",
            confidence="very_high",
            reason="Looks like a header.",
        )


def test_extra_field_rejected():
    with pytest.raises(ValidationError):
        CandidateClassification(
            candidate_id="candidate_1",
            classification="table_header",
            confidence="high",
            reason="Looks like a header.",
            extra_field="not_allowed",
        )


def test_empty_results_rejected():
    with pytest.raises(ValidationError):
        OllamaClassificationResponse(results=[])


if __name__ == "__main__":
    pytest.main([__file__, "-v"])