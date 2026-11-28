# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-28 · state as of commit `426bc0d` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** A — Setup and judges. Goal: the full baseline is measured.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block A design Step 4 (A3, latency and noise), in the commit after `426bc0d`:
  - Two more cluster runs after a warm-up call: `20261128T210403-phase1-426bc0d` and `20261128T214017-phase1-426bc0d`
    (both `complete`, scored with `make eval-score`). A first attempt at the second run failed on a dropped
    port-forward and wrote no results file; it was re-run, not counted.
  - Model identity is the same in both (`dae161e27b0e+b3273d3b96d4`, Ollama 0.40.14). The baseline file records no
    identity, so `eval-compare` against it warns.
  - `eval/reference.json` now holds `latency_budget_s` = 174.48 (1.2 × 145.4 s, the slowest of 145.4, 135.1 and
    123.2 s) and `latency_runs`.
  - Noise: on all three pairs every metric has 0 wins and 0 losses, every gate passes, and screening flips are 0.
    The tripwire is not tripped, so no `decisions.md` row. Numbers are in `eval/reports/2b_block_a.md` (created; the
    later steps add their sections).
  - Ticked the plan box; updated the budget in `docs/plan_v2.md` section 11. Not an experiment, so no
    `experiments_2b.md` row. Tests were not changed (no code change).

## Next step

- Design Step 5 (A4, judge build, selection and calibration): pull the judges on the cluster (check free GPU memory
  first), build the judge under `eval/`, make the calibration sets, and get the owner's labels. The owner labels about
  30 values; this step stops there until the labels exist. Needs the cluster port-forward.
- The owner runs `make eval-sync` for the two new runs' outputs (not run by the agent).

## Open decisions

- Q7 in the design: the judge call unit (per value or per paper) if the judge falls back to Groq or the Claude CLI.
  Decided only if that fallback is reached.

## Blockers

- None. The faithfulness judge needs about 30 owner calibration labels (at least 8 unfaithful, at least 5 hard)
  before its scores are trusted.
