# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-12-01 · state as of commit `8e56dd0` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** C — Paper reading (runs before Block B; decision 2026-11-29). Scaffolding (`CS`), Evidence fix (`CF`), Oracle diagnostic (`CD1`), extra diagnostics `D-A` and `D-B`, tolerant `quote_in_chunks` alignment, correctness judge `v3` fix + re-judging, and correctness judge `v3` blind audit done. Step 5 (`CD2`) not started. Block A is closed.
- **Reference run:** `eval/results/20261201T070129-phase1-c071bef.json` (CF, accepted 2026-12-01; unchanged; frozen cluster baseline remains `eval/results/20261127T160606-phase1-e7f7169.json`).

## Last finished step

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

- Review the CD1 vs D-B error analysis before deciding the next Block C step (CD2/CD3 or prompt/model follow-up).
- The owner runs `make eval-sync` to back up the diagnostic outputs and judgments in `EVAL_DATA_DIR`.

## Open decisions

- None open for Block C's design. The Sonnet confirmation sends chunks off the machine; the owner approves it when it
  runs. Optional: label `calibration_v2` (backlog #48).

## Blockers

- None.
