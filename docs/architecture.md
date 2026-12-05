# Architecture

How the current (Phase 1) system is built: layout, pipeline shape, the data contract of each stage, LLM access and
configuration. The target architecture is `docs/plan_v2.md` section 5; this file describes the code as it is.

## Layout

```text
src/
  api/        FastAPI app: POST /start_pipeline, GET /status/{job_id}, GET /health
  graph/      LangGraph graph (graph.py), shared PipelineState (state.py), nodes (nodes.py)
  pipeline/
    search/     OpenAlex query expansion + retrieval
    screening/  per-paper include/exclude/uncertain classification
    ingestion/  PDF download (pdf.py), chunking (chunking.py), and the graph node (node.py)
    retrieval/  context builder (context.py), field queries (queries.py), embeddings (embedding.py)
    extraction/ RAG-based structured extraction (node.py, schemas.py, evidence.py)
  db/         SQLAlchemy models, session, repository (all SQL), Alembic migrations
  llm/        settings.py, client.py (get_llm / get_embedder), tracing.py, fake.py, prompts/;
              ollama.py (plain HTTP helpers for Ollama's native API and the prompt guard, no LLM client)
  ui/         Streamlit frontend (app.py)
tests/        unit/ (unit/eval/ for the harness), e2e/, fixtures/ (golden_run.json, OpenAlex works, PDFs, review config)
eval/
  topics/       one config per test topic: question, min year, yes/no checks (feed labeler and screener)
  gold/v0/      frozen search, candidate pools, gold labels, labeling prompts, provenance (committed)
  results/      one results file per eval run (committed)
  reports/      one written report per eval phase (2a_baseline.md: baseline numbers and error analysis)
  harness/      records, scoring, gold validation, run/score/sync/compare commands; adapters/ wraps a pipeline version (`phase1.py`, eval-only `oracle.py`, `full_paper.py`, `placebo.py`);
                context loading (`context.py`), backfill/compare tools (`context_tools.py`), token counting (`tokens.py`);
                judge step (judge.py, judge_clients.py, judge_prompts.py, calibration.py, families.py; eval-only)
  gold_build/   the gold-set build commands (`python -m eval.gold_build <step>`)
  snapshots/v1/ frozen v1 search results, kept for history; not used by gold set v0
  ollama/       models.txt (pinned base digests) and the Modelfiles of the derived 16k models
  reference.json  the last accepted run and the latency budget
  judge.json    the selected faithfulness judge and its calibration result
  calibration/  one folder per calibration set and judge: scores, 2x2 table, prompt SHA, one file per attempt
```

Imports are `from src.pipeline.search import ...`. Layering: api -> graph/pipeline -> llm/db; `src/llm`
imports nothing from `src/pipeline` (the fake LLM is a registry that tests fill in `tests/fakes.py`).
`eval/` sits beside `src/` and imports it; nothing in `src/` imports `eval/`. Pipeline code reaches the harness only
through `eval/harness/adapters/`, and scoring and gold validation import nothing from `src/`, so they stay the same
across pipeline versions. Other `eval/` modules import only settings (`src/llm/settings.py`) and, from Block A,
`src/llm/ollama.py` (a plain HTTP helper, not an LLM client); `eval/gold_build/` also
reuses the OpenAlex client, `format_openalex_work` and the PDF helpers, so labeled text is the text the pipeline sees.

## Pipeline shape

`src/graph/graph.py` wires a LangGraph `StateGraph` over a single shared `PipelineState` TypedDict
(`src/graph/state.py`). Each real stage is preceded by a cheap "pre_*" node (`src/graph/nodes.py`) that
only sets `current_step`/`status_message` for UI polling, before the actual worker node runs:

```
pre_search → search_agent → pre_screening → screening_agent
  → pre_document_processing → document_processing_node
  → pre_extraction → extraction_node → store_node → END
```

