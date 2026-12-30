
from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


# --------------------------------------------------
# Shared configuration
# --------------------------------------------------

class SemanticModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        use_enum_values=True,
    )


# --------------------------------------------------
# Controlled semantic vocabulary
# --------------------------------------------------

class SemanticRole(str, Enum):
    DATE = "date"
    MEASURE = "measure"
    DIMENSION = "dimension"
    ID = "id"
    TEXT = "text"


class InferenceSource(str, Enum):
    RULE = "rule"
    MODEL = "model"
    USER = "user"


class MappingStatus(str, Enum):
    AUTO = "auto"
    FLAGGED = "flagged"
    NEEDS_CONFIRM = "needs_confirm"
    CONFIRMED = "confirmed"
    LOCKED = "locked"


class ConfidenceLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class SynonymSource(str, Enum):
    HINT = "hint"
    HEADER = "header"
    MODEL = "model"
    USER = "user"


class Additivity(str, Enum):
    ADDITIVE = "additive"
    SEMI_ADDITIVE = "semi_additive"
    NON_ADDITIVE = "non_additive"


class AggregationFunction(str, Enum):
    SUM = "sum"
    AVG = "avg"
    MIN = "min"
    MAX = "max"


# --------------------------------------------------
# Dataset identity
# --------------------------------------------------

class DatasetIdentity(SemanticModel):
    dataset_id: str = Field(min_length=1)
    table_name: str = Field(min_length=1)
    working_version: int = Field(ge=0)
    schema_fingerprint: str = Field(min_length=1)


# --------------------------------------------------
# Structural evidence
# --------------------------------------------------

class StructuralEvidence(SemanticModel):
    row_count: int = Field(ge=0)
    non_null_count: int = Field(ge=0)
    n_unique: int = Field(ge=0)

    unique_ratio: float = Field(ge=0, le=1)
    missing_ratio: float = Field(ge=0, le=1)

    integer_valued: bool | None = None
    sequential: float | None = Field(default=None, ge=0, le=1)

    minimum: int | float | str | None = None
    maximum: int | float | str | None = None

    share_negative: float | None = Field(
        default=None, ge=0, le=1
    )

    average_text_length: float | None = Field(
        default=None, ge=0
    )
    average_word_count: float | None = Field(
        default=None, ge=0
    )

    leading_zeros: bool | None = None

    @model_validator(mode="after")
    def validate_counts(self):
        if self.non_null_count > self.row_count:
            raise ValueError(
                "non_null_count cannot exceed row_count."
            )

        if self.n_unique > self.non_null_count:
            raise ValueError(
                "n_unique cannot exceed non_null_count."
            )

        return self

# --------------------------------------------------
# Observed value patterns
# --------------------------------------------------

class ObservedPattern(SemanticModel):
    description: str = Field(min_length=1)
    category: str = Field(min_length=1)

    sample_count: int = Field(ge=0)
    match_count: int = Field(ge=0)

    frequency: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def validate_pattern_counts(self):
        if self.match_count > self.sample_count:
            raise ValueError(
                "match_count cannot exceed sample_count."
            )

        return self


class PatternDetectionResult(SemanticModel):
    total_values: int = Field(ge=0)
    unmatched_count: int = Field(ge=0)

    patterns: list[ObservedPattern] = Field(
        default_factory=list
    )

# --------------------------------------------------
# Synonyms
# --------------------------------------------------

class SemanticSynonym(SemanticModel):
    word: str = Field(min_length=1, max_length=100)
    source: SynonymSource


# --------------------------------------------------
# Semantic column
# --------------------------------------------------

