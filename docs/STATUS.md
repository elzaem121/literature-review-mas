# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-28 · state as of commit `5345ab2` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** A — Setup and judges. Goal: the full baseline is measured.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block A design Step 3 (A2, decision rule code), in the commit after `5345ab2`:
  - `eval/harness/compare.py` (S1: wins, losses, the three gates, the verdict, the identity and Ollama-version warning,
    `render`, `main`); `eval/reference.json` (the cluster baseline); `make eval-compare`; `scoring.py` now exports
    `load_screening_run` and `model_decision`; `tests/unit/eval/test_compare.py` (40 tests). `make test` (479) passes;
    ruff is clean.
  - Check on the saved baseline: `make eval-compare CAND=20261127T160606-phase1-e7f7169 TARGET=extraction_found` gives
    `no change` with every gate passing (no budget yet; the run's latency estimate is 145 s).
  - Ticked: the plan box; backlog #41 is Done. Not an experiment, so no `experiments_2b.md` row. One small decision
    row in `decisions.md` (judge format failures are skipped; an unrecorded Ollama version warns).
  - Faithfulness and correctness are read from `judgments/<judge_id>/` in the shape the design gives for Step 5; they
    show "not measured" until the judge exists.

## Next step

- Design Step 4 (A3, latency and noise): after one warm-up call, two more `make eval-run` runs on the cluster and
  `make eval-score` on each; check their `model_identities` against the baseline's; write `latency_budget_s` and
  `latency_runs` to `eval/reference.json`; run `make eval-compare` on the three pairs and check the noise tripwire.
  Needs the cluster port-forward.

## Open decisions

- Q7 in the design: the judge call unit (per value or per paper) if the judge falls back to Groq or the Claude CLI.
  Decided only if that fallback is reached.

## Blockers

- None. The faithfulness judge needs about 30 owner calibration labels (at least 8 unfaithful, at least 5 hard)
  before its scores are trusted.
