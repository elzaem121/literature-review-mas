"""Extraction node: calls the extraction LLM and verifies per-field evidence."""

from collections.abc import Sequence
from typing import Any

from src.llm.client import get_llm
from src.llm.prompts.extraction import (
    FULL_PROMPT_VERSION,
    PROMPT_VERSION,
    ContextBlock,
    ContextMode,
    build_messages,
)
from src.llm.settings import get_settings
from src.llm.tracing import traceable_stage
from src.pipeline.extraction.evidence import has_evidence
from src.pipeline.extraction.schemas import SCORED_FIELDS, ExtractedField, ExtractedPaperInfo
from src.pipeline.ingestion.chunking import CHUNKER_VERSION
from src.pipeline.screening.screening_schemas import ScreeningDecision


def _verify_evidence(
    result: ExtractedPaperInfo, blocks: Sequence[ContextBlock]
) -> dict[str, dict[str, Any] | None]:
    """Check each scored field's cited block and quote against `blocks`."""
    evidence: dict[str, dict[str, Any] | None] = {}
    for field_name in SCORED_FIELDS:
        answer: ExtractedField = getattr(result, field_name)
        if answer.status != "found":
            evidence[field_name] = None
            continue
        matched = has_evidence(blocks, answer.block_id, answer.quote)
        evidence[field_name] = matched.to_dict() if matched is not None else None
    return evidence


def _extraction_llm_kwargs() -> dict[str, Any]:
    """Optional reasoning_effort kwarg for the extraction LLM call, omitted when unset."""
    settings = get_settings()
    kwargs: dict[str, Any] = {}
    if settings.extraction_reasoning_effort is not None:
        kwargs["reasoning_effort"] = settings.extraction_reasoning_effort
    return kwargs


async def extract_from_retrieved_chunks(
    paper: dict, research_question: str, mode: ContextMode = "fields"
) -> dict:
    """Extract structured paper info and per-field verified evidence from `paper`'s blocks."""
    paper_info = paper.get("paper", paper)
    context_blocks = paper.get("context_blocks") or paper_info.get("context_blocks") or []

    result = await get_llm("extraction").chat.completions.create(
        model=get_settings().extraction_model,
        response_model=ExtractedPaperInfo,
        messages=build_messages(
            research_question=research_question,
            title=paper_info.get("title"),
            blocks=context_blocks,
            mode=mode,
        ),
        temperature=0,
        **_extraction_llm_kwargs(),
    )

    return {
        "paper": {
            "title": paper_info.get("title"),
            "year": paper_info.get("year"),
            "authors": paper_info.get("authors"),
            "doi": paper_info.get("doi"),
            "url": paper_info.get("url"),
        },
        "rag_extraction": result.model_dump(),
        "evidence": _verify_evidence(result, context_blocks),
    }


@traceable_stage("extraction")
async def extraction_node(state: dict) -> dict:
    """
    LangGraph Node: Extracts structured information from the screened papers.
    """
    print("--- RUNNING EXTRACTION AGENT ---")

    research_question = state.get("research_question", "")

    # 1. Retrieve the papers the Screening phase sent downstream
    screening_results = state.get("screening_results", {})

    candidates = [
        (paper, ScreeningDecision.INCLUDE.value)
        for paper in screening_results.get("included_papers", [])
    ] + [
        (paper, ScreeningDecision.UNCERTAIN.value)
        for paper in screening_results.get("uncertain_papers", [])
    ]

    results = []
    extracted_ids: set[int] = set()

    # 2. Iterate through the included and uncertain papers (#37) and extract data
    for paper, decision in candidates:
        paper_info = paper.get("paper", paper)

        if "pdf_path" not in paper and "pdf_path" not in paper_info:
            print(f"[SKIPPED] No PDF available for extraction: {paper_info.get('title')}")
            continue

        context_blocks = paper.get("context_blocks") or paper_info.get("context_blocks")

        if not context_blocks:
            print(f"[SKIPPED] No retrieved chunks: {paper_info.get('title')}")
            continue

        paper_id = paper.get("paper_id") or paper_info.get("paper_id")
        if paper_id is not None:
            if paper_id in extracted_ids:
                print(f"[SKIPPED] Already extracted as paper {paper_id}: {paper_info.get('title')}")
                continue
            extracted_ids.add(paper_id)

        print(f"[RAG EXTRACTION] {paper_info.get('title')}")

        mode: ContextMode = paper.get("context_mode") or paper_info.get("context_mode") or "fields"
        extraction = await extract_from_retrieved_chunks(
            paper=paper,
            research_question=research_question,
            mode=mode,
        )

        # Provenance for the store node; the UI keys of `extraction` stay unchanged
        extraction.update(
            paper_id=paper_id,
            openalex_id=paper_info.get("openalex_id"),
            context_mode=mode,
            screening_decision=decision,
            model=get_settings().extraction_model,
            prompt_version=FULL_PROMPT_VERSION if mode == "full" else PROMPT_VERSION,
            chunker_version=CHUNKER_VERSION,
        )
        results.append(extraction)

    # 3. Return the results to update the PipelineState and UI tracking
    return {
        "extracted_papers": results,
        "current_step": "extraction",
        "status_message": "Extraktion abgeschlossen! (Daten sind bereit)",
    }
