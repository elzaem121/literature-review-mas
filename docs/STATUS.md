# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-28 · state as of commit `8659197` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** A — Setup and judges. Goal: the full baseline is measured.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block A design Step 1 (doc amendments), as listed in `docs/designs/phase2b.md`:
  - `plan_v2.md`: judges are eval-only (not a `get_llm` role); the family rule; the decision rule replaces "kept only
    if its metric improves" and the paired model-selection rule (Block A and D, rules, exit); the latency budget rule
    (1.2 × slowest of 3, one retry, harness-formula check in Block C); the pod-restart and shared-GPU risk rows.
  - `architecture.md`, `eval.md`, `experiments_2b.md`, `AGENTS.md`: amended. Items of `architecture.md` and `AGENTS.md`
    that describe code not built yet are marked *(Block A)* and lose the mark in the commit that builds them.
  - `decisions.md`: nine rows for the drafting decisions.
- No code changed.

## Next step

- Design Step 2 (A1, context length fix): `src/llm/settings.py`, `src/llm/ollama.py` (moved from
  `eval/harness/ollama_check.py`), the run-start check, the prompt guard, provenance fields, `eval/ollama/models.txt`,
  `make ollama-models`. Ticks the "Pipeline context length" box in `docs/plan_v2.md`.

## Open decisions

- Q7 in the design: the judge call unit (per value or per paper) if the judge falls back to Groq or the Claude CLI.
  Decided only if that fallback is reached.

## Blockers

- None. The faithfulness judge needs about 30 owner calibration labels (at least 8 unfaithful, at least 5 hard)
  before its scores are trusted.
