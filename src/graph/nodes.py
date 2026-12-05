import asyncio
from typing import Any

from src.db.records import NewExtraction, NewScreening
from src.db.repository import Repository, get_repository
from src.graph.state import PipelineState

# 1. IMPORT FIX: Import the actual extraction node we created earlier
# (Note: Ensure the file name matches your actual file structure, e.g., rag_extraction_main)
from src.llm.prompts.screening import active_prompt_version
from src.llm.settings import get_settings
from src.llm.tracing import traceable_stage
from src.pipeline.extraction.schemas import SCORED_FIELDS
from src.pipeline.ingestion.node import paper_fields
from src.pipeline.screening.screening_agent import AcademicScreeningAgent
from src.pipeline.screening.screening_schemas import ResearchPaper
from src.pipeline.search.new_main import main as run_search


# ==========================================
# LIVE STATUS NODES (Fast Nodes)
# ==========================================
def pre_search_node(state: PipelineState) -> PipelineState:
    state["current_step"] = "search"
    state["status_message"] = "🕵️ [LIVE] Search Agent is running: Querying OpenAlex..."
    return state


def pre_screening_node(state: PipelineState) -> PipelineState:
    state["current_step"] = "screening"
    state["status_message"] = (
        "⚖️ [LIVE] Screening Agent is running: Analyzing papers against criteria..."
    )
    return state


def pre_document_processing_node(state: PipelineState) -> PipelineState:
    state["current_step"] = "document_processing"
    state["status_message"] = (
        "📄 [LIVE] Document Processing is running: Downloading PDFs and preparing RAG chunks..."
    )
    return state


def pre_extraction_node(state: PipelineState) -> PipelineState:
    state["current_step"] = "extraction"
    state["status_message"] = "📝 [LIVE] Extraction Agent is running: Extracting key data..."
    return state


# ==========================================
#  HEAVY WORKER NODES (Slow Nodes)
# ==========================================
@traceable_stage("search")
async def search_node(state: PipelineState) -> PipelineState:
    # This takes ~5-10 seconds
    search_results = await run_search(
        research_question=state.get("research_question"),
        min_year=state.get("min_year"),
        inclusion_criteria=state.get("inclusion_criteria"),
        exclusion_criteria=state.get("exclusion_criteria"),
        additional_info=state.get("additional_info"),
        target_output_count=state.get("target_output_count", 25),
    )
    state["raw_papers"] = search_results.get("papers", [])
    return state


@traceable_stage("screening")
async def screening_node(state: PipelineState) -> PipelineState:
    # This takes ~40 seconds
    agent = AcademicScreeningAgent(
        model_name=get_settings().screening_model, max_concurrent_tasks=3
    )
    raw_papers_list = state.get("raw_papers", [])
    papers_objects = [ResearchPaper(**paper_dict) for paper_dict in raw_papers_list]

    result = await agent.screen_papers(
        papers=papers_objects,
        research_question=state.get("research_question"),
        inclusion_criteria=state.get("inclusion_criteria") or [],
        exclusion_criteria=state.get("exclusion_criteria") or [],
        additional_instructions=state.get("additional_info"),
        pre_excluded=[],
    )

    state["screening_results"] = {
        "included_papers": [p.model_dump() for p in result.included_papers],
        "excluded_papers": [p.model_dump() for p in result.excluded_papers],
        "uncertain_papers": [p.model_dump() for p in result.uncertain_papers],
        "failed_papers": [p.model_dump() for p in result.failed_papers],
    }
    review_id = state.get("review_id")
    if review_id is not None:
        await asyncio.to_thread(
            _store_screenings, get_repository(), review_id, state["screening_results"]
        )
    return state


def _store_screenings(
    repository: Repository, review_id: int, screening_results: dict[str, Any]
) -> None:
    """Store every screened paper that has an OpenAlex id and append its screening row."""
    model = get_settings().screening_model
    rows: list[NewScreening] = []
    for bucket in ("included_papers", "excluded_papers", "uncertain_papers"):
        for item in screening_results[bucket]:
            rows.append(
                _screening_row(
                    repository,
                    item["paper"],
                    item["screening"]["decision"],
                    item["screening"]["reasoning"],
                    model,
                    criterion_checks_of(item["screening"]),
                )
            )
    for item in screening_results["failed_papers"]:
        rows.append(_screening_row(repository, item["paper"], "failed", item["error"], model, None))
    repository.add_screenings(review_id, [row for row in rows if row is not None])


def criterion_checks_of(screening: dict[str, Any]) -> dict[str, Any] | None:
    """The per-criterion checks of a prompt v2 screening, or None for v1."""
    if screening.get("inclusion_checks") is None and screening.get("exclusion_checks") is None:
        return None
    return {
        "inclusion": screening.get("inclusion_checks") or [],
        "exclusion": screening.get("exclusion_checks") or [],
    }


def _screening_row(
    repository: Repository,
    paper: dict[str, Any],
    decision: str,
    reason: str,
    model: str,
    criterion_checks: dict[str, Any] | None,
) -> NewScreening | None:
    """Upsert the paper and build its screening row; None for a paper without an OpenAlex id."""
    if not paper.get("openalex_id"):
        return None
    paper_id = repository.upsert_paper(**paper_fields(paper))
    return NewScreening(
        paper_id=paper_id,
        decision=decision,
        reason=reason,
        criterion_checks=criterion_checks,
        model=model,
        prompt_version=active_prompt_version(),
    )


def build_new_extractions(entry: dict[str, Any]) -> list[NewExtraction]:
    """Map one extracted paper to its six `extractions` rows (found, not_reported or missing)."""
    # A `not_found` in `full` mode means the whole body was read; in `fields` mode it is a gap
    absent = "not_reported" if entry["context_mode"] == "full" else "missing"
    extraction, evidence = entry["rag_extraction"], entry["evidence"]
    provenance = {
        "chunker_version": entry["chunker_version"],
        "model": entry["model"],
        "prompt_version": entry["prompt_version"],
    }
    paper_type = (extraction.get("paper_type") or "").strip()
    rows = [
        NewExtraction(
            field="paper_type",
            status="found" if paper_type else absent,
            value=paper_type or None,
            evidence_quote=None,
            evidence_page=None,
            evidence_ordinal=None,
            **provenance,
        )
    ]
    for field in SCORED_FIELDS:
        answer, matched = extraction[field], evidence.get(field) or {}
        found = answer["status"] == "found"
        rows.append(
            NewExtraction(
                field=field,
                status="found" if found else absent,
                value=answer.get("value") if found else None,
                evidence_quote=matched.get("quote") if found else None,
                evidence_page=matched.get("page") if found else None,
                evidence_ordinal=matched.get("ordinal") if found else None,
                **provenance,
            )
        )
    return rows


@traceable_stage("store")
async def store_node(state: PipelineState) -> dict[str, Any]:
    """Persist each extracted paper's fields, then close the run's visible progress."""
    repository = get_repository()
    for entry in state.get("extracted_papers", []):
        if entry.get("error") or entry.get("paper_id") is None:
            continue
        await asyncio.to_thread(
            repository.add_extractions, entry["paper_id"], build_new_extractions(entry)
        )
    message = state.get("status_message", "")
    if state.get("loop1_shortfall"):
        message = f"{message} {state['loop1_shortfall']}"
    return {"current_step": "completed", "status_message": message}


# 2. REMOVAL FIX: The placeholder extraction_node has been deleted from here,
# since we are now importing the real one from its own file above.
