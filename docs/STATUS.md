# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-12-03 · state as of commit `825cbf0` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** C — Paper reading (runs before Block B; decision 2026-11-29). Scaffolding (`CS`), Evidence fix (`CF`), Oracle diagnostic (`CD1`), extra diagnostics `D-A`, `D-B`, `D-C`, and `D-D`, tolerant `quote_in_chunks` alignment, correctness judge `v3` fix + re-judging + blind audit, Block C extraction redesign + consolidated EGM review resolution, **Step R1** (`v2` section ingestion, migration `0003`, 3-tier 32k builder, `includes_text.py` + `unseen.json`), and **Step R2** (`CR-R1` offline verification) done. Ready to start **Step R3**. Block A is closed.
- **Reference run:** `eval/results/20261201T070129-phase1-c071bef.json` (CF, accepted 2026-12-01; unchanged; frozen cluster baseline remains `eval/results/20261127T160606-phase1-e7f7169.json`).

## Last finished step

- **Block C Redesign Step R2 — Offline retrieval screen (`CR-R1`)** (`docs/designs/phase2b.md`, Part 3 Addendum CR3, row `CR-R1` in `docs/experiments_2b.md`, 2026-12-03):
  - Ran `RETRIEVAL_ONLY=1 RETRIEVAL_EXCLUDE_REFERENCES=true` (`20261203T073053-phase1-825cbf0`) and compared against `CF` reference (`20261201T070129-phase1-c071bef`): `prompt_recall` **10/29 -> 10/29** (`0W/0L`, net `+0`), `references`/`acknowledgements` blocks eliminated (**26/150 (17.3%) -> 0/150 (0.0%)**; role mix `101 body`, `28 appendix`, `16 front_matter`, `5 limitations`), total prompt tokens **50,625 -> 46,946 (`-3,679`)**, CPU retrieval time **1.113 s/paper mean** (`0.218–2.670 s`, all `<= 3 s/paper`).
  - Enabled `CR-R1` (`exclude_roles = ("references", "acknowledgements")`) by default on **Tier-3 fallback** (`src/pipeline/retrieval/context.py` when `context_full_body` is active, alongside explicit `RETRIEVAL_EXCLUDE_REFERENCES=true` for standalone RAG / Phase 3 Library QA), keeping default `fields` mode unchanged so the B3 S1 isolation gate holds until `CX-M+FB` is kept.
  - Because `includes_text.py` measured a `1/16` (**6.2% < 15%**) Tier-3 rate across downloadable screening-set gold includes, `CR-R2`/`CR-R3` were not triggered (deferred to Phase 3 Library QA); `CR-R4` remains deferred to Block D. Ticked the R1+R2 checklist item in `docs/plan_v2.md`.

- **Block C Redesign Step R1** (`docs/designs/phase2b.md`, Part 3 Addendum CR1 + CR2, 2026-12-02):
  - Implemented PyMuPDF ToC + font/bold section-aware parser (`extract_structured_pages`, `StructuredLine`, `StructuredPage`, `seen_references` guard, numeric/citation-year filtering, `src/pipeline/ingestion/pdf.py`) and `CHUNKER_VERSION="v2"` chunker (`chunk_structured_pages` splitting mid-page only on `section_role` change with `\n` preserved, plus optional text-heuristic metadata tagging on `chunk_pages`, `src/pipeline/ingestion/chunking.py`).
  - Added migration `src/db/migrations/versions/0003_chunk_sections.py` (nullable `section_title` and `section_role` on `chunks`), updated SQLAlchemy `Chunk`, `NewChunk`, `StoredChunk`, `PostgresRepository` (with `NULL`-safe `exclude_roles` via `or_(Chunk.section_role.is_(None), Chunk.section_role.notin_(exclude_roles))`), `InMemoryRepository`, and production `chunk_pdf` (`src/pipeline/ingestion/node.py`).
  - Implemented 3-tier subtractive 32k context builder (`no_refs` → `body_only` → `fields`, `27,500` / `3.2`, `src/pipeline/retrieval/context.py`), promoted `v2-full` rendering (`[Bn p.k | section]` in `full` mode only, `[Bn p.k]` preserved in `fields` mode, `src/llm/prompts/extraction.py`), wired `context_mode` + optional `reasoning_effort`/`max_tokens`/`extra_body={"think": ...}` + 32k `check_context_lengths` requirement across `src` and `eval`, and added `pdf_path` / `verified_pdf` with the B3 S1-isolation gate across all adapters and `run.py` / `truncation_check.py`.
  - Refactored `eval/gold_build/check_sections_tokens.py` onto `src`: verified **29/29 strict `prompt_hit`** (no `squash`) and **6/6 Tier 1–2** (`5` Tier 1 `no_refs`, `1` Tier 2 `body_only`, `0` Tier 3).
  - Built and ran `eval/gold_build/includes_text.py`: froze `16/22` downloadable screening-set gold includes (`EVAL_DATA_DIR/pdfs/` + `pages/`), measured **15/16 (93.8%) 32k fit** — Tier 1 `no_refs`: `13` (`81.2%`), Tier 2 `body_only`: `2` (`12.5%`), Tier 3 `fields`: `1` (`6.2%`, **Step R2 CR-R2/CR-R3 `>= 15%` gate NOT triggered**) — and wrote the 5 unseen papers to `eval/gold/v0/unseen.json` (`W3088040135`, `W4220861150`, `W4402705039`, `W4414934022`, `W4386525601`).
  - Verified B3 S1-isolation gate (`RETRIEVAL_ONLY=1` run `20261202T173536-phase1-98dd4f4` vs `CF` reference: **6/6 equal blocks**, `10/29 -> 10/29`, `+0` tokens on all 6 papers), regenerated `tests/fixtures/golden_run.json` for `v2` metadata, updated `docs/architecture.md` and `eval/README.md`, and passed `make test` (`646 passed`), `make integration` (`18 passed` incl. `0003` round-trip & Postgres `NULL` `exclude_roles`), `ruff check`, and `ruff format --check`.

