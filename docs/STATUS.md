# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-29 · state as of commit `8b88c65` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** A — Setup and judges. Goal: the full baseline is measured.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block A design Step 5 (A4, judge build), up to the owner's labels.
  - Judges on the cluster: `gpt-oss:20b-ctx16k` (14.5 GB loaded) and `phi4:14b-ctx16k` (22.1 GB) fit the 40 GB slice;
    both are in `eval/ollama/models.txt` with pinned base digests.
  - Code: `phase1-k2` adapter, `families.py`, `judge_prompts.py` (v1, SHA `83831886…`), `judge_clients.py`,
    `judge.py`, `calibration.py`, judgment sections in `scoring.py`, `make eval-judge` and `make eval-calibrate`,
    tests (`make test` 551 passed, ruff clean).
  - Calibration run `20261128T215416-phase1-k2-8b88c65` (complete, calibration-only) and the 30-item set in
    `<data>/labeling/calibration_v1/`. Details and deviations from the design text: `eval/reports/2b_block_a.md`.
  - Plan boxes for the judge and the baseline scoring stay unticked until a judge passes calibration.

## Next step

- **Owner:** label the 30 items (`eval/README.md`, "Judge calibration"), then run
  `python -m eval.harness.calibration status`. If it asks for a top-up, run `top-up N` and label the new rows.
- Then, with the cluster port-forward: `make eval-calibrate JUDGE=gpt-oss-20b-ctx16k`. On a fail, one prompt revision
  (format failures only) or the next judge (`phi4-14b-ctx16k`); on a pass, `REPEAT=1`, then design Step 6 (A5).
- The owner runs `make eval-sync` for the new run's outputs and the calibration folder (not run by the agent).

## Open decisions

- Q7 in the design: the judge call unit (per value or per paper) if the judge falls back to Groq or the Claude CLI.
  Decided only if that fallback is reached.

## Blockers

- The owner's calibration labels. The faithfulness judge needs about 30 labels (at least 8 unfaithful, at least 5 hard)
  before its scores are trusted.
