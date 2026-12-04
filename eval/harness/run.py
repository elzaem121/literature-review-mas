"""The eval run: `python -m eval.harness.run --adapter phase1 [--retrieval-only]`.

Checks the models, screens the screening set twice, retrieves and extracts the extraction-gold
papers, saves every record to the data folder, and scores a complete run. With `--retrieval-only`,
runs only the context builder on the extraction-gold papers with no Ollama calls.
"""

import argparse
import asyncio
import hashlib
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, TypeAdapter

from eval.harness.adapters import Adapter, get_adapter
from eval.harness.data_dir import data_dir, outputs_dir
from eval.harness.gold import (
    DEFAULT_GOLD_DIR,
    SEARCH_SET_SIZE,
    ExtractionGold,
    PoolPaper,
    ScreeningGold,
    UnseenPaper,
    load_extraction_gold,
    load_page_text,
    load_pool,
    load_screening_gold,
    load_search_snapshot,
    load_unseen_papers,
)
from eval.harness.ollama_check import is_infrastructure_error, precheck_models
from eval.harness.ollama_models import identity
from eval.harness.records import (
    ExtractionOutput,
    PaperContext,
    Retrieval,
    RetrievedChunk,
    RunProvenance,
    RunStatus,
    ScreeningRecord,
    Timings,
)
from eval.harness.score import score_run
from eval.harness.scoring import RESULTS_DIR
from eval.harness.tokens import DEFAULT_TOKENIZER, tokenizer_prompt_tokens
from eval.harness.topics import TOPICS_DIR, Topic, load_topic
from src.llm.ollama import (
    OllamaCheckError,
    check_context_lengths,
    check_models,
    ollama_version,
)
from src.llm.settings import FULL_BODY_MIN_CONTEXT_LENGTH, get_settings

SCREENING_PASSES = 2
POOL_ONLY_FIELDS = {"paper_key", "origin", "search_rank", "aliases"}
REPO_ROOT = Path(__file__).resolve().parents[2]


class RunSummary(BaseModel):
    """What a finished run reports to the command line."""

    run_id: str
    status: RunStatus
    incomplete_reason: str | None = None
    results_path: Path | None = None


def _progress(message: str) -> None:
    """Print one progress line at once, so a long run shows where it is."""
    print(message, flush=True)


def _git_commit() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"cannot read the git commit: {result.stderr.strip()}")
    return result.stdout.strip()


def paper_info(paper: PoolPaper) -> dict[str, Any]:
    """The pool paper as the dict the screener and the extractor receive."""
    return {**paper.model_dump(exclude=POOL_ONLY_FIELDS), "openalex_id": paper.paper_key}


def _screening_inputs(
    gold: list[ScreeningGold], pools: dict[str, list[PoolPaper]]
) -> dict[str, list[dict[str, Any]]]:
    """The screening-set papers per topic, as the dicts the screener receives."""
    inputs: dict[str, list[dict[str, Any]]] = {}
    for record in gold:
        if not record.in_screening_set:
            continue
        paper = next(p for p in pools[record.topic_id] if p.paper_key == record.paper_key)
        inputs.setdefault(record.topic_id, []).append(paper_info(paper))
    return inputs


async def _screen_everything(
    adapter: Adapter,
    inputs: dict[str, list[dict[str, Any]]],
    topics: dict[str, Topic],
    pass_number: int,
) -> tuple[list[ScreeningRecord], float]:
    """One screening pass over every topic's set; returns the records and the wall-clock seconds."""
    started = time.perf_counter()
    records: list[ScreeningRecord] = []
    for topic_id, papers in inputs.items():
        _progress(
            f"screening pass {pass_number}/{SCREENING_PASSES}: {topic_id}, {len(papers)} papers"
        )
        records += await adapter.screen(papers, topics[topic_id])
    seconds = time.perf_counter() - started
    _progress(f"screening pass {pass_number}/{SCREENING_PASSES} done in {seconds:.0f} s")
    return records, seconds


class _FrozenPaper(Protocol):
    paper_key: str
    pdf_sha256: str


def verified_pages(data_root: Path, paper: _FrozenPaper) -> list[str]:
    """The paper's frozen page text, checked against the PDF hash in the gold file."""
    page_text = load_page_text(data_root, paper.paper_key)
    if page_text.pdf_sha256 != paper.pdf_sha256:
        raise ValueError(f"page text of {paper.paper_key} is from another PDF than the gold file")
    return page_text.pages