- Resolved Block C extraction redesign EGM review (`docs/designs/phase2b.md` S1 / CG2–CG4 / Part 3 Addendum, `docs/decisions.md` rows `R1`–`R6`, `docs/plan_v2.md` Block C/D sync, 2026-12-02):
  - Applied all 6 owner review decisions `(a)` and all 25 review items (`B1`–`B8`, `M1`–`M10`, `N1`–`N7`) while keeping the addendum concise (`+76/-77` lines): `TARGET=complete` for `CX-P3`/`CX-PF` (`B1`), non-destructive `[P1]` placebo `CD3` before `CX-P3` (`B2`), B3 S1-isolation gate for `v2` chunking + `full`-mode-only section headers, whitespace-preserving `chunk_structured_pages` + strict `prompt_hit` check (`B4`), `pdf_path` across all adapters (`B5`), `chunk_pdf` wiring + Postgres `NULL`-safe `exclude_roles` (`B6`), full `--judge`/`--no-select` plumbing including `score.py` (`B7`), ratified S1 amendment i + updated `CG3` (`> 16/29` corr, `> 3/29` comp) (`B8`), paired `CX-M+FB` + correctness-first CR4 screening (`M1`), deferred `bge-small-en-v1.5` to Block D + offline Tier-3 retrieval screen in Step R2 (`M2`), agent-drafted domain-generic `v3` prompt with strict S3 faithfulness (`M3`), zero-thinking smoke check + stop-and-ask-owner 32k judge fallback (`M4`), and `0003`/`0004` migration erratum (`N1`).
- Block C extraction redesign addendum & consolidated EGM Goldfish review (`docs/designs/phase2b.md` Part 3 Addendum, `docs/reviews/2b_block_c_redesign_consolidated_review_report.md`, 2026-12-02):
  - Drafted the concise Part 3 Addendum (`CR1`–`CR6`, Steps `R1`–`R6`) specifying PyMuPDF ToC+font section-aware ingestion (`CHUNKER_VERSION="v2"`, migration `0003_chunk_sections.py`), 3-tier subtractive 32k context builder, `gpt-oss:20b-ctx32k` calibration + fast thinking-OFF / MoE diagnostics (`D-E`, `D-F1`, `D-F2`), S1-isolated experiments (`CX-M`, `CX-FB`, `CX-P3`, conditional `CX-PF`), offline retrieval screen (`CR-R1`–`CR-R4`), and Block C closing checks.
  - Ran all 5 EGM review stages (Stages 5–9) via 3 independent fresh-context Goldfish reviewers in consolidated mode: **8 Blockers**, **10 Majors**, and **7 Nits** deduplicated in `docs/reviews/2b_block_c_redesign_consolidated_review_report.md`, with **6 batched owner decisions** (`B1`, `B2`, `M1+B3`, `B8`, `M2`, `M3`) to settle before applying review fixes and starting Step R1.