class SemanticColumn(SemanticModel):
    name: str = Field(min_length=1)
    business_name: str = Field(min_length=1)

    data_type: str = Field(min_length=1)
    role: SemanticRole

    role_source: InferenceSource
    role_confidence: float = Field(ge=0, le=1)

    status: MappingStatus = MappingStatus.AUTO

    evidence: StructuralEvidence | None = None

    description: str = Field(default="", max_length=500)

    unit: str | None = None
    format: str | None = None

    additivity: Additivity | None = None
    aggregation_confidence: float | None = Field(
        default=None, ge=0, le=1
    )

    allowed_aggregations: list[AggregationFunction] = Field(
        default_factory=list
    )

    synonyms: list[SemanticSynonym] = Field(
        default_factory=list
    )

    # Category values remain local.
    values: list[str | int | float | bool] | None = Field(
        default=None, max_length=200
    )

    locked: bool = False

    @model_validator(mode="after")
    def validate_aggregation_metadata(self):
        if self.role != SemanticRole.MEASURE:
            if self.additivity is not None:
                raise ValueError(
                    "Only measure columns can define additivity."
                )

            if self.allowed_aggregations:
                raise ValueError(
                    "Only measure columns can define aggregations."
                )

        if self.additivity is not None:
            if self.aggregation_confidence is None:
                raise ValueError(
                    "Aggregation confidence is required "
                    "when additivity is defined."
                )

        if self.locked and self.status != MappingStatus.LOCKED:
            raise ValueError(
                "Locked columns must have locked status."
            )

        return self


# --------------------------------------------------
# Structured metric definitions
# --------------------------------------------------

class MetricBase(SemanticModel):
    name: str = Field(min_length=1)
    label: str = Field(min_length=1)

    format: str = "number"
    description: str = ""

    synonyms: list[SemanticSynonym] = Field(
        default_factory=list
    )

    source: InferenceSource
    confidence: float = Field(ge=0, le=1)

    status: MappingStatus = MappingStatus.AUTO
    locked: bool = False

    @model_validator(mode="after")
    def validate_locked_status(self):
        if self.locked and self.status != MappingStatus.LOCKED:
            raise ValueError(
                "Locked metrics must have locked status."
            )

        return self


class AggregateMetric(MetricBase):
    kind: Literal["agg"]
    agg: AggregationFunction
    column: str = Field(min_length=1)


class CountDistinctMetric(MetricBase):
    kind: Literal["count_distinct"]
    column: str = Field(min_length=1)


class RatioTerm(SemanticModel):
    agg: Literal["sum"]
    column: str = Field(min_length=1)


class RatioMetric(MetricBase):
    kind: Literal["ratio"]
    numerator: RatioTerm
    denominator: RatioTerm


class WeightedAverageMetric(MetricBase):
    kind: Literal["weighted_avg"]
    value: str = Field(min_length=1)
    weight: str = Field(min_length=1)


MetricDefinition = Annotated[
    Union[
        AggregateMetric,
        CountDistinctMetric,
        RatioMetric,
        WeightedAverageMetric,
    ],
    Field(discriminator="kind"),
]


# --------------------------------------------------
# Registry settings
# --------------------------------------------------

class RegistrySettings(SemanticModel):
    default_date: str | None = None

    fiscal_year_start_month: int = Field(
        default=1, ge=1, le=12
    )

    currency: str | None = None
    locale: str = "en-IN"


# --------------------------------------------------
# Complete semantic registry
# --------------------------------------------------

class SemanticRegistry(SemanticModel):
    version: int = Field(default=1, ge=1)

    identity: DatasetIdentity
    settings: RegistrySettings = Field(
        default_factory=RegistrySettings
    )

    columns: list[SemanticColumn] = Field(min_length=1)
    metrics: list[MetricDefinition] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_registry(self):
        column_names = [column.name for column in self.columns]

        if len(column_names) != len(set(column_names)):
            raise ValueError(
                "Duplicate physical column names found."
            )

        metric_names = [metric.name for metric in self.metrics]

        if len(metric_names) != len(set(metric_names)):
            raise ValueError(
                "Duplicate metric names found."
            )

        if self.settings.default_date is not None:
            if self.settings.default_date not in column_names:
                raise ValueError(
                    "Default date column does not exist "
                    "in the semantic registry."
                )

        return self
