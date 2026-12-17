
from typing import Any, Literal

from pydantic import BaseModel, Field


class TableCandidateProfile(BaseModel):
    """A possible table header discovered by Python."""

    candidate_id: str
    header_row: int
    column_indexes: list[int]
    score: float

    # Filled after Ollama classification.
    classification: Literal[
        "table_header",
        "title",
        "description",
        "subtotal_or_summary",
        "ambiguous",
    ] | None = None

    confidence: Literal[
        "high",
        "medium",
        "low",
    ] | None = None

    reason: str | None = None



class TableRegionProfile(BaseModel):
    """Detected table boundaries and table-specific profiling data."""

    header_row: int
    first_data_row: int | None = None
    last_data_row: int | None = None

    column_indexes: list[int] = Field(default_factory=list)
    column_names: list[str] = Field(default_factory=list)
    column_types: dict[str, str] = Field(default_factory=dict)

    data_row_count: int = 0
    data_density: float = 0.0
    header_confidence: float = 0.0

    excluded_rows: list[dict[str, Any]] = Field(
        default_factory=list
    )
    warnings: list[str] = Field(default_factory=list)



class SheetProfile(BaseModel):
    sheet_name: str

    # Basic sheet dimensions
    total_rows: int = 0
    total_columns: int = 0
    non_empty_rows: int = 0
    non_empty_columns: int = 0
    data_density: float = 0.0

    # Header information
    header_row: int | None = None
    header_confidence: float = 0.0
    column_names: list[str] = Field(default_factory=list)

    # Data characteristics
    column_types: dict[str, str] = Field(default_factory=dict)
    data_row_count: int = 0
    analytical_columns: list[str] = Field(default_factory=list)

    # Structural classification
    structure_type: Literal[
        "transaction_table",
        "summary_table",
        "descriptive_content",
        "unknown"
    ] = "unknown"

    # Data preview and warnings
    preview: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    is_empty: bool = False

    # Contextual content candidates
    context_candidates: list[dict[str, Any]] = Field(
        default_factory=list
    )

    # Multiple-table detection
    table_candidates: list[TableCandidateProfile] = Field(
        default_factory=list
    )

    table_regions: list[TableRegionProfile] = Field(
        default_factory=list
    )

    table_detection_status: Literal[
        "not_run",
        "success",
        "unavailable",
        "failed",
    ] = "not_run"


class SheetRecommendation(BaseModel):
    sheet_name: str
    suitability_score: float = 0.0
    reasons: list[str] = Field(default_factory=list)
    recommended: bool = False
    structure_type: str = "unknown"
