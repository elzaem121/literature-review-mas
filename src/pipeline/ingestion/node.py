import asyncio
import logging
from pathlib import Path
from typing import Any, Dict

from src.db.records import NewChunk
from src.db.repository import Repository, get_repository
from src.llm.settings import get_settings
from src.llm.tracing import traceable_stage
from src.pipeline.ingestion.chunking import CHUNKER_VERSION, chunk_structured_pages
from src.pipeline.ingestion.pdf import (
    download_pdf,
    extract_structured_pages,
    get_openalex_pdf_candidates,
    is_cached_pdf,
    pdf_path_for,
)
from src.pipeline.retrieval.context import build_context
from src.pipeline.retrieval.embedding import embed_texts
from src.pipeline.screening.screening_schemas import ScreeningDecision

logger = logging.getLogger(__name__)

MAX_FALLBACK_CANDIDATES = 5

# The `pdf_status` values of the v1 state contract.
DOWNLOADED = "Downloaded"
NOT_AVAILABLE = "Not Available"
DOWNLOAD_FAILED = "Download Failed"
EXTRACTION_FAILED = "Extraction Failed"


def paper_fields(paper_info: Dict[str, Any]) -> Dict[str, Any]:
    """Pick the library fields of a screened paper; a paper without an OpenAlex id is an error."""
    title = paper_info.get("title", "unknown")
    if not paper_info.get("openalex_id"):
        raise ValueError(f"Paper '{title}' has no openalex_id, so the library cannot store it.")
    return {
        "openalex_id": paper_info["openalex_id"],
        "doi": paper_info.get("doi"),
        "title": title,
        "year": paper_info.get("year"),
        "authors": paper_info.get("authors") or [],
        "venue": paper_info.get("venue"),
        "pdf_url": paper_info.get("pdf_url"),
    }


async def fetch_pdf(repository: Repository, paper_id: int, path: Path) -> str:
    """Make the paper's PDF available at `path`: cache, stored URL, then OpenAlex locations."""
    if await asyncio.to_thread(is_cached_pdf, path):
        return DOWNLOADED
    paper = await asyncio.to_thread(repository.get_paper, paper_id)
    tried: list[str] = []
    if paper.pdf_url:
        tried.append(paper.pdf_url)
        if await asyncio.to_thread(download_pdf, paper.pdf_url, path):
            return DOWNLOADED
    settings = get_settings()
    candidates = await asyncio.to_thread(
        get_openalex_pdf_candidates,
        paper.openalex_id,
        paper.doi,
        email=settings.openalex_email,
        api_key=settings.openalex_api_key,
    )
    fallbacks = [url for url in candidates if url not in tried][:MAX_FALLBACK_CANDIDATES]
    for url in fallbacks:
        tried.append(url)
        if await asyncio.to_thread(download_pdf, url, path):
            return DOWNLOADED
    if tried:
        status, error = DOWNLOAD_FAILED, f"PDF download failed for: {', '.join(tried)}"
    else:
        status, error = NOT_AVAILABLE, "No PDF URL found for this paper"
    await asyncio.to_thread(repository.set_paper_status, paper_id, "pdf_unavailable", error)
    return status


async def chunk_pdf(repository: Repository, paper_id: int, path: Path) -> str:
    """Extract, chunk and embed the PDF and store the chunks; return the v1 `pdf_status`."""
    await asyncio.to_thread(repository.set_paper_status, paper_id, "downloaded")
    try:
        structured_pages = await asyncio.to_thread(extract_structured_pages, path)
    except RuntimeError as error:
        await asyncio.to_thread(
            repository.set_paper_status, paper_id, "failed", f"Text extraction failed: {error}"
        )
        return EXTRACTION_FAILED
    chunks = chunk_structured_pages(structured_pages)
    if not chunks:
        await asyncio.to_thread(
            repository.set_paper_status, paper_id, "failed", "The PDF has no extractable text"
        )
        return EXTRACTION_FAILED
    embeddings = await asyncio.to_thread(embed_texts, [chunk.text for chunk in chunks])
    new_chunks = [
        NewChunk(
            chunk.page,
            chunk.ordinal,
            chunk.text,
            embedding,
            section_title=chunk.section_title,
            section_role=chunk.section_role,
        )
        for chunk, embedding in zip(chunks, embeddings, strict=True)
    ]
    await asyncio.to_thread(
        repository.replace_chunks,
        paper_id,
        new_chunks,
        get_settings().embedding_model,
        CHUNKER_VERSION,
    )
    return DOWNLOADED


