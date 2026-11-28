# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-28 · state as of commit `6e52276` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** A — Setup and judges. Goal: the full baseline is measured.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block A design reviewed from fresh contexts (`/egm:egm-review`, consolidated mode, all five stages). Reports in
  `docs/reviews/2b_block_a_*_report.md`; the summary with 30 action items is
  `docs/reviews/2b_block_a_consolidated_review_report.md`.
- All 30 action items applied to `docs/designs/phase2b.md` (status: reviewed and revised, ready for implementation).
  The main fixes:
  - the prompt guard now reads each attempt's own token counts, because Instructor sums them across retries, and a
    guard error is recorded as a failed call instead of crashing the eval;
  - calibration runs one judge at a time, with defined file formats;
  - the verdicts (`keep`, `reject`, `no change`) and guards are defined;
  - model identity is the base digest plus the Modelfile, so a pod restart keeps it;
  - the A3 noise tripwire is added, along with a Risks section and rewritten rejection reasons.
- Deferred and cut items are kept as the review triaged them. No 2026-11-28 decision was reopened.
  `docs/decisions.md` has a row for the review resolution.
- `AGENTS.md`: EGM defaults for Blocks B to D (questions in one list; one consolidated design review without the
  zoom-out stages; keep the design short), with a decision row.

## Next step

- Design Step 1 (doc amendments): edit `plan_v2.md`, `architecture.md`, `eval.md`, `experiments_2b.md` and
  `AGENTS.md` as listed, and record the drafting decisions in `docs/decisions.md`. Then start A1 (Step 2).

## Open decisions

- Q7 in the design: the judge call unit (per value or per paper) if the judge falls back to Groq or the Claude CLI.
  Decided only if that fallback is reached.

## Blockers

- None. The faithfulness judge needs about 30 owner calibration labels (at least 8 unfaithful, at least 5 hard)
  before its scores are trusted.