def verified_pdf(data_root: Path, paper: _FrozenPaper) -> Path | None:
    """Return the frozen PDF path if present after checking its SHA-256, else None."""
    pdf_path = data_root / "pdfs" / f"{paper.paper_key}.pdf"
    if not pdf_path.is_file():
        return None
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    if digest != paper.pdf_sha256:
        raise ValueError(f"PDF of {paper.paper_key} is from another file than the gold hash")
    return pdf_path


@dataclass
class ExtractionRun:
    """The retrieval, context and extraction records of the extraction-gold papers, with timings."""

    retrieval: dict[str, list[RetrievedChunk]] = field(default_factory=dict)
    retrieved: dict[str, Retrieval] = field(default_factory=dict)
    context: dict[str, PaperContext] = field(default_factory=dict)
    extraction: dict[str, ExtractionOutput] = field(default_factory=dict)
    retrieval_s: dict[str, float] = field(default_factory=dict)
    extraction_s: dict[str, float] = field(default_factory=dict)
    time_guard_error: str | None = None


def _paper_context(
    adapter: Adapter,
    info: dict[str, Any],
    retrieved: Retrieval,
    topic: Topic,
    tokenizer_id: str = DEFAULT_TOKENIZER,
) -> PaperContext:
    """Build the saved `PaperContext` for one paper from its rendered prompt messages."""
    messages = adapter.messages(info, retrieved.blocks, topic, mode=retrieved.mode)
    return PaperContext(
        mode=retrieved.mode,
        prompt_version=retrieved.prompt_version,
        blocks=retrieved.blocks,
        prompt_chars=sum(len(message["content"]) for message in messages),
        prompt_tokens=tokenizer_prompt_tokens(messages, tokenizer_id),
        tier=retrieved.tier,
    )


def _build_contexts(
    adapter: Adapter,
    papers: Sequence[ExtractionGold | UnseenPaper],
    pools: dict[str, list[PoolPaper]],
    topics: dict[str, Topic],
    retrieved_by_paper: dict[str, Retrieval],
) -> dict[str, PaperContext]:
    """Build `PaperContext` for every extracted paper after the timed calls finish."""
    contexts: dict[str, PaperContext] = {}
    for paper in papers:
        key = paper.paper_key
        if key not in retrieved_by_paper:
            continue
        pool_paper = next(p for p in pools[paper.topic_id] if p.paper_key == key)
        contexts[key] = _paper_context(
            adapter, paper_info(pool_paper), retrieved_by_paper[key], topics[paper.topic_id]
        )
    return contexts


def _retrieve_gold_papers(
    adapter: Adapter,
    data_root: Path,
    papers: list[ExtractionGold],
    pools: dict[str, list[PoolPaper]],
    topics: dict[str, Topic],
) -> ExtractionRun:
    """Retrieve and build `context.json` for every extraction-gold paper with no LLM call."""
    run = ExtractionRun()
    for number, paper in enumerate(papers, start=1):
        key = paper.paper_key
        _progress(f"retrieval paper {number}/{len(papers)}: {key}")
        pages = verified_pages(data_root, paper)
        pdf_path = verified_pdf(data_root, paper)
        retrieved = adapter.retrieve(key, pages, pdf_path=pdf_path)
        run.retrieved[key] = retrieved
        run.retrieval[key] = retrieved.ranking
    run.context = _build_contexts(adapter, papers, pools, topics, run.retrieved)
    return run


