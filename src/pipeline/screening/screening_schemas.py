from collections.abc import Sequence
from enum import Enum
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


def format_criteria_list(criteria: List[str]) -> str:
    if not criteria:
        return "None specified."
    return "\n".join(f"- {item}" for item in criteria)


class ScreeningDecision(str, Enum):
    """
    Final screening decision for one paper.
    """

    INCLUDE = "include"
    EXCLUDE = "exclude"
    UNCERTAIN = "uncertain"


class PublicationYearFilter(BaseModel):
    min_year: Optional[int] = None
    max_year: Optional[int] = None


class ReviewProtocol(BaseModel):
    research_question: str

    inclusion_criteria: List[str] = Field(default_factory=list)

    exclusion_criteria: List[str] = Field(default_factory=list)

    publication_year: PublicationYearFilter = PublicationYearFilter()

    additional_instructions: Optional[str] = None

    def format_inclusion_criteria(self) -> str:
        return format_criteria_list(self.inclusion_criteria)

    def format_exclusion_criteria(self) -> str:
        return format_criteria_list(self.exclusion_criteria)


class ResearchPaper(BaseModel):
    """
    Minimal paper schema expected from the Search Agent.
    This mirrors the Search Agent output, but keeps relevance_score optional
    because raw OpenAlex/search output may not always contain it.
    """

    title: str = Field(..., description="Official title of the paper.")
    abstract: str = Field(
        default="No abstract available.", description="Paper abstract or fallback text."
    )
    year: Optional[int] = Field(None, description="Publication year.")
    authors: List[str] = Field(default_factory=list, description="Author names.")
    doi: Optional[str] = Field(None, description="Digital Object Identifier URL.")
    url: Optional[str] = Field(None, description="Landing page or PDF URL.")
    relevance_score: Optional[int] = Field(
        None, description="Optional score from the Search Agent."
    )
    openalex_id: Optional[str] = Field(None, description="Bare OpenAlex work ID, e.g. W123.")
    pdf_url: Optional[str] = Field(None, description="Open-access PDF URL found at search time.")
    venue: Optional[str] = Field(None, description="Journal or venue name.")


class SearchAgentOutput(BaseModel):
    """
    Input container for papers coming from the Search Agent.
    """

    papers: List[ResearchPaper] = Field(default_factory=list)


class InclusionCheck(BaseModel):
    """The model's verdict on one numbered inclusion criterion."""

    criterion_id: str = Field(..., description="The criterion's id, e.g. I1.")
    status: Literal["met", "not_met", "unclear"]
    evidence: str = Field(..., description="A brief phrase from the title/abstract.")


class ExclusionCheck(BaseModel):
    """The model's verdict on one numbered exclusion criterion."""

    criterion_id: str = Field(..., description="The criterion's id, e.g. E1.")
    status: Literal["triggered", "not_triggered", "unclear"]
    evidence: str = Field(..., description="A brief phrase from the title/abstract.")


# Evidence that names no statement in the paper; a verdict resting on it cannot exclude.
NO_EVIDENCE_MARKERS = ("not stated", "not mentioned", "not specified", "no information")


def effective_status(check: InclusionCheck | ExclusionCheck) -> str:
    """The check's status; `not_met` or `triggered` without contradicting evidence is `unclear`."""
    if check.status not in ("not_met", "triggered"):
        return check.status
    evidence = check.evidence.strip().lower()
    if not evidence or any(marker in evidence for marker in NO_EVIDENCE_MARKERS):
        return "unclear"
    return check.status


def derive_screening_decision(
    inclusion_checks: Sequence[InclusionCheck],
    exclusion_checks: Sequence[ExclusionCheck],
    *,
    expected_inclusions: int,
    expected_exclusions: int,
) -> ScreeningDecision:
    """Derive the decision from the checks.

    A criterion the model skipped counts as unclear, and so does a `not_met` or `triggered` check
    whose evidence is empty or says the paper does not state it.
    """
    inclusion = _status_by_id(inclusion_checks, "I", expected_inclusions)
    exclusion = _status_by_id(exclusion_checks, "E", expected_exclusions)
    if "not_met" in inclusion.values() or "triggered" in exclusion.values():
        return ScreeningDecision.EXCLUDE
    if not inclusion and not exclusion:
        return ScreeningDecision.UNCERTAIN
    all_met = all(status == "met" for status in inclusion.values())
    none_triggered = all(status == "not_triggered" for status in exclusion.values())
    return ScreeningDecision.INCLUDE if all_met and none_triggered else ScreeningDecision.UNCERTAIN


def _status_by_id(
    checks: Sequence[InclusionCheck | ExclusionCheck], prefix: str, expected: int
) -> dict[str, str]:
    """Map each expected id (I1..In or E1..Em) to its first reported status, else unclear."""
    reported: dict[str, str] = {}
    for check in checks:
        reported.setdefault(check.criterion_id.strip().upper(), effective_status(check))
    return {f"{prefix}{n}": reported.get(f"{prefix}{n}", "unclear") for n in range(1, expected + 1)}


class PaperScreeningResult(BaseModel):
    """
    Structured LLM decision for a single paper.
    """

    decision: ScreeningDecision = Field(..., description="include, exclude, or uncertain.")
    confidence_score: int = Field(
        ..., ge=1, le=10, description="Confidence in the decision from 1 to 10."
    )
    relevance_score: int = Field(..., ge=1, le=10, description="Topic relevance from 1 to 10.")
    matched_inclusion_criteria: List[str] = Field(
        default_factory=list, description="Inclusion criteria that appear to be fulfilled."
    )
    matched_exclusion_criteria: List[str] = Field(
        default_factory=list, description="Exclusion criteria that appear to be triggered."
    )
    reasoning: str = Field(
        ..., description="Short evidence-based explanation using only title/abstract/metadata."
    )
    inclusion_checks: Optional[List[InclusionCheck]] = Field(
        default=None, description="Per-criterion verdicts (prompt v2 only)."
    )
    exclusion_checks: Optional[List[ExclusionCheck]] = Field(
        default=None, description="Per-criterion verdicts (prompt v2 only)."
    )


class PaperScreeningResponseV2(BaseModel):
    """Prompt v2 LLM answer: per-criterion checks first; the decision is derived in Python."""

    inclusion_checks: List[InclusionCheck]
    exclusion_checks: List[ExclusionCheck]
    reasoning: str = Field(
        ..., description="Short evidence-based explanation using only title/abstract/metadata."
    )
    confidence_score: int = Field(
        ..., ge=1, le=10, description="Confidence in the checks from 1 to 10."
    )
    relevance_score: int = Field(..., ge=1, le=10, description="Topic relevance from 1 to 10.")


class ScreenedPaper(BaseModel):
    """
    Combines the original paper metadata with the screening decision.
    """

    paper: ResearchPaper
    screening: PaperScreeningResult


class ScreeningError(BaseModel):
    paper: ResearchPaper
    error: str


class ScreeningOutput(BaseModel):
    """
    Final output of the Screening Agent.
    """

    included_papers: List[ScreenedPaper] = Field(default_factory=list)
    excluded_papers: List[ScreenedPaper] = Field(default_factory=list)
    uncertain_papers: List[ScreenedPaper] = Field(default_factory=list)
    failed_papers: List[ScreeningError] = Field(default_factory=list)
