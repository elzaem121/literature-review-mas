# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-28 · state as of commit `1ac0d50` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** A — Setup and judges. Goal: the full baseline is measured.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block A design drafted (EGM draft) from the brief: `docs/designs/phase2b.md` (status Proposed), with the shared
  rules for all blocks (S1 decision rule, S2 latency budget, S3 judge contract) and Block A items A1 to A5. Working
  draft: `docs/reviews/2b_block_a_design_draft.md`.
- The owner settled the brief's open decisions while drafting: `num_ctx` check at run start and in the eval precheck,
  plus a raising per-call guard in `get_llm`; reference run in `eval/reference.json`; calibration from a top-k 2 run
  plus synthetic negatives (at least 5 hard ones); judges `gpt-oss:20b`, then `phi4:14b`, then Groq, then the Claude
  CLI (faithfulness only); barred judge families qwen, llama, gemma, mistral; one judge call per value.
- `plan_v2.md`: Block A design box ticked; the Groq lines (sections 5.1, 7, 12) now point to the design's judge order.

## Next step

- Review the design from a fresh context: `/egm:egm-review docs/designs/phase2b.md` (reports to `docs/reviews/`).
  After the review, record the drafting decisions in `docs/decisions.md` and apply the remaining doc amendments
  (design, "Detailed Implementation Plan", step 1), then start A1.

## Open decisions

- Q7 in the design: the judge call unit (per value or per paper) if the judge falls back to Groq or the Claude CLI.
  Decided only if that fallback is reached.

## Blockers

- None. The faithfulness judge needs about 30 owner calibration labels (at least 8 unfaithful, at least 5 hard)
  before its scores are trusted.