- Block C extraction redesign brainstorm & offline PDF sanity check (`docs/reviews/2b_block_c_redesign_concepts_brief.md`, `eval/gold_build/check_sections_tokens.py`, 7 owner decisions `1a`–`7a` recorded in `docs/decisions.md`, 2026-12-02):
  - Offline PyMuPDF ToC + font/bold check across all 6 extraction-gold PDFs verified **6/6 papers fit 32k** (`5/6` under `11.7k` prompt tokens; `W4414975314` shrinks `42.8k → 10.0k` via Tier 2 body-only, `W7127576860` `31.2k → 25.1k` via Tier 1 no-refs) and **29/29 gold quotes match (`100%`)**, with Tier 1 preserving `W4405090304`'s page 10 gold `dataset` quote after References and `chars / 3.2 <= 27,500` fixing table-density over-estimation on `W7127576860`.
  - Owner approved `(a)` on all 7 redesign decisions: adopt fast extraction model inside Block C (test `qwen3.6:27b` thinking OFF + fast Qwen MoE thinking OFF/lightly capped ON), PyMuPDF ToC+font section detection (`CHUNKER_VERSION="v2"`, migration `0002`), 3-tier subtractive 32k context, 1 call/paper with fuller `v3` prompt, skip `CD2` on 7B and screen retrieval offline (`RETRIEVAL_ONLY=1`), target ~15–30 s/paper quality-first in Block C and revisit the `174.48 s` budget in Block D.