`store_node` writes the six review-independent fields of each extracted paper to `extractions` and sets
`current_step = "completed"` (`extraction_node` ends on `"extraction"`, so UI polling cannot stop early).
Screening writes `screenings` (private to the review's user) right after it runs, using `review_id` from the
state (`src/api/main.py` reads it from the created run). Both tables are append-only; the current row is the
one with the largest `(created_at, id)` (migration `0004`).

`src/api/main.py` compiles this graph once and, per request, runs it with `workflow_app.astream(...)`
inside a FastAPI `BackgroundTasks` job, writing each node's state to the run's row in Postgres
(`runs`, keyed by `job_id`; `result` holds exactly the `GET /status` payload, starting with a provenance
envelope of models and prompt versions). `POST /start_pipeline` inserts the `reviews` and `runs` rows;
on process start the lifespan marks unfinished runs `interrupted`. `src/ui/app.py` polls
`GET /status/{job_id}` and stops on 404 and on `completed`/`error`/`interrupted`.

## The four stages and their data contracts

1. **Search** (`src/pipeline/search/`) — `agent.py`'s `UniversalAcademicSearchAgent` uses the LLM
   (`get_llm("search")`, Pydantic schema `AcademicQueryExpansionSchema`) to turn the research question into
   a dense "synthetic abstract" optimized for OpenAlex's semantic search, then `api_client.py`'s
   `OpenAlexClient` queries the OpenAlex Works API (blocking `requests`, called via `asyncio.to_thread`) and
   locally filters by year/citations/PDF availability. A programmatic keyword "gatekeeping firewall"
   (`_apply_programmatic_gatekeeping_firewall`) exists but is currently **bypassed** in
   `run_precise_retrieval_cycle`. Output shape: `{"papers": [...], "synthetic_abstract": str, "fallback_used": bool}`
   (`ResearchPaper` in `src/pipeline/screening/screening_schemas.py`; the node reads only `papers`, the eval harness
   reads the other two). `format_openalex_work` is the one place that turns an OpenAlex work into a paper dict.
   `new_main.py::main()` is the entry point wired into `src/graph/nodes.py::search_node`.

2. **Screening** (`src/pipeline/screening/`) — `AcademicScreeningAgent` first applies a local
   publication-year prefilter (no LLM call), then classifies each remaining paper independently via
   `get_llm("screening")` into include/exclude/uncertain using only title/abstract/year/authors/DOI/URL
   (explicitly instructed not to invent evidence), bounded by an `asyncio.Semaphore`. Retries come only from
   the client policy (SDK `max_retries=3`, Instructor `max_retries=2`). Output is `ScreeningOutput` with
   four buckets: `included_papers` / `excluded_papers` / `uncertain_papers` / `failed_papers`.

3. **Document processing** (`src/pipeline/ingestion/`) — `node.py` mutates
   `screening_results["included_papers"]` in place. Per paper: upserts it into `papers` (merged by OpenAlex
   id or normalized DOI), downloads its PDF to `settings.pdf_dir/{paper_id}.pdf` (`pdf.py`: cached file with
   `%PDF-` header, else the stored search-time `pdf_url`, else up to 5 other OpenAlex candidates from
   `get_openalex_pdf_candidates`: best OA location, location PDFs with repository hosts first, OA URL, landing
   pages; an HTML page is followed once through its `citation_pdf_url` meta tag; http(s) only, at most 5
   redirects, 50 MB per PDF and 2 MB per HTML page, and the bytes must start with `%PDF-`). A paper without an
   `openalex_id` is skipped as `Not Available`. When two OpenAlex ids and one DOI meet in `upsert_paper`, the
   rows merge into one (a `chunked` row survives, else the oldest) and their `screenings` and `extractions` move
   with it; `extraction_node` extracts a `paper_id` once even if two included entries point at it. Extracts section-tagged
   lines with PyMuPDF (`extract_structured_pages` using PDF ToC + font prominence/bold heuristics), chunks them
   page-aware (`chunk_structured_pages`, `CHUNKER_VERSION="v2"`, splitting mid-page only on `section_role`
   change with `\n` preserved), embeds the chunks with `get_embedder()` and stores them (with `section_title`
   and `section_role`, migration `0003_chunk_sections.py`) in `chunks`. A paper already `chunked` with the
   current `embedding_model` and `CHUNKER_VERSION` is not downloaded or chunked again. Then the context builder
   (`src/pipeline/retrieval/context.py::build_context`) either selects a subtractive 3-tier full-body context
   (`no_refs` → `body_only` → `fields` fallback) when `CONTEXT_FULL_BODY=true`, or ranks chunks per field via
   `rank_chunks(..., exclude_roles=...)` (`FIELD_QUERIES` in `src/pipeline/retrieval/queries.py`), and stores
   ordered `context_blocks` (`B1`, `B2`, …) alongside `context_mode` (`fields` or `full`). Papers without a
   retrievable PDF are flagged via `pdf_status` rather than dropped, so downstream counts stay consistent.

4. **Extraction** (`src/pipeline/extraction/`) — for each included paper with `context_blocks`, calls
   `get_llm("extraction")` once per paper using `build_messages` (`src/llm/prompts/extraction.py`, `v2` /
   `v2-full`, rendering `[Bn p.k]` in `fields` mode and `[Bn p.k | <section_title>]` in `full` mode; optional
   `reasoning_effort`, `max_tokens`, and `extra_body={"think": ...}` forwarded when configured) to produce
   `ExtractedPaperInfo` (`schemas.py`), where each scored field (`method`, `dataset`, `task`, `main_findings`,
   `limitations`) returns `ExtractedField(status, value, block_id, quote)` and `paper_type`,
   `relevance_to_research_question`, and `confidence` stay plain values. `has_evidence` (`evidence.py`) checks
   each `found` field's cited block and quote (split at ellipses only, spanning at most into the next sent
   block on the same page). Final state field: `extracted_papers`, a list of
   `{"paper": {...}, "rag_extraction": {...}, "evidence": {...}, "paper_id", "openalex_id", "context_mode", "model", "prompt_version", "chunker_version"}`;
   the last six are provenance for `store_node`, which maps `not_found` to `not_reported` in `full` mode and
   to `missing` in `fields` mode.

