# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-29 · state as of commit `46b99d5` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** A — Setup and judges. Goal: the full baseline is measured.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block A design Step 5 (A4), calibration done: the owner labelled the 30 items (decision row in `decisions.md`); both
  cluster judges were scored and **both failed** the gate (gpt-oss 19/30 agree, 11/12 caught, 8/9 hard; phi4 18/30,
  10/12, 7/9). No format failures, so no prompt revision is allowed. No `eval/judge.json`. Numbers, 2×2 tables and the
  gpt-oss reasoning-effort setup: `eval/reports/2b_block_a.md`.
  - `gpt-oss` now runs with `reasoning_effort=low` and `max_tokens=2048` (default effort looped for 8.8k tokens).
  - Step 6 (A5, block close) is not started: it needs a calibrated judge.

## Next step

- **Owner decision (Q7 and the judge order):** the S3 order continues with Groq, then the Claude CLI (faithfulness only).
  Both send eval chunks off the machine, and S3 asks the owner to re-decide the call unit (per value or per paper)
  first. Options: (a) go to Groq (check its free limits live first); (b) go straight to the Claude CLI on the owner's
  subscription; (c) stop at "no judge passes": Block A closes with faithfulness unreported (S3, Verification Plan).
- Then build that client, calibrate it on the same labels, and run design Step 6 (A5 and block close).
- The owner runs `make eval-sync` for the calibration folder (not run by the agent).

## Open decisions

- Q7 in the design: the judge call unit (per value or per paper) for Groq or the Claude CLI. The fallback is reached
  now: both cluster judges failed.

## Blockers

- No calibrated faithfulness judge (G5, G6 open) until the owner decides how to continue past the cluster judges.