- Block C extra diagnostics `D-C` and `D-D` with `qwen3.6:27b` (`bcbdbd4bcf86`, thinking ON, `max_tokens=6144`, 180 s/paper time guard; eval-only, reading rules in `docs/decisions.md` before each run, rows `D-C` and `D-D` in `docs/experiments_2b.md`; reference unchanged; judged with correctness judge `v3` `gpt-oss-20b-ctx16k`, 0 format failures):
  - Added eval-only adapters `oracle-think` (`eval/harness/adapters/oracle.py`) and `full-think` (`eval/harness/adapters/full_paper.py`), `--correctness-only` judging (`eval/harness/judge.py` + independent scoring in `eval/harness/scoring.py`), `--max-extraction-s` per-paper time guard and extraction-model warm-up (`eval/harness/run.py`), derived Modelfiles (`eval/ollama/Modelfile.qwen3.6-27b-ctx16k`, `Modelfile.qwen3.6-27b-ctx32k`), and unit tests (613 passed, ruff clean).
  - **D-C** (`20261201T220840-oracle-think-9f360a7`, `qwen3.6:27b-ctx16k`, CD1 rank-5 oracle, 100% GPU): on the 4 papers fitting 16k (`20` fields), `correctness` **18/20 (90.0%)**, `complete` **8/20 (40.0%)** (`+7` paired vs Ref, `+6` vs CD1, `+7` vs D-A, `+4` vs D-B), `evidence` **20/20 (100%)**, `faithfulness` **16/20** (3 `quote_not_in_context` flags). `W4405090304` (`10,232+6,144`) and `W7127576860` (`10,641+5,505`) tripped the 16k `PromptTruncatedError` guard (9 fields lost); extraction times 94.1–155.6 s/paper (mean 122.9 s, all < 180 s guard).
  - **D-D** (`20261201T222717-full-think-9f360a7`, `qwen3.6:27b-ctx32k`, `20,118 MiB / 40,192 MiB`, 100% GPU, correctness-only): 4 papers sent full (`W4393202030`, `W4405090304`, `W4416729275`, `W7162423762`; 19 fields) and 2 oversized papers fell back to normal `phase1` blocks (`W4414975314` ~45.7k full tokens, `W7127576860` ~33.3k full tokens; 10 fields). Overall: `found` **29/29**, `evidence` **26/29 (89.7%)**, `correctness` **19/29 (65.5%)** (`+2` paired vs Ref, `+1` vs CD1, `-2` vs D-A/D-B/D-C), `complete` **10/29 (34.5%)** (`+6` vs Ref, `+7` vs CD1, `+8` vs D-A, `+3` vs D-B). On the 4 full papers: `15/19` corr, `7/19` comp (`15/15` corr and `7/15` comp on the 3 full papers D-C also completed vs D-C's `14/15` and `5/15`). On the 2 fallback papers: `4/10` corr, `3/10` comp (5 retrieval misses). Extraction times 104.3–156.6 s/paper (mean 125.9 s, 0 failed calls, all < 180 s guard).
  - 5-cause error counts (non-correct / 29): D-C = 9 context-guard, 0 retrieval, 1 multi-aspect ambiguity, 0 generic/cross-field, 1 judge strictness; D-D = 0 context-guard, 5 retrieval (fallback papers), 1 multi-aspect ambiguity, 1 generic/cross-field, 3 judge strictness.
- Block C correctness judge `v3` blind audit (`eval/audits/2b_block_c_v3_audit.json`, `docs/decisions.md` 2026-12-01; overwritten with fresh Gemini blind audit per owner instruction; no judge or scoring code changed; reference unchanged):
  - Audited all 54 scored fields across Ref (`20261201T070129-phase1-c071bef`, 28 fields) and D-B (`20261201T084937-oracle-nothink-b4bb62e`, 26 fields) blindly under the `v3` rubric before loading `gpt-oss-20b-ctx16k` verdicts.
  - Agreement on `Correct+Partial` vs `Incorrect`: `48/54` (88.9%) pooled — Ref `25/28` (89.3%), D-B `23/26` (88.5%). Agreement on all three levels (`Correct` / `Partially correct` / `Incorrect`): `43/54` (79.6%) pooled — Ref `23/28` (82.1%), D-B `20/26` (76.9%).
  - `Partially correct` is not too lenient: the judge skews stricter at the binary boundary (`5` judge-`no` / audit-`partial` vs `1` judge-`partial` / audit-`no`, `W4414975314/main_findings` in Ref), catching all `14` wrong-entity/number/prior-work-gap/wrong-finding cases as `no`.
- Block C correctness judge `v3` and scoring update (commit `2b6318f`, `docs/decisions.md` 2026-12-01; no extraction re-runs; reference unchanged):
  - Updated `eval/harness/judge_prompts.py` and `eval/harness/judge.py` to correctness prompt `v3`: judges extracted value against `gold_value` with `gold_quote` and field description as context (`yes` = Correct, `partial` = Partially correct, `no` = Incorrect). Separated `faithfulness_prompt_sha()` from `correctness_prompt_sha()` (recorded `faithfulness_prompt_sha` in `eval/judge.json`) so correctness updates leave faithfulness calibration and cached faithfulness verdicts untouched.
  - Updated `eval/harness/scoring.py` and `eval/harness/compare.py`: `correctness` counts `yes` + `partial` as primary metric; `complete` (`yes` only) is reported beside it (`correctness.complete` in results JSON and report-only `complete` row in `eval-compare`).
  - Re-judged and re-scored Ref (`16/28` correct, `3/28` complete), CD1 (`18/29` correct, `3/29` complete), D-A (`21/29` correct, `2/29` complete), and D-B (`19/26` correct, `5/26` complete) with 0 format failures and 100% faithfulness cache hit. All 10 owner validation cases passed (6 expected Correct/Partially correct, 4 expected Incorrect).
- Block C tolerant judge quote matcher (commit `3126aea`, `docs/decisions.md` 2026-12-01):
  - Aligned `quote_in_chunks` (`eval/harness/judge.py`) with `src/pipeline/extraction/evidence.py`'s bracketed-ellipsis
    rule (`[...]`, `[…]`) alongside whitespace/hyphen stripping and sentence-end splits (`calibration_v1` unchanged at
    27/30; 0 of 9 `quote_not_in_context` flips removed across Ref, CD1, D-A, D-B).
- Block C extra diagnostics `D-A` and `D-B` (commit `26f3153`; eval-only, rows `D-A` and `D-B` in `docs/experiments_2b.md`; reading rules in
  `docs/decisions.md`; reference unchanged):
  - **D-A** (`ADAPTER=oracle-r1`, `20261201T082026-oracle-r1-b4bb62e`, gold chunk at rank 1, `qwen2.5-coder:7b-ctx16k`):
    `correctness` 9/29 (+3 abs / +2 paired vs ref; +2 abs / +2 paired vs CD1, `< +3` bar), `faithfulness` 26/29 (+0 vs
    ref; -2 vs CD1; all 3 unfaithful are `quote_not_in_context`), `extraction_found` 29/29, evidence 17/29 (58.6%), gold
    chunk cited 19/29 (vs 10/29 in CD1).
  - **D-B** (`ADAPTER=oracle-nothink`, `EXTRACTION_MODEL=qwen3:14b-ctx16k`, thinking off via `reasoning_effort="none"`,
    20 GB / 100% GPU, `20261201T084937-oracle-nothink-b4bb62e`, rank-5 CD1 context): `correctness` 7/29 (7/26 judged; +1
    abs / +2 paired vs ref; +0 abs / +0 paired vs CD1, `< +4` bar), `faithfulness` 21/26 (-2 vs ref; -4 vs CD1; 4 of 5
    unfaithful are `quote_not_in_context` flags), `extraction_found` 26/29, evidence 20/26 (76.9%), gold chunk cited
    17/26. Inspection shows the uncalibrated correctness judge penalized 6–8 accurate/richer 14B answers against the
    1-sentence `gold_quote`.
- Block C Step 4 (Oracle diagnostic `CD1`, row `CD1` in `docs/experiments_2b.md`, commit `b4bb62e`):
  - Recorded the CD1 reading rule in `docs/decisions.md` before the run, built `eval/harness/adapters/oracle.py` and
    unit tests (`tests/unit/eval/test_oracle_adapter.py`), updated `docs/architecture.md` and `eval/README.md` (commit
    `1f23efa`).
  - Cluster run `20261201T075035-oracle-1f23efa`, judged by `gpt-oss-20b-ctx16k` (0 format failures) and re-scored:
    `prompt_recall` 29/29 (+19), `extraction_found` 29/29 (+1), `faithfulness` 28/29 (+2 paired; 3W/1L), `correctness`
    7/29 vs reference 6/29 (+1 absolute; paired 5W/4L, +1), evidence share 17/29 (58.6%), latency 180 s (ref screening
    time, report-only). Reference unchanged.
  - Reading rule: (1–2) correctness gain +1 < +2 -> retrieval candidates CX2–CX5 drop to at most two (owner picks in
    Step 7); (3) 22/29 fields still wrong with gold chunk in their own section (extraction errors recorded for block
    report); (4) 0 chunk-boundary misses (3 quotes spanned 2 same-page chunks and were swapped) -> backlog #32 stays out.
- Block C Step 3 (evidence fix `CF`, row `CF` in `docs/experiments_2b.md`):
  - Implemented per-field `ExtractedField` schema (`src/pipeline/extraction/schemas.py`), `[Bn p.k]` block labels and
    agent-written `v2` evidence prompt (`src/llm/prompts/extraction.py`), `has_evidence` matcher
    (`src/pipeline/extraction/evidence.py`), `evidence` state output (`src/pipeline/extraction/node.py`), adapter/record/
    scoring updates (`v1_status` deleted; `extraction.evidence` share reported), UI page display (`src/ui/app.py`), and
    tests + regenerated `golden_run.json` (commit `c071bef`).
  - Owner decision 2026-12-01: latency is report-only in Block C with no reject rule; latency optimisation and goal CG6
    move to Block D (`docs/decisions.md`, `docs/designs/phase2b.md`, `docs/plan_v2.md`, `eval/harness/compare.py`).
  - Cluster run `20261201T070129-phase1-c071bef`, judged by `gpt-oss-20b-ctx16k` (0 format failures), re-scored and
    compared with `FIX=1`: **accept fix** (`extraction_found` 28/29 +3, `faithfulness` 25/28 +2, `correctness` 6/28 -1,
    `prompt_recall` 10/29 +0, evidence share 21/28 = 75.0%, latency 200 s vs 174.48 s report-only). Updated
    `eval/reference.json` to `20261201T070129-phase1-c071bef`.

## Next step

- Implement **Step R3** (`docs/designs/phase2b.md`, Part 3 Addendum CR4): add `gpt-oss:20b-ctx32k` + 32k extractor entries to `eval/ollama/models.txt`, wire `--judge`/`--no-select` (`judge.py`, `scoring.py`, `score.py`, `compare.py`, `Makefile`) and `--target complete` (`compare.py`), calibrate `gpt-oss:20b-ctx32k` (`NO_SELECT=1`), run zero-thinking smoke check + `ollama ps` 100%-GPU check, record pre-registered reading rules in `docs/decisions.md`, and run `D-E`, `D-F1`, `D-F2` (`--correctness-only` first, then 32k faithfulness on top 1–2 candidates).
- The owner runs `make eval-sync` to back up the frozen screening-set gold include PDFs/pages, retrieval-only runs (`20261202T173536-phase1-98dd4f4`, `20261203T073053-phase1-825cbf0`), and earlier diagnostic outputs in `EVAL_DATA_DIR`.

## Open decisions

- None open for Block C's redesign. The Sonnet confirmation sends chunks off the machine; the owner approves it when it runs. Optional: label `calibration_v2` (backlog #48).

## Blockers

- None.
