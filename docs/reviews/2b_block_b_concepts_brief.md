# Phase 2b Block B — Paper Selection: Concepts Brief (Brainstorm)

- **Author:** Antigravity (focused brainstorm, skipping multi-stage EGM review per owner instruction)
- **Date:** 2026-12-04
- **Predecessors:** `docs/plan_v2.md` (Section 10, Block B), `docs/designs/phase2b.md` (Part 1, S1–S3), `eval/reports/2a_baseline.md`, `docs/findings.md` (F1–F4, F9–F10, F14), `docs/backlog.md` (#7, #34, #35, #37, #40, #43, #47)
- **Current reference run:** `eval/results/20261203T163148-phase1-8a13fd8.json` (`CX-M+FB`; screening and search are unchanged from the frozen cluster baseline `20261127T160606-phase1-e7f7169`)

---

## 1. Scope & Goals

Block B addresses paper selection and persistence before extraction:

- **Screening goal:** exclude recall **> 8/36** (baseline 22%) with include recall kept (**22/22**, 0 new missed gold includes).
- **Search goal:** pooled `precision@10` **> 12/30** (baseline 40%: t1 7/10, t2 3/10, t3 2/10).
- **Ingestion goal:** retrievable PDFs **> 15/22** gold includes (baseline 68%: t1 5/11, t2 9/9, t3 1/2).
- **Persistence & Loop 1:** `screenings` and `extractions` tables (migration `0004`) written by a `store` node; Loop 1 re-search with iteration cap; OpenAlex retry cap; backlog #7, #34, #35, #37, #40.

---

## 2. Root-Cause Analysis & Option Comparison

### 2.1 Screening: Per-Criterion Output, Prompt `v2`, and `uncertain` Downstream (#37)

**Observed baseline (`2a_baseline.md`, F1, F10):**
- 52/60 included, 8/36 excluded (t1 0/9, t2 1/10, t3 7/17), 0/60 `uncertain`, 28/58 hard errors (48%).
- 28 wrong includes fail: non-primary study (12), wrong outcome (6), single agent (4), country-level data (3), new system not evaluation (3), neighbouring service (3), smartphone not social media (1). None of the 52 includes lists any `matched_exclusion_criteria`.

**Code root causes:**
1. **Decision precedes evidence in the schema:** `PaperScreeningResult` (`src/pipeline/screening/screening_schemas.py:77-95`) puts `decision` first, before `matched_inclusion_criteria`, `matched_exclusion_criteria`, and `reasoning`. An autoregressive 7B model commits to `"include"` on topical overlap and then rationalizes it.
2. **No per-criterion structure or aggregation rule:** `SYSTEM_PROMPT` (`src/llm/prompts/screening.py:7-20`) asks for a holistic judgment and adds *"Be conservative: uncertain is better than wrongly excluding a potentially useful paper"*, without requiring each criterion to be checked individually.
3. **`uncertain` papers are silently dropped downstream (#37):** `document_processing_node` (`src/pipeline/ingestion/node.py:131`) and `extraction_node` (`src/pipeline/extraction/node.py:83`) read only `screening_results["included_papers"]`. Any paper marked `uncertain` is lost identically to an excluded paper.
4. **S1 interaction (`phase2b.md:246-247`):** Currently, model `uncertain` on a gold `include` fails the hard Include gate (0 allowed). If prompt `v2` actually uses `uncertain` when abstracts omit a detail, a strict include gate will reject an otherwise strong prompt unless `uncertain` papers go downstream and S1 reflects that.

**Options — Schema & Prompt `v2`:**

| Option | Description | Pros | Cons / Risks |
| --- | --- | --- | --- |
| **SC-1 (Recommended)** | Add `inclusion_checks` (`met \| not_met \| unclear`) and `exclusion_checks` (`triggered \| not_triggered \| unclear`) with a 1-line `evidence` string **before** `reasoning`; **derive `decision` deterministically in Python** (any inclusion `not_met` or exclusion `triggered` → `exclude`; all inclusions `met` and exclusions `not_triggered` → `include`; else `uncertain`). | Eliminates 7B self-contradictions (flagging a violation yet outputting `include`); mirrors `eval/harness/topics.py::derive_decision`; directly produces auditable per-criterion output. | Slightly more output tokens (~150–250/paper, ~1–2 s extra on A100); if 7B over-marks `unclear`, more papers land in `uncertain`. |
| **SC-2** | Same per-criterion fields before `decision`, but let the LLM emit `decision` itself. | Allows LLM nuance on borderline cases. | 7B models often contradict their own checklist when emitting the final enum. |
| **SC-3** | Prompt-only `v2` keeping `PaperScreeningResult` unchanged. | Zero schema migration. | Does not deliver "output per criterion" in the plan; weak impact on 7B topical bias. |

**Options — `uncertain` Downstream (#37) & S1 Gate:**

| Option | Description | Pros | Cons / Risks |
| --- | --- | --- | --- |
| **U-1 (Recommended)** | Send `uncertain` papers downstream to ingestion & extraction (tagged `screening_decision="uncertain"` so UI/DB distinguish them from `include`); update S1 so **only `exclude` or `failed` on a gold `include` trips the hard Include gate** (`uncertain` on gold `include` remains a `screening_include` loss; `uncertain` on gold `exclude` is NOT a `screening_exclude` win). | Solves #37 in line with systematic-review practice (title/abstract `uncertain` → full-text review); cannot be gamed by answering `uncertain` on everything. | Needs one `decisions.md` row amending S1 (explicitly anticipated by `phase2b.md:247`). |
| **U-2** | Keep `uncertain` dropped downstream; remove the "uncertain is better" wording from prompt `v2`; keep S1 unchanged. | Simpler pipeline and S1 unchanged. | Leaves #37 unresolved by discouraging `uncertain` rather than handling it; risks losing valid papers with terse abstracts. |

*Note on screening model:* Block B tests prompt/schema changes on the current `qwen2.5-coder:7b-ctx16k` first (S1 one-change-per-experiment). If 7B hits a clear capability ceiling, model benchmarking stays in Block D (or can be flagged after `BX-SC1`).

---

### 2.2 `screenings` & `extractions` Tables + Store Node (Migration `0004`)

**Code root causes:**
- `src/db/models.py` has only `users`, `reviews`, `runs`, `papers`, `chunks`. Screening and extraction results exist only in `runs.result` JSONB.
- `src/pipeline/ingestion/node.py:143` only upserts `included_papers` into `papers`. Excluded and uncertain papers have no `papers.id`, so a `screenings` FK to `papers.id` requires upserting all screened papers first (with `ingestion_status="pending"`).
- `src/graph/graph.py` has no `store` node.

**`screenings` table design (straightforward):**
- Columns: `id`, `user_id` (FK `users.id`), `review_id` (FK `reviews.id`), `paper_id` (FK `papers.id`), `decision` (`include | exclude | uncertain | failed`), `reason` (`Text`), `criterion_checks` (`JSONB`, nullable), `model` (`Text`), `prompt_version` (`Text`), `created_at` (`DateTime(timezone=True)`).
- Append-only; current screening per `(review_id, paper_id)` = latest `(created_at DESC, id DESC)`.
- Persisted right after each screening pass (so Loop 1 can query `repository.list_screened_openalex_ids(review_id)` directly from `screenings`, as required by plan section 5.3, and partial runs retain their screening log).

**`extractions` table — settling the 3 data rules from `plan_v2.md` Section 6 (moved from Block C, decision 2026-11-30):**
1. **Append-only + current-row rule:** Never overwrite; every extraction inserts one row per `(paper_id, field)` with `model`, `prompt_version`, `chunker_version`, `created_at`. Current row = `ORDER BY created_at DESC, id DESC LIMIT 1` per `(paper_id, field)`.
2. **Evidence columns:** Store `evidence_quote` (`Text | None`), `evidence_page` (`Integer | None`), `evidence_ordinal` (`Integer | None`) rather than a `chunk_id` FK — because `replace_chunks` deletes and recreates `chunks` rows on re-chunking, which would break or cascade-delete `extractions`.
3. **Three-state status (`found | not_reported | missing`):**
   - `ExtractedField.status` (`src/pipeline/extraction/schemas.py:8`) is currently `found | not_found`.
   - **Recommended mapping (zero prompt change):** When storing to `extractions`, map `found` → `found`; map `not_found` in `full` mode (Tier 1/2, whole body read) → `not_reported`; map `not_found` in `fields` mode (Tier 3 RAG fallback, partial context) → `missing`. This honors the semantic distinction in plan section 5.3 without touching Block C's kept extraction prompt (`CX-M+FB`, 96.7% faithful / 89.7% correct).
4. **Review-independent fields (Rule 3):**
   - Currently `ExtractedPaperInfo` includes `relevance_to_research_question`, and `build_messages` (`src/llm/prompts/extraction.py:210`) passes `research_question`.

| Option | Description | Pros | Cons / Risks |
| --- | --- | --- | --- |
| **EX-1 (Recommended)** | Store only the 5 review-independent fields (`method`, `dataset`, `task`, `main_findings`, `limitations`) plus `paper_type` in shared `extractions`; keep `relevance_to_research_question` in `runs.result` only; **leave `extraction.py` prompt untouched in Block B**. | Zero risk of regressing Block C's kept `CX-M+FB` scores; saves a cluster extraction re-run + judge pass; shared `extractions` table stays strictly review-independent. | `research_question` still appears in the extraction user prompt (even though the prompt forbids using it as evidence, line 44). |
| **EX-2** | Also remove `research_question` and `relevance_to_research_question` from `extraction.py` / `schemas.py` now, and verify with a cluster `eval-run` + `eval-compare FIX=1`. | Strictly removes `research_question` from the extraction prompt right now. | Modifies Block C's kept extraction prompt; requires a full cluster extraction + 32k judge verification pass and breaks `v1` UI's `relevance_to_research_question` column if any. |

---

### 2.3 Search: Query Construction, Duplicates, Subfield Filter (#7), and Retry Cap

**Observed baseline (`2a_baseline.md`, F2, F3):**
- Pooled `precision@10` = **12/30 (40%)**: t1 7/10, t2 3/10, t3 2/10.
- 18 non-relevant slots: non-primary study (5), country/firm-level data (4), single agent (3), non-welfare outcome (3), wrong subject/region (3), **duplicate copy of a study already in top 10 (2)**, gold `uncertain` (1).
- Returned only 19, 25, 15 papers for 25 requested; 29/30 top-10 were preprints.

**Code root causes:**
1. **Duplicates (`api_client.py:97-118`):** No deduplication at all. In `eval/gold/v0/t1_social_media/search.json:16-47`, rank 1 (`W4401581022`, DOI `.../qe9rn`) and rank 2 (`W4414373054`, DOI `.../qe9rn_v2`) are identical versions of the same PsyArXiv paper. Same pattern occurs in t3.
2. **Narrow PDF filter (`api_client.py:102-108`):** Drops any work where `primary_location.pdf_url` and `best_oa_location.pdf_url` are empty, ignoring `work["locations"]` (where OA repository PDFs for published journal articles often live). This shrinks result counts (15–19/25) and biases toward preprint servers.
3. **Synthetic abstract prompt `v1` (`src/llm/prompts/search.py:5-18`):** `new_main.py:38-42` appends `inclusion_criteria` to `user_query`, but `SYSTEM_PROMPT` tells the LLM *"If the question is broad, keep the abstract broad"* and never instructs it to encode study design (primary empirical study, survey/panel/experiment, benchmark/evaluation), population/data level, or concrete outcomes from the inclusion criteria. In `t1`, the generated abstract starts with *"This paper investigates..."* (violating rule 5) and lacks empirical-study signals.
4. **Unbounded 429 retry loop (`api_client.py:82-85`):** `if response.status_code == 429: time.sleep(2); continue` has no retry cap or backoff.
5. **No OpenAlex subfield filter (#7):** `api_client.py:66` hardcodes `has_abstract:true,type:journal-article|preprint,is_oa:true` with no optional `primary_topic.subfield.id` filter from `reviews.criteria`. *(Note: OpenAlex `search.semantic` restricts some server-side filters; we will verify live whether `primary_topic.subfield.id` works server-side or must be applied locally on `doc["primary_topic"]["subfield"]["id"]`.)*

**Options — Search Improvements (split into clean single-change steps):**
- **Guarded engineering fixes (no eval experiment needed):**
  - Cap OpenAlex HTTP 429 retries (`max_retries=3`, exponential backoff `2, 4, 8 s`, then break/fail cleanly).
  - Add optional `subfield_id: str | None` to `ResearchRequest`, `reviews.criteria`, `PipelineState`, and `OpenAlexClient.execute_retrieval` (#7; Phase 3 chat UI will populate it).
- **Experiment `BX-SE1` (`TARGET=search_precision`): Deduplication + all-`locations` PDF check.**
  - Deduplicate by normalized DOI (stripping version suffixes like `_v\d+`, `/v\d+`) and normalized title (lowercase alphanumeric), keeping the best version (preferring journal-article / newer year / direct PDF).
  - Check all `work["locations"]` for a `pdf_url` before dropping a work (and store the best `pdf_url`).
  - *Expected impact:* Immediately recovers the 2 duplicate top-10 slots and broadens journal-article recall without touching the LLM prompt.
- **Experiment `BX-SE2` (`TARGET=search_precision`): Search prompt `v2`.**
  - **Option SE-2A (Recommended):** Update `src/llm/prompts/search.py` to explicitly weave the inclusion criteria's **study design, population/data level, and outcomes** into positive empirical abstract phrasing (e.g., naming primary data/survey/benchmark methods) while preserving positive-only framing for vector search.
  - **Option SE-2B:** Also add a lightweight local exclusion filter for obvious non-primary titles (`systematic review`, `meta-analysis`, `scoping review`, `editorial`) *only* when inclusion criteria mention primary study. *(Risk: brittle keyword heuristic; better left to screening unless `BX-SE2A` still leaves many reviews in top-10.)*
  - **Option SE-2C:** Re-enable the bypassed `_apply_programmatic_gatekeeping_firewall` (`agent.py:97-140`). *(Not recommended: exact-keyword matching on LLM-invented entities hurts recall on synonyms and was disabled in v1 for that reason.)*

---

### 2.4 Search Judge for `precision@10` under `eval/`

**Current state & blocker:**
- Decision 2026-11-28 moved the search judge to Block B: *"the Phase 2a gold labeler, on new papers only, cached, with token cost reported."*
- Currently `eval/harness/run.py` never runs search live, `scoring.py` reads only frozen snapshots, and `compare.py:285-286` refuses `TARGET=search_precision`.
- **External blocker (`docs/STATUS.md:131`):** Claude CLI (`eval/gold_build/claude_cli.py`, `claude-opus-5-5`) is currently returning **HTTP 403 (`oauth_not_allowed_for_organization`)** due to subscription billing / OAuth.

**Options for Search Judge:**

| Option | Description | Pros | Cons / Risks |
| --- | --- | --- | --- |
| **SJ-1 (Recommended)** | Use the cluster's **`gpt-oss:20b-ctx32k`** (already pinned, free, non-Qwen) running the **exact Phase 2a per-check labeling prompt & JSON schema** (`eval/harness/topics.py::render_labeling_prompt` + `labeling_json_schema`), on **new papers only** (known papers use `eval/gold/v0` labels), cached under `EVAL_DATA_DIR/search_judgments/<judge_id>/` with token counts reported. **Validate agreement against the 60 existing gold screening papers first** (0 human labels needed!). | Unblocks Block B immediately at $0 cost; uses the exact same per-check rubric as Phase 2a; self-validates on 60 gold papers before judging any new search run; owner can still spot-check new papers (#43). | Different model family from Phase 2a's `claude-opus-5-5` (any drift is directly measured by the 60-paper validation check). |
| **SJ-2** | Wait for Claude CLI billing/API key to be restored and use `claude-opus-5-5` exclusively. | Exact same model as Phase 2a gold. | Blocks all Block B search experiments until billing/API key is resolved. |
| **SJ-3** | Support `gpt-oss:20b-ctx32k` as default now, with an optional `--search-judge claude` backend once CLI auth is restored. | Best of both worlds with minimal extra code (reuses `claude_cli.py`). | Two small client paths to maintain (still eval-only). |

**Harness wiring for live search:**
- Add `--run-search` (`RUN_SEARCH=1`) to `eval/harness/run.py` so search experiments run `adapter.search(topic)` live and save `outputs/<run_id>/search.json`, while screening-only runs keep using the frozen search snapshots (preventing OpenAlex live-index drift from contaminating screening comparisons).
- `scoring.py` uses `outputs/<run_id>/search.json` when present (else frozen snapshots), resolves known papers from `eval/gold/v0` and new papers from cached search judgments, and counts duplicate studies in top-10 as not relevant (matching Phase 2a).
- `compare.py` enables `search_precision` (unpaired pooled count diff over 30 slots). Latency remains report-only in Block B (same as Block C; budget revisited in Block D) and live search `duration_s` is recorded in `timings.json`.

---

### 2.5 Ingestion: PDF Fallback (#40), Missing `openalex_id` (#34), Upsert Duplicate (#35)

**Observed baseline (`2a_baseline.md`, F4):**
- 7 of 22 gold includes failed PDF download (15/22 = 68%): 3 HTTP 403 (MDPI, ScienceDirect, Preprints.org), 3 HTML instead of PDF (2 Springer, 1 HAL), 1 missing `pdf_url`. The DOI fallback rescued 0/7.

**Code root causes:**
1. **`get_openalex_pdf_url` (`src/pipeline/ingestion/pdf.py:147-181`) returns only 1 URL**, and checks `open_access.oa_url` first (often an HTML landing page or the same 403 URL). It ignores all other entries in `work["locations"]`, ignores `openalex_id` lookup, and omits `mailto`/`api_key`.
2. **`download_pdf` (`pdf.py:184-197`)** uses bare `User-Agent: Mozilla/5.0` (often blocked with 403) and gives up immediately on HTML without checking `<meta name="citation_pdf_url">` (standard on Springer, HAL, MDPI, PLOS, OJS, PMC).
3. **Missing `openalex_id` (#34):** `paper_fields()` (`ingestion/node.py:27-31`) raises `ValueError` and crashes the entire run.
4. **Upsert duplicate (#35):** `upsert_paper` (`src/db/repository.py:115-139`) leaves two rows in `papers` when `openalex_id` matches row A and `doi` matches row B.

**Options — PDF Fallback (#40):**

| Option | Description | Pros | Cons / Risks |
| --- | --- | --- | --- |
| **PDF-1 (Recommended)** | Replace single-URL lookup with `get_openalex_pdf_candidates(openalex_id, doi)` returning all unique URLs across `best_oa_location`, `locations[*].pdf_url` (preferring repositories like PMC/arXiv/OSF over publisher domains on retry), `open_access.oa_url`, and `locations[*].landing_page_url` (capped at 5 attempts); add `mailto`/headers; if a candidate returns HTML 200, extract `<meta name="citation_pdf_url">` and try that once. | Directly targets all 3 failure modes (403 via alternate repo location, HTML via `citation_pdf_url`, missing `pdf_url` via `openalex_id` lookup); stays 100% OpenAlex-only. | Slightly more HTTP requests only on papers whose first URL fails (~2–5 s worst case). |
| **PDF-2** | Multi-candidate OpenAlex `locations` only (no HTML `citation_pdf_url` extraction). | Simpler. | Likely misses the 3 HTML-page failures (Springer/HAL) when OpenAlex stores only the landing page. |

**Fixes for #34 & #35 (no ambiguity, straightforward):**
- **#34:** In `document_processing_node`, if a paper lacks `openalex_id`, log a warning, flag `paper["pdf_status"] = NOT_AVAILABLE`, and skip it instead of raising.
- **#35:** In `upsert_paper` (both `PostgresRepository` and `InMemoryRepository`), when `openalex_id` and `doi` match 2 different rows, keep the canonical row (preferring a `chunked` row, else lowest `id`), merge missing metadata, re-point any `screenings`/`extractions` rows to the survivor, delete the duplicate row before assigning the unique `doi`/`openalex_id`, and cover with unit + Postgres integration tests.

---

### 2.6 Loop 1: Re-Search When Usable Included Papers < `target_included`

**Plan specification (`plan_v2.md` Section 5.3):**
- Conditional edge after `document_processing_node`: if `usable_included < target_included` (default 10) AND `search_iteration < max_search_iterations` (default 2) AND the last iteration returned at least 1 new unscreened paper → rewrite query using exclusion reasons from `screenings` and loop back to `pre_search`; otherwise proceed to `pre_extraction`.
- Skip papers already screened for this `review_id` (read from `screenings`).
- Report final usable count and shortfall (if `< target_included`) in `status_message`.

**Key design details:**
1. **`target_included` vs `target_output_count`:** `ResearchRequest.target_output_count` (default 25) is the search batch size; add `target_included: int = 10` to `ResearchRequest` and `PipelineState` (plus `max_search_iterations: int = 2` in `Settings`).
2. **State accumulation:** Across iterations, `screening_node` and `document_processing_node` append newly screened/ingested papers into `screening_results` rather than overwriting previous iterations, and never re-ingest already-ingested papers.
3. **Query rewrite on retry:** On `search_iteration > 0`, pass a compact summary of the previous pass's top exclusion reasons (e.g. from `screenings`) and prior synthetic abstract into `UniversalAcademicSearchAgent` so it generates a broadened/redirected synthetic abstract instead of repeating the same `temperature=0.1` query.
4. **Loop 1 counting when `uncertain` goes downstream (#37):** Count only `include` papers with a downloaded PDF toward `target_included` (recommended), so `uncertain` papers don't prematurely stop Loop 1 from finding clearly relevant papers.

---

## 3. Proposed Block B Execution Order (80/20 Lightweight)

1. **Scaffolding:** Search judge (`SJ-1`/`SJ-3`) + 60-paper gold validation check + `--run-search` + `search_precision` in `scoring.py`/`compare.py` + `eval/reference.json` test (#47).
2. **Persistence & Ingestion fixes:** Migration `0004` (`screenings`, `extractions`), `store` node, #34 (missing `openalex_id`), #35 (upsert duplicate), #40 (PDF fallback — measured on the 22 gold includes against `> 15/22`).
3. **Screening experiment `BX-SC1` (`TARGET=screening_exclude`):** Per-criterion schema + deterministic decision + prompt `v2` (+ #37 `uncertain` downstream). Cluster run + `eval-compare`. *(Optional `BX-SC2` only if needed.)*
4. **Search fixes & experiments (`TARGET=search_precision`):** Guarded fix (429 retry cap + optional `subfield_id` filter #7), then `BX-SE1` (dedup + all `locations` PDF check), then `BX-SE2` (search prompt `v2`).
5. **Loop 1:** Conditional graph edge, query rewrite from exclusion reasons, skip already-screened papers from `screenings`, cap iterations, fake-LLM loop tests, updated `golden_run.json`.
6. **Close Block B:** Drift check, `eval/reports/2b_block_b.md`, `docs/notes/phase2b_explanations.md`, `docs/findings.md` update.

---

## 4. Batched Open Decisions for the Owner

1. **Screening schema & decision derivation (Section 2.1):**
   - **Recommended (`SC-1`):** Per-criterion checklist (`inclusion_checks` + `exclusion_checks` with 1-line evidence) **before** `reasoning`, with `decision` derived deterministically in Python from the check statuses.
   - *Alternative (`SC-2`):* Per-criterion checklist, but LLM still emits `decision`.
2. **`uncertain` papers downstream & S1 Include gate (Section 2.1, #37):**
   - **Recommended (`U-1`):** Send `uncertain` papers downstream to ingestion & extraction (tagged `screening_decision="uncertain"`), and amend S1 so only `exclude`/`failed` on a gold `include` trips the hard Include gate (`uncertain` on gold `include` still counts as a `screening_include` loss; `uncertain` on gold `exclude` is not a win).
   - *Alternative (`U-2`):* Keep `uncertain` dropped downstream, remove "conservative/uncertain" wording from prompt `v2`, and keep S1 unchanged.
3. **Search judge while Claude CLI is blocked by HTTP 403 (Section 2.4):**
   - **Recommended (`SJ-1` / `SJ-3`):** Use cluster `gpt-oss:20b-ctx32k` with the exact Phase 2a per-check labeling prompt on new papers only (cached, token counts reported), validated first against the 60 existing gold screening papers (with optional `--search-judge claude` fallback once CLI auth is restored).
   - *Alternative (`SJ-2`):* Wait for Claude CLI billing/API key restoration before running search experiments.
4. **Review-independent `extractions` table vs extraction prompt (Section 2.2):**
   - **Recommended (`EX-1`):** Store only the 5 review-independent fields (`method`, `dataset`, `task`, `main_findings`, `limitations`) + `paper_type` in shared `extractions`, map `not_found` → `not_reported` (Tier 1/2 `full` mode) vs `missing` (Tier 3 `fields` mode) at store time, and **leave Block C's kept extraction prompt untouched**.
   - *Alternative (`EX-2`):* Also remove `research_question` and `relevance_to_research_question` from `extraction.py` now and re-verify on the cluster with `FIX=1`.
5. **PDF fallback scope (#40, Section 2.5):**
   - **Recommended (`PDF-1`):** Multi-candidate OpenAlex `locations` (by `openalex_id` then `doi`, capped at 5 attempts) + browser-like headers + `<meta name="citation_pdf_url">` extraction on HTML landing pages.
   - *Alternative (`PDF-2`):* Multi-candidate OpenAlex `locations` only (no HTML meta extraction).
6. **Block B latency gate & Loop 1 counting (Sections 2.4 & 2.6):**
   - **Recommended:** Keep latency report-only in Block B (same as Block C; budget revisited in Block D), and in Loop 1 count only `include` papers with a downloaded PDF toward `target_included` (default 10, max 2 re-search iterations).
   - *Alternative:* Enforce the 174.48 s latency gate in Block B, or also count `uncertain` papers with PDFs toward `target_included`.
