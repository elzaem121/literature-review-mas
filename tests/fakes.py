"""Canned fake-LLM answers for the pipeline's response models, registered by tests/conftest.py."""

import re

from src.llm.fake import Messages, Registry
from src.pipeline.extraction.schemas import (
    ExtractedField,
    ExtractedPaperInfo,
    ExtractionConfidence,
)
from src.pipeline.screening.screening_schemas import (
    ExclusionCheck,
    InclusionCheck,
    PaperScreeningResponseV2,
    PaperScreeningResult,
    ScreeningDecision,
)
from src.pipeline.search.schemas import AcademicQueryExpansionSchema

FAIL_SENTINEL = "[FAKE:FAIL]"
EXCLUDE_SENTINEL = "[FAKE:EXCLUDE]"
UNCERTAIN_SENTINEL = "[FAKE:UNCERTAIN]"


def _screen(messages: Messages) -> PaperScreeningResult:
    prompt = messages[-1]["content"]
    if FAIL_SENTINEL in prompt:
        raise RuntimeError("Simulated LLM API error")
    if EXCLUDE_SENTINEL in prompt:
        decision, relevance = ScreeningDecision.EXCLUDE, 2
    elif UNCERTAIN_SENTINEL in prompt:
        decision, relevance = ScreeningDecision.UNCERTAIN, 5
    else:
        decision, relevance = ScreeningDecision.INCLUDE, 8
    return PaperScreeningResult(
        decision=decision,
        confidence_score=8,
        relevance_score=relevance,
        reasoning=f"Fake screening decision: {decision.value}.",
    )


def _screen_v2(messages: Messages) -> PaperScreeningResponseV2:
    """The same sentinels as `_screen`, as one check per numbered criterion in the prompt."""
    prompt = messages[-1]["content"]
    if FAIL_SENTINEL in prompt:
        raise RuntimeError("Simulated LLM API error")
    if EXCLUDE_SENTINEL in prompt:
        inclusion, exclusion, relevance = "not_met", "triggered", 2
    elif UNCERTAIN_SENTINEL in prompt:
        inclusion, exclusion, relevance = "unclear", "not_triggered", 5
    else:
        inclusion, exclusion, relevance = "met", "not_triggered", 8
    return PaperScreeningResponseV2(
        inclusion_checks=[
            InclusionCheck(criterion_id=criterion_id, status=inclusion, evidence="fake")
            for criterion_id in re.findall(r"^\s*(I\d+)\. ", prompt, flags=re.MULTILINE)
        ],
        exclusion_checks=[
            ExclusionCheck(criterion_id=criterion_id, status=exclusion, evidence="fake")
            for criterion_id in re.findall(r"^\s*(E\d+)\. ", prompt, flags=re.MULTILINE)
        ],
        reasoning="Fake per-criterion screening.",
        confidence_score=8,
        relevance_score=relevance,
    )


def default_registry() -> Registry:
    """Canned answers for the three wired roles; screening answers via sentinels in the prompt."""
    return {
        AcademicQueryExpansionSchema: AcademicQueryExpansionSchema(
            synthetic_abstract=(
                "Social media use among adolescents shapes identity, peer relations and wellbeing."
            ),
            mandatory_entities=["social media", "adolescents", "wellbeing"],
        ),
        PaperScreeningResult: _screen,
        PaperScreeningResponseV2: _screen_v2,
        ExtractedPaperInfo: ExtractedPaperInfo(
            paper_type="qualitative interview study",
            method=ExtractedField(
                status="found",
                value="semi-structured interviews",
                block_id="B1",
                quote="We interviewed twenty adolescents.",
            ),
            dataset=ExtractedField(
                status="found",
                value="interviews with adolescents",
                block_id="B1",
                quote="We interviewed twenty adolescents.",
            ),
            task=ExtractedField(
                status="found",
                value="how adolescents experience social media",
                block_id="B1",
                quote="We interviewed twenty adolescents.",
            ),
            main_findings=ExtractedField(
                status="found",
                value="Adolescents use social media to negotiate identity and belonging.",
                block_id="B1",
                quote="We interviewed twenty adolescents.",
            ),
            limitations=ExtractedField(
                status="not_found",
                value="",
                block_id=None,
                quote=None,
            ),
            relevance_to_research_question="Directly addresses the research question.",
            confidence=ExtractionConfidence.MEDIUM,
        ),
    }
