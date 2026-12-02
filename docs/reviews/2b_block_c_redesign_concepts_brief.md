# Phase 2b Block C Redesign: Practical Full-Body Extraction & Section-Aware RAG

* **Author:** Mohamed Elsayed
* **Date:** 2026-12-02
* **Predecessors:** [Block C concepts brief](2b_block_c_concepts_brief.md) (2026-11-29), [Phase 2b design Part 3](../designs/phase2b.md#part-3--block-c-paper-reading), [experiments_2b.md](../experiments_2b.md) (rows `CF`, `CD1`, `D-A`, `D-B`, `D-C`, `D-D` and correctness judge `v3` re-judging), [v3 blind audit](../../eval/audits/2b_block_c_v3_audit.json)

## Overview

The Block C diagnostics (`CF`, `CD1`, `D-A`, `D-B`, `D-C`, `D-D`) and the `v3` correctness-judge update overturned the original Block C assumption that retrieval alone on `qwen2.5-coder:7b` could drive strong extraction quality:

* **7B hits a synthesis ceiling even with perfect retrieval.** Under judge `v3` (blind-audited at `48/54 = 88.9%` binary agreement on Ref + D-B), the 7B reference (`CF`) scores `16/28` correct (`55.2%` of 29) and `3/28` complete (`10.3%`). Injecting every gold chunk at rank 5 (`CD1`) moves 7B only to `18/29` correct and `3/29` complete; moving every gold chunk to rank 1 (`D-A`) lifts partial correctness to `21/29` but drops `complete` to `2/29` (`6.9%`).
* **Stronger readers + full paper unlock high correctness and completeness.** `qwen3.6:27b` with thinking ON at 32k (`D-D`) reaches `19/29` correct and `10/29` complete overall — and **`15/19` correct / `7/19` complete** on the 4 papers that fit (`15/15` correct and `7/15` complete on the 3 full papers shared with `D-C`, beating 27B oracle `14/15` and `5/15`).
* **Three practical gaps remain:**
  1. **Oversized papers fall back to weak retrieval:** 2 of 6 papers (`W4414975314` ~42.8k raw tokens, `W7127576860` ~31.2k raw tokens) exceeded the 32k raw-paper cutoff and lost `5/10` fields to normal v1 retrieval misses.
  2. **Thinking decode dominates extraction latency:** `D-C` (27B oracle, ~8k prompt, think ON) took `122.9 s/paper` and `D-D` (27B full paper, ~13–15k prompt, think ON) took `125.9 s/paper`. Full-paper prefill added only **~3 s/paper**; ~95% of the ~2 min/paper cost came from decoding ~4,000–5,500 thinking tokens at ~42 tok/s.
  3. **Prompt `v2` artificially caps `complete`:** `src/llm/prompts/extraction.py:35-36` instructs the model to write *"a concise answer supported strictly by that quote and block"*, forcing single-sentence, single-aspect answers where gold values synthesize multiple aspects (e.g., all stated limitations, sample size + setting + wave, outcomes + subgroup contrasts).

**Goal of the redesign:** pick and validate the best practical extraction design for the production pipeline — strong correctness and completeness without hurting faithfulness, at practical extraction speed (~15–30 s/paper, no hard cap in Block C), while simultaneously upgrading chunking and retrieval so **Phase 3 chat** gets section-labelled chunks and strong reference-free RAG.

---

## Offline Sanity Check: PDF Sections, Token Sizes & 29 Gold Quotes

Executed offline on 2026-12-02 against all 6 frozen extraction-gold PDFs in `EVAL_DATA_DIR/pdfs/` using PyMuPDF (`fitz` `1.27.2.3`) ToC (`doc.get_toc()`) + font/bold layout heuristics (`page.get_text("dict")`), counted with the repo's Qwen tokenizer (`Qwen/Qwen2.5-Coder-7B-Instruct`):

| Paper | Pages | PDF ToC | Raw Tok | Tier 1 (No Refs/Ack) | Tier 2 (Body Only) | Refs Tok | Appdx Tok | Chosen 32k Tier | Chars / Tok | `chars/3` | `chars/3.2` | Est. Full Prompt Tok | Gold Quotes Matched |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- |
| `W4393202030` | 9 | 0 | 3,054 | 2,267 | 2,267 | 713 | 0 | Tier 1 (`no_refs`) | 5.18 | 3,914 | 3,669 | ~3,587 | **5/5** |
| `W4405090304` | 10 | 0 | 11,119 | 7,700 | 6,158 | 3,417 | 1,542 | Tier 1 (`no_refs`) | 4.14 | 10,637 | 9,973 | ~9,224 | **4/4** |
| `W4414975314` | 59 | 31 | 42,847 | 38,808 | 10,042 | 3,882 | 28,766 | Tier 2 (`body_only`) | 3.91 | 13,084 | 12,267 | ~11,638 | **5/5** |
| `W4416729275` | 15 | 0 | 13,318 | 8,270 | 8,174 | 4,759 | 96 | Tier 1 (`no_refs`) | 4.06 | 11,187 | 10,488 | ~9,806 | **5/5** |
| `W7127576860` | 15 | 21 | 31,170 | 25,136 | 25,136 | 6,026 | 0 | Tier 1 (`no_refs`) | 3.42 | 28,617 | 26,829 | ~27,200 | **5/5** |
| `W7162423762` | 21 | 0 | 11,303 | 5,807 | 5,807 | 4,867 | 0 | Tier 1 (`no_refs`) | 4.08 | 7,890 | 7,397 | ~7,247 | **5/5** |
| **Total** | — | — | — | — | — | — | — | **6/6 fit 32k** | — | — | — | **max ~27.2k** | **29/29 (100%)** |

*(Note: `EVAL_DATA_DIR/pdfs/` currently holds the 6 extraction-gold PDFs; freezing the downloadable screening-set gold includes via `includes_text.py` during the design/implementation stage will additionally report the 32k fit rate outside the 6 gold papers.)*

### Four Empirical Findings from the Offline Check

1. **6 of 6 gold papers fit 32k — and 5 of 6 drop below ~11.7k full-prompt tokens.** Removing bibliography and oversized appendices shrinks `W4414975314` (59 pages) from `42,847` raw tokens to `10,042` body tokens (`-77%`), and `W7127576860` from `31,170` to `25,136` tokens (`-19%`, leaving `~5.3k` tokens of headroom inside `32,512` for JSON output or capped thinking). **64k context is unnecessary.**
2. **29 of 29 gold quotes survive PyMuPDF `get_text("dict")` reconstruction and the 3-tier subtractive policy (`100%`).**
3. **Unconditional appendix stripping would lose real gold evidence — conditional Tier 2 is required.** On `W4405090304`, `References` occupy pages 7–8 while `Experimental Setup` sits on page 10 (after `References`) and holds the gold `dataset` quote. Because Tier 1 (`no_refs` = `7,700` tokens) already fits the budget, Tier 1 retains pages 9–10 and preserves `4/4` quotes. Tier 2 strips `appendix` *only* when Tier 1 exceeds the budget (as on `W4414975314`, where `28,766` tokens of appendix episodes/tables push Tier 1 to `38.8k`), while still preserving any section explicitly labelled `limitations`, `threats to validity`, `ethics`, or `broader impact`.
4. **The old `chars / 3 <= 28,000` heuristic falsely rejects dense table-heavy papers.** `W7127576860` has `85,853` non-reference characters (`chars/tok = 3.42` due to dense benchmark tables on pages 9–11): `chars / 3 = 28,617 > 28,000`, which would falsely trigger fallback even though its true Qwen prompt is `~27,200` tokens. Using **`chars / 3.2 <= 27,500`** (or counting with a lightweight budget estimator and keeping the `PromptTruncatedError` guard as backstop) accepts `W7127576860` (`26,829 <= 27,500`) while staying conservative against 32k overflow.

---

## Analysis

Findings are synthesized across design, codebase, structural, implementation-readiness, and zoom-out lenses.

### Blockers & Architectural Constraints to Resolve in the Design

**1. Frozen `page_text/*.json` vs. PyMuPDF PDF-level section parsing.**
Today `src/pipeline/ingestion/pdf.py:80` returns `list[str]` via `page.get_text()`, and `eval/harness/run.py` reads frozen `EVAL_DATA_DIR/pages/<paper_key>.json` (`list[str]`). PyMuPDF layout/font + ToC detection needs access to the PDF (`fitz.open(pdf_path)`).
* **Requirement:** `src/pipeline/ingestion/pdf.py` gains structured extraction (ToC + `page.get_text("dict")` font/bold heading detection, with a text-heuristic fallback for plain `list[str]` inputs or PDFs without font hierarchy). In `eval/`, either freeze structured section-annotated page output alongside `pages/` from the existing `EVAL_DATA_DIR/pdfs/` (verified against `pdf_sha256` and all 29 gold quotes) or read directly from `EVAL_DATA_DIR/pdfs/` with the same `src` parser so `src` and `eval` never diverge.

**2. Faithfulness judging at 32k (`S3` & `gpt-oss:20b-ctx32k`).**
`D-D` ran `--correctness-only` because `gpt-oss:20b-ctx16k` raises `PromptTruncatedError` on prompts > 16k. Under our subtractive 32k policy, 5 of 6 gold papers are `< 12k` prompt tokens and `W7127576860` is `~27.2k`.
* **Requirement:** Build and calibrate `gpt-oss:20b-ctx32k` on `calibration_v1` (30 calls, after checking free GPU memory on the 40 GB A100 slice) before any S1 full-body experiment, and re-judge the reference with it (preserving the existing Block C `phase2b.md` C3/C4 contract). All extraction model candidates must stay in `qwen` (or `llama`/`gemma`/`mistral`) to satisfy the `eval/harness/families.py` judge family rule.
* **Watch-item (`quote_not_in_context`):** In `D-B` (14B) and `D-C` (27B), `4/5` and `3/4` faithfulness losses were `supported` verdicts flipped solely by `quote_not_in_context` when `gpt-oss` spliced/paraphrased its own `support_quote` (even at `20/20` verified pipeline evidence in `D-C`). Monitor `quote_not_in_context` counts closely when testing the fuller `v3` prompt.

**3. Heading detector precision traps observed on real PDFs.**
Our first prototype surfaced three real-PDF failure modes that the production parser must guard against:
* **ToC substring collisions:** Matching a ToC entry by substring (`toc_title in line`) falsely flagged body prose citing `"Appendix E.3"` on page 7 of `W4414975314` as an Appendix heading. Fix: exact normalized match (or stripped leading section-number match) on the ToC's target page only.
* **Bibliography years & numbered list items:** Regexes matching `^\d+\.\s+[A-Z]` matched numbered list items (`1. We introduce...`) and bibliography lines (`2020. Language models...`) on `W4405090304`. Fix: require font/bold prominence or PDF ToC confirmation when font hierarchy exists; restrict pure text-regex fallback to known canonical headings without trailing sentence punctuation.
* **Title/author blocks on page 1:** Large-font paper titles/affiliations on page 1 before `Abstract` must stay in `front_matter` rather than starting a `body` section.
* **Non-`references` sections after `References`:** Track `seen_references = True` once `References`/`Bibliography` starts; subsequent sections default to `appendix` *except* explicit `limitations` / `threats to validity` / `ethics` / `broader impact` headings, which stay `limitations`.

**4. Postgres schema & Phase 3 chat compatibility.**
`src/db/models.py` (`Chunk`) currently stores `(paper_id, page, ordinal, text, embedding, embedding_model, chunker_version)`.
* **Requirement:** Add nullable `section_title: Text` and `section_role: Text` columns to `chunks` (Alembic migration `0002`), propagate them through `PageChunk`, `NewChunk`, `StoredChunk`, and `ContextBlock`, and bump `CHUNKER_VERSION` to `"v2"`. Existing `is_chunked(..., CHUNKER_VERSION)` automatically re-chunks older papers on next ingest.
* **Phase 3 benefit:** `chunks` now carries exact section provenance (`p.4, Methods`) for Library QA citations, and `rank_chunks` / retrieval can exclude `section_role == "references"` by default so Phase 3 chat never pulls bibliography noise.

**5. Model availability & VRAM fit on the A100 40 GB MIG slice.**
Cluster Ollama is `0.40.14` with `OLLAMA_MAX_LOADED_MODELS=1` and `40,192 MiB` GPU memory (`qwen3.6:27b-ctx32k` used `20,118 MiB`, 100% GPU).
* Before pulling a candidate fast Qwen MoE (`qwen3:30b-a3b`, `qwen3.5:35b-a3b`, or `qwen3.6:35b-a3b`), check which tags exist in Ollama's library and run the `nvidia-smi` / `ollama ps` 100%-GPU check (backlog #44) so CPU spill never corrupts timings or scores.
* Note that `qwen3.6:27b` uses hybrid linear attention (small KV cache: ~17 GB at 16k → 20.1 GB at 32k), whereas standard-attention `qwen3:14b` already took ~20 GB at 16k; check 32k VRAM fit before testing `qwen3:14b` if needed as fallback.

**6. Single-change discipline under S1 (`docs/designs/phase2b.md` S1).**
Redesigning extraction involves four distinct levers: (1) section-aware `v2` chunking + subtractive 32k full-body context, (2) fuller `v3` extraction prompt, (3) extraction model swap (fast non-thinking / MoE model), and (4) improved retrieval for oversized fallback papers + Phase 3.
* **Discipline:** Use fast eval-only **diagnostics** (never moving `eval/reference.json`, each with a pre-registered reading rule in `docs/decisions.md`) to pick the winning model/thinking mode and verify interactions, then land each production change in `src/` as its own **one-change S1 experiment** (or guarded fix for `v2` section metadata) against `eval/reference.json`.

### Inventive Transforms & Ideal Final Result

* **Subtractive 3-tier full-body instead of aggressive section filtering or 64k:** Keeps facts tucked inside unexpected sections (like `W7127576860:limitations` on p.7 inside *Evaluation* and `W4405090304:dataset` on p.10 after *References*), eliminates 5/5 fallback misses on the gold set, stays inside 32k for both extractor and judge, and avoids 64k OOM/calibration risks.
* **Decoupling `value` synthesis from the single-quote anchor:** Prompt `v3` asks for a complete 1–3 sentence `value` supported across all provided blocks while keeping `block_id` + verbatim `quote` as the primary verified evidence anchor. This removes the `v2` self-handicap on `complete` with zero breaking change to `ExtractedField` or `has_evidence`.
* **Shared ingestion investment for Block C + Phase 3:** Section-labelled chunks + reference-free hybrid retrieval simultaneously harden Block C's Tier-3 oversized fallback and give Phase 3 Library QA clean, section-cited RAG.

**Ideal Final Result:** Every standard academic paper is read in full (body without bibliography/bloat) with explicit section headings at ~15–30 s/paper on the A100 slice, achieving high correctness and completeness without losing faithfulness or verified evidence; truly massive papers fall back gracefully to section-aware hybrid retrieval; and Phase 3 chat inherits section-labelled, reference-free chunks from Postgres.

---

## Goals vs. Non-Goals

### In-Scope Goals
* **Strong correctness & completeness without faithfulness loss:** Substantially beat the 7B reference (`16/28` corr, `3/28` comp, `25/28` faithful under `v3`) on all 6 gold papers (including the two previously oversized papers), with `gpt-oss:20b-ctx32k` guarding faithfulness and `evidence` verified per field.
* **Practical extraction speed (~15–30 s/paper):** Eliminate the ~125 s/paper thinking bottleneck (target ~15–30 s/paper; no hard latency cap in Block C; end-to-end budget revisited in Block D alongside parallel extraction).
* **Section-aware PDF ingestion (`CHUNKER_VERSION="v2"`):** PyMuPDF ToC + font/bold heading detection (with text fallback), storing `section_title` and `section_role` on chunks in Postgres (`0002` migration) and verifying `29/29` gold quotes match.
* **3-tier subtractive 32k context builder:** Tier 1 (strip references/acknowledgements) → Tier 2 (also trim appendices, preserving late limitations/ethics) → Tier 3 (improved retrieval fallback for >32k main bodies).
* **Fuller-answer extraction prompt (`v3`):** Complete, specific multi-aspect answers grounded in all provided blocks, explicitly excluding prior-work gaps from `limitations`, while retaining primary verbatim `block_id` + `quote` evidence.
* **Offline-screened fallback retrieval & Phase 3 RAG:** Screen `CX1–CX5` candidates offline (`RETRIEVAL_ONLY=1`, over non-reference `v2` chunks) so the best lean retrieval stack powers both Tier-3 fallback and Phase 3 Library QA.
* **Block C closing checks on the redesigned pipeline:** `CD3` placebo, `CX7` offline evidence enforcement, 5-paper unseen faithfulness check, and one-time Claude Sonnet CLI confirmation (with owner approval).

### Out-of-Scope Non-Goals
* **64k extraction or judge contexts** (rejected: unnecessary after reference/appendix stripping and risks `gpt-oss` judge OOM / uncalibrated long-context degradation).
* **Running `CD2` (full paper) or `CD3` (placebo) on `qwen2.5-coder:7b`** (superseded by `D-D` and the redesign).
* **Multi-family model benchmarks (`llama`/`gemma`/`mistral`), screening model swap, or end-to-end parallel extraction / latency gating** (stay in Block D).
* **Immediate switch to 1-call-per-field** (kept only as a conditional fallback if single-call thinking-OFF + `v3` prompt drops `complete` or shows cross-field bleed).
* **Heavy retrieval steps (cross-encoder reranker, contextual retrieval, HyDE)** (stay in backlog #52–#54).
* **Re-tuning or calibrating correctness judge `v3`** (`48/54 = 88.9%` blind audit agreement is sufficient; backlog #49 stays deferred).
* **Building `extractions` / `screenings` tables** (stay in Block B per 2026-11-30 decision).

---

## Alternatives Weighed

| Alternative | Pros | Cons | Decision |
| --- | --- | --- | --- |
| **Keep Block C strictly on `qwen2.5-coder:7b`** | Preserves strict Block C (reading) vs Block D (models) separation | 7B stalls at `2–3/29` complete even with rank-1 oracle; prompt/context experiments on 7B measure 7B limits, not real pipeline quality | **Rejected** (owner decision 1a) |
| **64k context (`num_ctx=65536`) without stripping** | Fits raw 45k papers without a section parser | `gpt-oss:20b` judge OOM/slowness at 64k; bibliography & 29k appendix noise dilute attention; gives Phase 3 nothing | **Rejected** (owner decision 4a) |
| **Unconditional appendix stripping** | Simpler rule than 3-tier subtractive | Loses `W4405090304:dataset` (p.10 `Experimental Setup` placed after `References`) | **Rejected** (empirical offline check) |
| **Aggressive "relevant sections only" filter** | Smaller prompts | Drops facts placed outside canonical sections (e.g., `W7127576860:limitations` on p.7 inside *Evaluation*) | **Rejected** (subtractive full-body wins) |
| **Pure text-regex heading detection on `pages: list[str]`** | Zero change to frozen `page_text/*.json` | Lower accuracy on unnumbered/multi-column PDFs; false positives on numbered lists and citation years | **Fallback only** behind PyMuPDF ToC + font/bold (owner decision 3a) |
| **1 call per field (5 calls/paper) immediately** | Eliminates cross-field bleed; focused chunks per field | Only 1/19 cross-field miss in D-D; relies on Ollama KV-cache hits (5× prefill penalty on cache miss/concurrency); loses joint coherence | **Deferred to conditional fallback** (owner decision 5a) |
| **Strict `<= 11 s/paper` speed target to preserve 7B's `174.48 s` budget** | Zero budget amendment in Block D | Forces MoE thinking-OFF or 7B even if a 20–25 s/paper reader gives much higher completeness | **Rejected** (owner decision 7a: target ~15–30 s/paper, revisit budget in Block D) |

---

## Key Decisions & Staging for Next Steps

### Owner Decisions (2026-12-02)

1. **Extraction model in Block C (1a):** Adopt the winning fast extraction model inside Block C (via diagnostics + an S1 experiment); keep broader model/family benchmarks, screening/embedding benchmarks, and end-to-end latency in Block D.
2. **Diagnostic model candidates (2a):** Test `qwen3.6:27b` (thinking OFF) + one fast Qwen MoE supported on cluster Ollama `0.40.14` (thinking OFF and lightly capped ON); test `qwen3:14b` (thinking OFF) only if needed.
3. **Section detection (3a):** Use PyMuPDF layout/font + PDF ToC (`page.get_text("dict")` + `doc.get_toc()`, with text-heuristic fallback) for both reference stripping and Phase 3 section-labelled chunks, verifying all 29 gold quotes still match.
4. **Full-body context strategy (4a):** Subtractive 3-tier full-body at 32k (Tier 1 strip references/acknowledgements; Tier 2 trim appendices only if needed while keeping late limitations/conclusion/ethics; Tier 3 fall back to improved retrieval if body still > 32k).
5. **Call granularity (5a):** Start with 1 call/paper using the fuller `v3` prompt; keep 1-call-per-field only as a conditional fallback if single-call drops `complete` or bleeds across fields.
6. **Original Block C steps (6a):** Skip `CD2` on 7B; screen retrieval candidates (`CX1–CX5`) offline with `RETRIEVAL_ONLY=1`; run `CD3` placebo, `CX7` offline evidence enforcement, 5-paper unseen check, and Claude Sonnet confirmation on the redesigned pipeline.
7. **Speed target & Block D budget (7a):** Target ~15–30 s/paper practical extraction speed in Block C (quality-first, no hard cap); revisit the 7B-derived `174.48 s` end-to-end budget in Block D alongside parallel extraction.

### Agent-Decided Defaults

* **Judge contract:** Calibrate `gpt-oss:20b-ctx32k` once on `calibration_v1` (30 calls, after GPU free-memory check) so every full-body S1 experiment guards faithfulness. Keep correctness judge `v3` unchanged.
* **Schema stability:** Keep `ExtractedField` (`status`, `value`, `block_id`, `quote`) and `has_evidence` unchanged while updating prompt `v3` to synthesize complete 1–3 sentence `value` answers anchored by one primary verbatim quote.
* **Storage:** Keep all chunks (including `references`/`appendix`) in Postgres with `section_title` and `section_role` tags (`CHUNKER_VERSION="v2"`, Alembic migration `0002`); filter `references` at query/context-build time rather than discarding them at ingest.

### Staged Execution Order (Next Steps)

1. **Design addendum & EGM review:** Draft the Block C redesign addendum in `docs/designs/phase2b.md` (amending Part 3 and recording the 2026-12-02 decisions in `docs/decisions.md`), then run the consolidated EGM design review (`docs/reviews/2b_block_c_redesign_consolidated_review_report.md`).
2. **Stage 1 — Section-aware ingestion & 3-tier builder (`v2` chunker):** Implement PyMuPDF ToC+font heading parser, `section_title`/`section_role` columns (migration `0002`), 3-tier subtractive 32k builder (with calibrated `chars / 3.2 <= 27,500` fit rule), and `includes_text.py` fit-rate check on screening-set gold includes. Verify `29/29` gold quotes offline.
3. **Stage 2 — Offline retrieval screen (`RETRIEVAL_ONLY=1`):** Screen Tier-3 fallback / Phase 3 retrieval improvements (reference exclusion, front-matter pinning, cross-field dedup, hybrid BM25+RRF, `bge-small-en-v1.5`) offline on CPU; keep the winning lean stack for Tier-3 fallback and Phase 3 chat.
4. **Stage 3 — Calibrate `gpt-oss:20b-ctx32k` + Fast Model Diagnostics (eval-only):**
   * Check available Qwen MoE tags on Ollama `0.40.14` + free A100 VRAM.
   * Calibrate `gpt-oss:20b-ctx32k` on `calibration_v1` (NO_SELECT first; promote when entering S1 full-body experiments).
   * Run fast diagnostics (pre-registered reading rules in `docs/decisions.md`) on the 3-tier full-body context:
     * **D-E:** `qwen3.6:27b-ctx32k` thinking OFF (~20–28 s/paper est.)
     * **D-F:** Fast Qwen MoE (e.g., `qwen3:30b-a3b` / `35B-A3B`) thinking OFF (~8–12 s/paper est.) and lightly capped thinking ON (~25–35 s/paper est.)
     * *(Optional **D-G**: `qwen3:14b-ctx32k` thinking OFF only if D-E/D-F miss the quality/speed target.)*
5. **Stage 4 — S1 Single-Change Experiments (moving `eval/reference.json`):**
   * **CX-M:** Extraction model swap to the winning fast model (with `gpt-oss:20b-ctx32k` guarding faithfulness).
   * **CX-FB:** Subtractive 3-tier full-body 32k context + section headings (`target=correctness`, `faithfulness` guard).
   * **CX-P3:** Fuller-answer extraction prompt `v3` (`target=correctness`, tracking `complete`, `faithfulness` guard, and `quote_not_in_context`). *(If single-call still drops `complete` or bleeds across fields, run conditional 1-call-per-field experiment **CX-PF**.)*
   * **CD3:** Placebo check on the redesigned pipeline (confirm guard stability).
   * **CX7:** Offline evidence enforcement on the final reference.
6. **Stage 5 — Block C Close:** Loop 2 trigger check, 5-paper unseen faithfulness run, owner-approved Claude Sonnet CLI confirmation (`>= 80%` agreement), cleanup of temporary diagnostic adapters, `eval/reports/2b_block_c.md`, drift check, and explanation notes.

No open questions remain for the brainstorm.
