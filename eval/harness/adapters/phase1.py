"""The Phase 1 adapter: wraps the graph's own code in the harness contract.

This is the only harness module that imports the pipeline from `src`.
"""

import string
from typing import Any

import openai
from instructor.core.exceptions import InstructorError

from eval.harness.records import (
    SCORED_FIELDS,
    ContextBlock,
    ContextMode,
    ExtractionOutput,
    FieldRecord,
    FieldStatus,
    Retrieval,
    RetrievedChunk,
    ScreeningRecord,
    SearchRecord,
)
from eval.harness.topics import Topic, render_screener_input
from src.db.memory_repository import InMemoryRepository
from src.db.records import NewChunk
from src.graph.nodes import screening_node
from src.llm.client import get_llm
from src.llm.ollama import PromptTruncatedError
from src.llm.prompts import extraction as extraction_prompt
from src.llm.prompts import screening as screening_prompt
from src.llm.prompts import search as search_prompt
from src.llm.settings import get_settings
from src.pipeline.extraction.node import extract_from_retrieved_chunks
from src.pipeline.extraction.schemas import ExtractedPaperInfo
from src.pipeline.ingestion.chunking import CHUNKER_VERSION, chunk_pages
from src.pipeline.retrieval.context import RETRIEVAL_TOP_K, build_context, context_settings
from src.pipeline.retrieval.embedding import embed_texts
from src.pipeline.search.new_main import main as run_search

SEARCH_TARGET_OUTPUT_COUNT = 25
# The search node passes no minimum, so `new_main.main` uses its default of 0.
SEARCH_MIN_CITATIONS = 0
# `screening_node` builds its agent with this limit; the provenance reports it.
SCREENING_CONCURRENCY = 3
NOT_FOUND_PREFIXES = ("not specified", "not explicitly specified", "not mentioned", "not stated")
NOT_FOUND_VALUES = ("no empirical dataset",)
SCREENING_BUCKETS = {
    "included_papers": "include",
    "excluded_papers": "exclude",
    "uncertain_papers": "uncertain",
}
EXTRACTION_ERRORS = (openai.OpenAIError, InstructorError, PromptTruncatedError)


def v1_status(value: str) -> FieldStatus:
    """Read a status out of v1's free text: absence phrases and an empty value are `not_found`."""
    text = value.strip().lower().rstrip(string.punctuation + string.whitespace)
    if not text or text.startswith(NOT_FOUND_PREFIXES) or text in NOT_FOUND_VALUES:
        return "not_found"
    return "found"


async def reported_prompt_tokens(messages: list[dict[str, str]]) -> int:
    """The prompt token count Ollama reports for one extraction call (for the truncation check)."""
    _, completion = await get_llm(
        "extraction", guard=False
    ).chat.completions.create_with_completion(
        model=get_settings().extraction_model,
        response_model=ExtractedPaperInfo,
        messages=messages,
        temperature=0,
    )
    return completion.usage.prompt_tokens


def _block_dicts(blocks: list[ContextBlock]) -> list[extraction_prompt.ContextBlock]:
    """Convert harness `ContextBlock` models to the plain dicts `src` expects."""
    return [block.model_dump() for block in blocks]  # type: ignore[misc]


