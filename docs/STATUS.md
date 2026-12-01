# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-12-01 · state as of commit `1f23efa` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** C — Paper reading (runs before Block B; decision 2026-11-29). Scaffolding (`CS`), Evidence fix (`CF`), and Oracle diagnostic (`CD1`) done; Step 5 (Full paper where it fits `CD2`) next. Block A is closed.
- **Reference run:** `eval/results/20261201T070129-phase1-c071bef.json` (CF, accepted 2026-12-01; unchanged by CD1; frozen cluster baseline remains `eval/results/20261127T160606-phase1-e7f7169.json`).

## Last finished step

- Block C Step 4 (Oracle diagnostic `CD1`, row `CD1` in `docs/experiments_2b.md`):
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

- Block C Step 5 (Full paper where it fits `CD2`): 32k extraction and judge models after GPU-memory check, `v2-full`
  template, `CONTEXT_FULL_PAPER` builder mode, 32k judge calibration (`NO_SELECT=1`), cluster run, judge and reading
  rule (`docs/designs/phase2b.md` Part 3, Step 5).
- The owner runs `make eval-sync` to back up `20261201T075035-oracle-1f23efa` and earlier unsynced outputs/judgments.

## Open decisions

- None open for Block C's design. The Sonnet confirmation sends chunks off the machine; the owner approves it when it
  runs. Optional: label `calibration_v2` (backlog #48).

## Blockers

- None.
