# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-30 · state as of commit `3e85db6` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** C — Paper reading (runs before Block B; decision 2026-11-29). Brainstorm done, design drafted, review next. Block A is closed.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block C brainstorm (agent review) and design draft. Causes confirmed on the reference run: the gold quote is in the
  extraction prompt for 10 of 29 fields (6/29 in the field's own top 5); 21 of 23 misses rank below 10th; 11 of 23 are
  on pages 1–2; 182 of 406 chunks exceed MiniLM's 256 tokens but only 1 gold quote starts in a cut tail; correct 5 of 9
  with the passage in the prompt, 2 of 16 without. Brief `docs/reviews/2b_block_c_concepts_brief.md` (7 Goldfish
  lenses); design `docs/designs/phase2b.md` Part 3 (draft `docs/reviews/2b_block_c_design_draft.md`); S1 amendments a
  to i; 21 decision rows; plan Block C rewritten (goal: `prompt_recall` above 10/29, correctness above 7/25); backlog
  #52 to #55 added, #32 and #33 updated.

## Next step

- Block C design review: `/egm:egm-review docs/designs/phase2b.md` (Part 3), all review stages (plan, Block C), questions
  batched in one list. Then implementation Step 1 (doc amendments, already drafted) and Step 2 (scaffolding).
- The owner runs `make eval-sync` (new calibration folders, judgments, the data-folder labels).

## Open decisions

- None open for Block C's design. The Sonnet confirmation sends chunks off the machine; the owner approves it when it
  runs. Optional: label `calibration_v2` for an independent check (backlog #48).

## Blockers

- None.
