from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


CandidateClassificationType = Literal[
    "table_header",
    "title",
    "description",
    "subtotal_or_summary",
    "ambiguous",
]

ConfidenceLevel = Literal[
    "high",
    "medium",
    "low",
]


class CandidateClassification(BaseModel):
    """Classification returned by Ollama for one candidate row."""

    model_config = ConfigDict(extra="forbid")

    candidate_id: str = Field(min_length=1)
    classification: CandidateClassificationType
    confidence: ConfidenceLevel
    reason: str = Field(min_length=1, max_length=300)


class OllamaClassificationResponse(BaseModel):
    """Structured response returned by Ollama."""

    model_config = ConfigDict(extra="forbid")

    results: list[CandidateClassification] = Field(min_length=1)
