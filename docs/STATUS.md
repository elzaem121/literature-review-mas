# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-12-01 · state as of commit `c071bef` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** C — Paper reading (runs before Block B; decision 2026-11-29). Scaffolding (`CS`) and Evidence fix (`CF`) done; Step 4 (Oracle diagnostic `CD1`) next. Block A is closed.
- **Reference run:** `eval/results/20261201T070129-phase1-c071bef.json` (CF, accepted 2026-12-01; frozen cluster baseline remains `eval/results/20261127T160606-phase1-e7f7169.json`).

## Last finished step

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

- Block C Step 4 (Oracle diagnostic `CD1`): add reading rule row to `docs/decisions.md`, build `eval/harness/adapters/oracle.py`
  and tests, run on cluster, judge, and record row `CD1` in `docs/experiments_2b.md`.
- The owner runs `make eval-sync` to back up `20261201T070129-phase1-c071bef` outputs and judgments (plus earlier
  unsynced files).

## Open decisions

- None open for Block C's design. The Sonnet confirmation sends chunks off the machine; the owner approves it when it
  runs. Optional: label `calibration_v2` (backlog #48).

## Blockers

- None.
