"""Structured output schemas for the extraction stage."""

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

FieldStatus = Literal["found", "not_found"]
SCORED_FIELDS: tuple[str, ...] = ("method", "dataset", "task", "main_findings", "limitations")


class ExtractionConfidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ExtractedField(BaseModel):
    """One scored field with its status, extracted value, cited block ID, and verbatim quote."""

    status: FieldStatus = Field(
        ...,
        description=(
            "Use 'found' only when explicitly supported by a provided block; otherwise 'not_found'."
        ),
    )
    value: str | None = Field(
        default=None,
        description=(
            "Concise value supported strictly by the cited block, or empty/null when 'not_found'."
        ),
    )
    block_id: str | None = Field(
        default=None,
        description=(
            "Exact ID of the supporting block (e.g. 'B3'), or null when status is 'not_found'."
        ),
    )
    quote: str | None = Field(
        default=None,
        description=(
            "Exact verbatim quote copied from the cited block, or null when status is 'not_found'."
        ),
    )


class ExtractedPaperInfo(BaseModel):
    """Structured extraction output for one research paper."""

    paper_type: str = Field(
        ...,
        description=(
            "Type of the paper, e.g. empirical study, literature review, conceptual paper, "
            "theoretical discussion, case study, or mixed-methods study."
        ),
    )
    method: ExtractedField = Field(
        ..., description="Research method or study design explicitly used in the paper."
    )
    dataset: ExtractedField = Field(
        ...,
        description=(
            "Dataset, data source, participants, corpus, or study material used in the paper. "
            "Return status 'not_found' if no empirical dataset exists."
        ),
    )
    task: ExtractedField = Field(
        ..., description="Main research objective, task, or analytical focus of the paper."
    )
    main_findings: ExtractedField = Field(
        ..., description="Most important findings explicitly supported by the provided blocks."
    )
    limitations: ExtractedField = Field(
        ...,
        description=(
            "Limitations explicitly stated in the provided blocks. "
            "Return status 'not_found' if none are explicitly stated."
        ),
    )
    relevance_to_research_question: str = Field(
        ..., description="How the paper relates to the research question."
    )
    confidence: ExtractionConfidence = Field(..., description="Confidence level of the extraction.")
