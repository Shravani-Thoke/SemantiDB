
from typing import Any, Literal

from pydantic import BaseModel, Field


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


class SheetRecommendation(BaseModel):
    sheet_name: str
    suitability_score: float = 0.0
    reasons: list[str] = Field(default_factory=list)
    recommended: bool = False
    structure_type: str = "unknown"
