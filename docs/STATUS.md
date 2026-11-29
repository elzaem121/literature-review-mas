# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-29 · state as of commit `3e85db6` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** A is closed (all boxes ticked, G1 to G6 met, G5 with caveats). Next: Block C — Paper reading (runs before Block B; decision 2026-11-29).
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block A, Step 5 and Step 6 (A4, A5, close). The faithfulness judge is `gpt-oss-20b-ctx16k` with prompt v2: 27/30
  agree on `calibration_v1`, 14/16 unfaithful and 10/12 hard caught, 0 format failures, repeat difference 0 (owner
  decision, `docs/decisions.md`; `eval/judge.json`). Caveat: v1 is both development and test set; `calibration_v2` is
  built and unused.
- Baseline faithfulness 20/25 (80%) and correctness 7/25 (28%, uncalibrated), written into the baseline results file;
  finding F13. Report: `eval/reports/2b_block_a.md`.
- Drift check `docs/reviews/2b_block_a_drift_check.md` (one code defect and a dead function fixed, stale docs
  updated); explanation notes `docs/notes/phase2b_explanations.md`. `make test` 571 passed, ruff clean.
- The quote check accepts spans copied word for word; label i11 became `partial`; the Block C plan ends with one
  Claude Sonnet CLI confirmation of the faithfulness numbers.

## Next step

- Block C brainstorm: the agent review of the retrieval and extraction code against `eval/reports/2a_baseline.md`
  (`docs/plan_v2.md` Block C; full EGM cycle with all review stages, questions batched in one list, `AGENTS.md`).
  Needs the Block C design section in `docs/designs/phase2b.md` first.
- The owner runs `make eval-sync` (new calibration folders, judgments, the data-folder labels).

## Open decisions

- None for Block A. Q7 (the call unit for Groq or Claude CLI judges) is moot. The Block C Sonnet confirmation sends chunks
  off the machine; the owner approves it when it runs. Optional: label `calibration_v2` for an independent check
  (backlog #48).

## Blockers

- None.