class Phase1Adapter:
    """The Phase 1 system behind the harness calls."""

    name = "phase1"
    retrieval_top_k = RETRIEVAL_TOP_K

    async def search(self, topic: Topic) -> SearchRecord:
        """Run the graph's search entry point with the topic's rendered criteria."""
        result = await run_search(
            **render_screener_input(topic),
            target_output_count=SEARCH_TARGET_OUTPUT_COUNT,
            min_citations=SEARCH_MIN_CITATIONS,
        )
        return SearchRecord(
            papers=result["papers"],
            synthetic_abstract=result["synthetic_abstract"],
            fallback_used=result["fallback_used"],
        )

    async def screen(self, papers: list[dict[str, Any]], topic: Topic) -> list[ScreeningRecord]:
        """Screen papers with the graph's screening node; one record per paper, in input order."""
        criteria = render_screener_input(topic)
        state = {
            "raw_papers": papers,
            "research_question": criteria["research_question"],
            "inclusion_criteria": criteria["inclusion_criteria"],
            "exclusion_criteria": criteria["exclusion_criteria"],
            "additional_info": criteria["additional_info"],
        }
        results = (await screening_node(state))["screening_results"]
        by_key = _screening_records(results)
        keys = [paper["openalex_id"] for paper in papers]
        if sorted(by_key) != sorted(keys):
            raise ValueError(
                f"the screening node returned records for {sorted(by_key)}, expected {sorted(keys)}"
            )
        return [by_key[key] for key in keys]

    def retrieve(self, paper_key: str, pages: list[str]) -> Retrieval:
        """Build the extraction context and per-field ranking for one paper in memory."""
        chunks = chunk_pages(pages)
        if not chunks:
            raise ValueError(f"paper {paper_key} has no extractable text")
        embeddings = embed_texts([chunk.text for chunk in chunks])
        repository = InMemoryRepository()
        paper_id = repository.upsert_paper(
            openalex_id=paper_key,
            doi=None,
            title=paper_key,
            year=None,
            authors=[],
            venue=None,
            pdf_url=None,
        )
        repository.replace_chunks(
            paper_id,
            [
                NewChunk(chunk.page, chunk.ordinal, chunk.text, embedding)
                for chunk, embedding in zip(chunks, embeddings, strict=True)
            ],
            get_settings().embedding_model,
            CHUNKER_VERSION,
        )
        built = build_context(repository, paper_id)
        blocks = [ContextBlock.model_validate(block) for block in built.blocks]
        ranking = [
            RetrievedChunk(
                paper_key=paper_key,
                field=field_name,  # type: ignore[arg-type]
                rank=rank,
                page=chunk.page,
                ordinal=chunk.ordinal,
                text=chunk.text,
            )
            for field_name, ranked in built.ranking.items()
            for rank, chunk in enumerate(ranked, start=1)
        ]
        return Retrieval(
            blocks=blocks,
            ranking=ranking,
            mode=built.mode,
            prompt_version=built.prompt_version,
        )

    def messages(
        self,
        paper: dict[str, Any],
        blocks: list[ContextBlock],
        topic: Topic,
        *,
        mode: ContextMode = "fields",
    ) -> list[dict[str, str]]:
        """The exact messages `extract` sends for one paper and its context blocks."""
        return extraction_prompt.build_messages(
            research_question=topic.research_question,
            title=paper.get("title"),
            blocks=_block_dicts(blocks),
            mode=mode,
        )

    async def extract(
        self,
        paper: dict[str, Any],
        blocks: list[ContextBlock],
        topic: Topic,
        *,
        mode: ContextMode = "fields",
    ) -> ExtractionOutput:
        """Extract with the graph's extraction function; a failed call is kept as an error."""
        paper_key = paper["openalex_id"]
        try:
            result = await extract_from_retrieved_chunks(
                paper={"paper": paper, "context_blocks": _block_dicts(blocks)},
                research_question=topic.research_question,
                mode=mode,
            )
        except EXTRACTION_ERRORS as exc:
            return ExtractionOutput(error=f"{type(exc).__name__}: {exc}")
        raw = result["rag_extraction"]
        fields = [
            FieldRecord(
                paper_key=paper_key, field=name, status=v1_status(raw[name]), value=raw[name]
            )
            for name in SCORED_FIELDS
        ]
        return ExtractionOutput(fields=fields, raw=raw)

    def provenance(self) -> dict[str, Any]:
        """The model, prompt, embedding, chunking and retrieval settings of this system."""
        settings = get_settings()
        return {
            "models": {
                "search": settings.search_model,
                "screening": settings.screening_model,
                "extraction": settings.extraction_model,
            },
            "prompt_versions": {
                "search": search_prompt.PROMPT_VERSION,
                "screening": screening_prompt.PROMPT_VERSION,
                "extraction": extraction_prompt.PROMPT_VERSION,
            },
            "embedding_model": settings.embedding_model,
            "chunker_version": CHUNKER_VERSION,
            "retrieval_top_k": self.retrieval_top_k,
            "concurrency": SCREENING_CONCURRENCY,
            "context_settings": context_settings(),
        }


class _TopKAdapter(Phase1Adapter):
    """Calibration only: Phase 1 keeping the top `retrieval_top_k` blocks per field."""

    def retrieve(self, paper_key: str, pages: list[str]) -> Retrieval:
        """Retrieve as Phase 1 does, then keep blocks and rankings of rank <= top_k."""
        full = super().retrieve(paper_key, pages)
        kept_blocks = [
            block
            for block in full.blocks
            if block.rank is None or block.rank <= self.retrieval_top_k
        ]
        blocks = [
            block.model_copy(update={"block_id": f"B{number}"})
            for number, block in enumerate(kept_blocks, start=1)
        ]
        ranking = [chunk for chunk in full.ranking if chunk.rank <= self.retrieval_top_k]
        return Retrieval(
            blocks=blocks,
            ranking=ranking,
            mode=full.mode,
            prompt_version=full.prompt_version,
        )


class Phase1K2Adapter(_TopKAdapter):
    """The calibration_v1 source: two chunks per field leave the model more to guess."""

    name = "phase1-k2"
    retrieval_top_k = 2


class Phase1K3Adapter(_TopKAdapter):
    """The calibration_v2 source: three chunks per field."""

    name = "phase1-k3"
    retrieval_top_k = 3


def _screening_records(results: dict[str, list[dict[str, Any]]]) -> dict[str, ScreeningRecord]:
    """Map the node's four buckets to records keyed by OpenAlex id."""
    records: dict[str, ScreeningRecord] = {}
    for bucket, decision in SCREENING_BUCKETS.items():
        for item in results[bucket]:
            screening = item["screening"]
            records[item["paper"]["openalex_id"]] = ScreeningRecord(
                paper_key=item["paper"]["openalex_id"],
                decision=decision,
                reasoning=screening["reasoning"],
                matched_inclusion=screening["matched_inclusion_criteria"],
                matched_exclusion=screening["matched_exclusion_criteria"],
            )
    for item in results["failed_papers"]:
        key = item["paper"]["openalex_id"]
        records[key] = ScreeningRecord(paper_key=key, decision="failed", error=item["error"])
    return records