async def _extract_gold_papers(
    adapter: Adapter,
    data_root: Path,
    papers: Sequence[ExtractionGold | UnseenPaper],
    pools: dict[str, list[PoolPaper]],
    topics: dict[str, Topic],
    *,
    max_extraction_s: float | None = None,
) -> ExtractionRun:
    """Retrieve and extract every extraction-gold paper, whatever the screener decided."""
    run = ExtractionRun()
    for number, paper in enumerate(papers, start=1):
        key = paper.paper_key
        _progress(f"extraction paper {number}/{len(papers)}: {key}")
        pool_paper = next(p for p in pools[paper.topic_id] if p.paper_key == key)
        pages = verified_pages(data_root, paper)
        pdf_path = verified_pdf(data_root, paper)
        started = time.perf_counter()
        retrieved = adapter.retrieve(key, pages, pdf_path=pdf_path)
        run.retrieved[key] = retrieved
        run.retrieval[key] = retrieved.ranking
        run.retrieval_s[key] = time.perf_counter() - started
        started = time.perf_counter()
        info = paper_info(pool_paper)
        coro = adapter.extract(info, retrieved.blocks, topics[paper.topic_id], mode=retrieved.mode)
        if max_extraction_s is not None:
            try:
                run.extraction[key] = await asyncio.wait_for(coro, timeout=max_extraction_s)
            except TimeoutError:
                elapsed = time.perf_counter() - started
                run.extraction_s[key] = elapsed
                run.extraction[key] = ExtractionOutput(
                    error=(
                        f"TimeGuardError: extraction exceeded {max_extraction_s:.0f} s "
                        f"({elapsed:.1f} s)"
                    )
                )
                run.time_guard_error = (
                    f"time guard tripped on {key} ({elapsed:.1f} s > {max_extraction_s:.0f} s)"
                )
                _progress(f"extraction stopped by time guard on {key}: {elapsed:.1f} s")
                break
        else:
            run.extraction[key] = await coro
        run.extraction_s[key] = time.perf_counter() - started
        _progress(
            f"extraction paper {number}/{len(papers)} done: "
            f"retrieval {run.retrieval_s[key]:.0f} s, extraction {run.extraction_s[key]:.0f} s"
        )
        if max_extraction_s is not None and run.extraction_s[key] > max_extraction_s:
            run.time_guard_error = (
                f"time guard tripped on {key} "
                f"({run.extraction_s[key]:.1f} s > {max_extraction_s:.0f} s)"
            )
            _progress(f"extraction stopped by time guard on {key}: {run.extraction_s[key]:.1f} s")
            break
    run.context = _build_contexts(adapter, papers, pools, topics, run.retrieved)
    return run


def _incomplete_reason(
    models: list[str],
    base_url: str,
    screening_runs: list[list[ScreeningRecord]],
    extraction: dict[str, ExtractionOutput],
) -> str | None:
    """Why a run cannot be scored: Ollama failed after the run, or a call hit the infrastructure."""
    try:
        check_models(models, base_url)
    except OllamaCheckError as exc:
        return f"the check after the run failed: {exc}"
    errors = [r.error for run in screening_runs for r in run if r.error]
    errors += [output.error for output in extraction.values() if output.error]
    infrastructure = [error for error in errors if is_infrastructure_error(error)]
    if infrastructure:
        return f"{len(infrastructure)} calls failed on the infrastructure, e.g. {infrastructure[0]}"
    return None


def _save(run_dir: Path, name: str, value: Any, value_type: Any) -> None:
    payload = TypeAdapter(value_type).dump_json(value, indent=2)
    (run_dir / name).write_bytes(payload + b"\n")


def _save_outputs(
    run_dir: Path,
    provenance: RunProvenance,
    screening_runs: list[list[ScreeningRecord]],
    extraction_run: ExtractionRun,
    timings: Timings,
) -> None:
    run_dir.mkdir(parents=True)
    _save(run_dir, "provenance.json", provenance, RunProvenance)
    for number, records in enumerate(screening_runs, start=1):
        _save(run_dir, f"screening_{number}.json", records, list[ScreeningRecord])
    _save(run_dir, "retrieval.json", extraction_run.retrieval, dict[str, list[RetrievedChunk]])
    _save(run_dir, "context.json", extraction_run.context, dict[str, PaperContext])
    _save(run_dir, "extraction.json", extraction_run.extraction, dict[str, ExtractionOutput])
    _save(run_dir, "timings.json", timings, Timings)


def _save_retrieval_only(
    run_dir: Path, provenance: RunProvenance, extraction_run: ExtractionRun
) -> None:
    run_dir.mkdir(parents=True)
    _save(run_dir, "provenance.json", provenance, RunProvenance)
    _save(run_dir, "retrieval.json", extraction_run.retrieval, dict[str, list[RetrievedChunk]])
    _save(run_dir, "context.json", extraction_run.context, dict[str, PaperContext])