async def ingest_paper(repository: Repository, paper_id: int) -> str:
    """Download and chunk a paper unless that is already done; return the v1 `pdf_status`."""
    already_chunked = await asyncio.to_thread(
        repository.is_chunked, paper_id, get_settings().embedding_model, CHUNKER_VERSION
    )
    if already_chunked:
        return DOWNLOADED
    path = pdf_path_for(paper_id)
    status = await fetch_pdf(repository, paper_id, path)
    if status != DOWNLOADED:
        return status
    return await chunk_pdf(repository, paper_id, path)


@traceable_stage("document_processing")
async def document_processing_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Stores each included or uncertain paper in the library, downloads and chunks its PDF unless
    that is already done, and retrieves the most relevant chunks per field via pgvector.
    Keeps all papers in the state to ensure accurate tracking, but flags missing PDFs.
    """
    print("--- RUNNING DOCUMENT PROCESSING & RAG RETRIEVAL ---")

    repository = get_repository()

    # 1. Shallow-copy the screening results to preserve all data (included, excluded, etc.)
    current_screening = state.get("screening_results", {}).copy()
    included_papers = current_screening.get("included_papers", [])
    uncertain_papers = current_screening.get("uncertain_papers", [])
    candidates = [(paper, ScreeningDecision.INCLUDE.value) for paper in included_papers] + [
        (paper, ScreeningDecision.UNCERTAIN.value) for paper in uncertain_papers
    ]

    processed_count = 0

    # 2. Iterate over the included and uncertain papers (#37) without removing any from the lists
    for paper, decision in candidates:
        # Handle potential nesting depending on how Screening Agent dumped the data
        paper_info = paper.get("paper", paper)

        print(f"[PROCESSING] {paper_info.get('title', 'unknown')}")

        if not paper_info.get("openalex_id"):
            logger.warning("Skipping '%s': no openalex_id", paper_info.get("title", "unknown"))
            for level in (paper, paper_info):
                level["pdf_status"] = NOT_AVAILABLE
                level["screening_decision"] = decision
            print(f"[SKIPPED] {NOT_AVAILABLE}.")
            continue

        # Step A: Store the paper (merged by OpenAlex id or DOI), then download and chunk it
        paper_id = await asyncio.to_thread(repository.upsert_paper, **paper_fields(paper_info))
        pdf_status = await ingest_paper(repository, paper_id)

        # Both levels carry the ids and status, so every later node finds them
        for level in (paper, paper_info):
            level["paper_id"] = paper_id
            level["pdf_status"] = pdf_status
            level["screening_decision"] = decision

        if pdf_status != DOWNLOADED:
            print(f"[SKIPPED] {pdf_status}.")
            continue

        # Step B: Build the extraction context blocks
        built = await asyncio.to_thread(build_context, repository, paper_id)

        # Step C: Store results safely in the paper dictionary
        # Adding to both levels guarantees compatibility with your extraction_node logic
        pdf_path = str(pdf_path_for(paper_id))
        paper_info["context_blocks"] = built.blocks
        paper_info["context_mode"] = built.mode
        paper_info["pdf_path"] = pdf_path

        paper["context_blocks"] = built.blocks
        paper["context_mode"] = built.mode
        paper["pdf_path"] = pdf_path

        processed_count += 1
        print("[SUCCESS] Retrieval complete.")

    # 3. Update the copied dictionary with the modified list (still holds all initial papers)
    current_screening["included_papers"] = included_papers
    current_screening["uncertain_papers"] = uncertain_papers

    # 4. Return the updated screening dictionary back to the LangGraph state
    return {
        "screening_results": current_screening,
        "current_step": "document_processing",
        "status_message": (
            f"Document processing complete: {processed_count} out of {len(candidates)} "
            "PDFs ready for extraction."
        ),
    }