## LLM access pattern

`src/llm/client.py` is the only place that builds LLM and embedding clients: `get_llm(role)` for roles
`search`, `screening`, `extraction` (other roles raise) returns an Instructor-patched `AsyncOpenAI` pointed
at Ollama, wrapped for LangSmith tracing (`src/llm/tracing.py`); `get_embedder()` returns the embedder.
`get_llm(role, guard=...)` also wraps the client in the prompt guard: it raises `PromptTruncatedError`
when one attempt's prompt plus output tokens reach `num_ctx` minus `TRUNCATION_MARGIN_TOKENS`. Before a run starts,
`check_context_lengths` (`src/llm/ollama.py`) reads each role model's `num_ctx` and refuses a model below
`MIN_CONTEXT_LENGTH`. The one client built outside `get_llm` is the eval-only judge (`eval/harness/judge_clients.py`); `judge`
is not a role. The guard also raises when the reported prompt tokens are below the message characters divided by 6,
because Ollama 0.40.14 reports a cut prompt as `num_ctx / 2 + 2` (`docs/findings.md` F12).
Every call passes `response_model=<a Pydantic schema>` to force structured JSON output. Prompts live in
`src/llm/prompts/<role>.py`, each with a `PROMPT_VERSION`. With `PROFILE=test`, both seams return fakes.

## Configuration

All configuration is `src/llm/settings.py` (pydantic-settings, validated at startup, read from the
environment and `.env`): `PROFILE`, `OLLAMA_BASE_URL`, `SEARCH_MODEL` / `SCREENING_MODEL`
(default `qwen2.5-coder:7b-ctx16k`), `EXTRACTION_MODEL` (default `qwen3.6:35b-a3b-ctx32k`),
`CONTEXT_FULL_BODY` (default `true`, 3-tier subtractive 32k context), `EXTRACTION_REASONING_EFFORT`
(default `"none"`), `MIN_CONTEXT_LENGTH` (16384; 32768 enforced for `extraction_model` when
`CONTEXT_FULL_BODY=true`) and `TRUNCATION_MARGIN_TOKENS` (256), `EMBEDDING_MODEL` (default
`sentence-transformers/all-MiniLM-L6-v2`), `REPOSITORY_BACKEND` (`postgres` default, or `memory` for tests),
`DATABASE_URL` (required with the postgres backend), `OPENALEX_EMAIL`
(required), `OPENALEX_API_KEY` (optional), `LANGSMITH_TRACING`, `PDF_DIR`, `EVAL_DATA_DIR` (optional; only eval
commands need it). `.env.example` documents each
one. The frontend also reads `BACKEND_URL` directly, and `src/llm/tracing.py` reads `LANGSMITH_PROJECT`
directly. New configuration goes through settings.