def _save_unseen(
    run_dir: Path,
    provenance: RunProvenance,
    extraction_run: ExtractionRun,
    timings: Timings,
) -> None:
    run_dir.mkdir(parents=True)
    _save(run_dir, "provenance.json", provenance, RunProvenance)
    _save(run_dir, "retrieval.json", extraction_run.retrieval, dict[str, list[RetrievedChunk]])
    _save(run_dir, "context.json", extraction_run.context, dict[str, PaperContext])
    _save(run_dir, "extraction.json", extraction_run.extraction, dict[str, ExtractionOutput])
    _save(run_dir, "timings.json", timings, Timings)


async def run_eval(
    adapter_name: str,
    data_root: Path,
    *,
    gold_dir: Path = DEFAULT_GOLD_DIR,
    topics_dir: Path = TOPICS_DIR,
    results_dir: Path = RESULTS_DIR,
    search_size: int = SEARCH_SET_SIZE,
    retrieval_only: bool = False,
    papers: Literal["gold", "unseen"] = "gold",
    max_extraction_s: float | None = None,
) -> RunSummary:
    """Run the eval for one adapter and the configured models; score it if it is complete."""
    settings = get_settings()
    if settings.repository_backend != "memory":
        raise RuntimeError(
            "the eval run needs REPOSITORY_BACKEND=memory, so that it never touches the library"
        )
    if retrieval_only and papers == "unseen":
        raise ValueError("--retrieval-only cannot be combined with --papers unseen")
    adapter = get_adapter(adapter_name)
    system = adapter.provenance()
    started_at = datetime.now(UTC)
    git_commit = _git_commit()

    gold = load_screening_gold(gold_dir)
    topic_ids = sorted({record.topic_id for record in gold})
    topics = {topic_id: load_topic(topic_id, topics_dir) for topic_id in topic_ids}
    pools = {topic_id: load_pool(gold_dir, topic_id) for topic_id in topic_ids}
    snapshots = {
        topic_id: load_search_snapshot(gold_dir, topic_id).retrieved_at for topic_id in topic_ids
    }
    extraction_gold = load_extraction_gold(gold_dir)
    run_id = f"{started_at:%Y%m%dT%H%M%S}-{adapter.name}-{git_commit}"
    run_dir = outputs_dir(data_root, run_id)

    if retrieval_only:
        extraction_run = _retrieve_gold_papers(adapter, data_root, extraction_gold, pools, topics)
        provenance = RunProvenance(
            status="retrieval_only",
            incomplete_reason=None,
            adapter=adapter.name,
            git_commit=git_commit,
            started_at=f"{started_at:%Y-%m-%dT%H:%M:%SZ}",
            ollama_digests={},
            context_length=None,
            gold_version=gold_dir.name,
            snapshot_retrieved_at=snapshots,
            **system,
        )
        _save_retrieval_only(run_dir, provenance, extraction_run)
        return RunSummary(run_id=run_id, status="retrieval_only")

    if papers == "unseen":
        unseen_papers = load_unseen_papers(gold_dir)
        extraction_model = system["models"]["extraction"]
        unseen_models = [extraction_model]
        _progress(f"checking extraction model for unseen run: {extraction_model}")
        if settings.context_full_body and settings.min_context_length > 0:
            context_lengths = check_context_lengths(
                unseen_models,
                settings.ollama_base_url,
                settings.min_context_length,
                model_minimums={
                    extraction_model: max(settings.min_context_length, FULL_BODY_MIN_CONTEXT_LENGTH)
                },
            )
        else:
            context_lengths = check_context_lengths(
                unseen_models, settings.ollama_base_url, settings.min_context_length
            )
        digests = precheck_models(unseen_models, settings.ollama_base_url)
        context_length = context_lengths[extraction_model]
        _progress(f"model ready, context length {context_length}")
        extraction_run = await _extract_gold_papers(
            adapter,
            data_root,
            unseen_papers,
            pools,
            topics,
            max_extraction_s=max_extraction_s,
        )
        timings = Timings(
            screening_pass_s=[],
            screening_papers=0,
            retrieval_s=extraction_run.retrieval_s,
            extraction_s=extraction_run.extraction_s,
        )
        reason = extraction_run.time_guard_error or _incomplete_reason(
            unseen_models, settings.ollama_base_url, [], extraction_run.extraction
        )
        status: RunStatus = "incomplete" if reason else "unseen"
        provenance = RunProvenance(
            status=status,
            incomplete_reason=reason,
            adapter=adapter.name,
            git_commit=git_commit,
            started_at=f"{started_at:%Y-%m-%dT%H:%M:%SZ}",
            ollama_digests=digests,
            context_length=context_length,
            context_lengths=context_lengths,
            model_identities={tag: identity(tag, digests) for tag in unseen_models},
            ollama_version=ollama_version(settings.ollama_base_url),
            gold_version=gold_dir.name,
            snapshot_retrieved_at=snapshots,
            **system,
        )
        _save_unseen(run_dir, provenance, extraction_run, timings)
        results_path = None
        if status == "unseen":
            _progress("scoring unseen run")
            results_path = score_run(run_dir, gold_dir, results_dir, search_size=search_size)
        return RunSummary(
            run_id=run_id, status=status, incomplete_reason=reason, results_path=results_path
        )

    models = sorted(set(system["models"].values()))
    _progress(f"checking models: {', '.join(models)}")
    if settings.context_full_body and settings.min_context_length > 0:
        context_lengths = check_context_lengths(
            models,
            settings.ollama_base_url,
            settings.min_context_length,
            model_minimums={
                system["models"]["extraction"]: max(
                    settings.min_context_length, FULL_BODY_MIN_CONTEXT_LENGTH
                )
            },
        )
    else:
        context_lengths = check_context_lengths(
            models, settings.ollama_base_url, settings.min_context_length
        )
    digests = precheck_models(models, settings.ollama_base_url)
    context_length = context_lengths[system["models"]["extraction"]]
    _progress(f"models ready, context length {context_length}")

    inputs = _screening_inputs(gold, pools)
    passes = [
        await _screen_everything(adapter, inputs, topics, number)
        for number in range(1, SCREENING_PASSES + 1)
    ]
    screening_runs = [records for records, _ in passes]
    extraction_model = system["models"]["extraction"]
    if extraction_model != system["models"]["screening"]:
        _progress(f"warming up extraction model: {extraction_model}")
        precheck_models([extraction_model], settings.ollama_base_url)
    extraction_run = await _extract_gold_papers(
        adapter,
        data_root,
        extraction_gold,
        pools,
        topics,
        max_extraction_s=max_extraction_s,
    )
    timings = Timings(
        screening_pass_s=[seconds for _, seconds in passes],
        screening_papers=sum(len(papers) for papers in inputs.values()),
        retrieval_s=extraction_run.retrieval_s,
        extraction_s=extraction_run.extraction_s,
    )
    reason = extraction_run.time_guard_error or _incomplete_reason(
        models, settings.ollama_base_url, screening_runs, extraction_run.extraction
    )
    status: RunStatus = "incomplete" if reason else "complete"
    provenance = RunProvenance(
        status=status,
        incomplete_reason=reason,
        adapter=adapter.name,
        git_commit=git_commit,
        started_at=f"{started_at:%Y-%m-%dT%H:%M:%SZ}",
        ollama_digests=digests,
        context_length=context_length,
        context_lengths=context_lengths,
        model_identities={tag: identity(tag, digests) for tag in models},
        ollama_version=ollama_version(settings.ollama_base_url),
        gold_version=gold_dir.name,
        snapshot_retrieved_at=snapshots,
        **system,
    )
    _save_outputs(run_dir, provenance, screening_runs, extraction_run, timings)
    results_path = None
    if status == "complete":
        _progress("scoring")
        results_path = score_run(run_dir, gold_dir, results_dir, search_size=search_size)
    return RunSummary(
        run_id=run_id, status=status, incomplete_reason=reason, results_path=results_path
    )


def main(argv: list[str] | None = None) -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description="Run the eval for one pipeline adapter.")
    parser.add_argument("--adapter", default="phase1")
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--papers", choices=["gold", "unseen"], default="gold")
    parser.add_argument("--max-extraction-s", type=float, default=None)
    args = parser.parse_args(argv)
    try:
        summary = asyncio.run(
            run_eval(
                args.adapter,
                data_dir(),
                retrieval_only=args.retrieval_only,
                papers=args.papers,
                max_extraction_s=args.max_extraction_s,
            )
        )
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(f"run {summary.run_id}: {summary.status}")
    if summary.incomplete_reason:
        print(f"not scored: {summary.incomplete_reason}")
    if summary.results_path:
        print(f"results: {summary.results_path}")
    print("Now back up the data folder: make eval-sync")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
