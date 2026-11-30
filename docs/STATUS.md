# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-30 · state as of commit `8440325` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** C — Paper reading (runs before Block B; decision 2026-11-29). Design reviewed and revised; implementation next. Block A is closed.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block C design review (`/egm:egm-review`, all five stages, consolidated): reports in `docs/reviews/2b_block_c_*`
  (zoom-out, comprehension, critic, intermediate zoom-out, implementation readiness, consolidated). Main findings:
  CX7 could never be kept on its target (S1 faithfulness drops the values enforcement removes), the 16k judge could
  not judge full-paper contexts, and the block had grown past its purpose (about 13–15 cluster runs).
- The owner answered yes to all ten review decisions; applied in `docs/designs/phase2b.md` Part 3, S1 notes,
  `docs/plan_v2.md` (section 7.1; Blocks B, C, D), 11 `docs/decisions.md` rows, backlog #49 and #56–#58:
  `extractions` table and store node → Block B; parallel extraction → Block D; CX7 offline; full paper as a builder
  setting; order scaffolding, CF, oracle, full paper, placebo, candidates, CX7; correctness a guard in Block C with
  owner review of flipped fields; `keep_threshold` only for LLM-judged targets plus a guard tripwire; 32k judge
  selected if CX6 is queued; query cache and adapter rename cut. Owner-written parts: the CF evidence prompt and the
  CX3 questions.
- Stage 9 re-run on the rewritten plan: no Blockers; its Majors and nits applied without a further re-audit
  (`docs/reviews/2b_block_c_implementation_readiness_rerun_report.md`). Part 3 grew to about 660 lines (from 596).

## Next step

- Block C implementation Steps 2a and 2b (scaffolding, one commit): context builder in `src`, `context.json`,
  `prompt_recall`, retrieval-only runs, the S1 amendments in `eval-compare`; exit on CG1's four checks.
- The owner runs `make eval-sync` (new calibration folders, judgments, the data-folder labels).

## Open decisions

- None open for Block C's design. Optional: trim Part 3 before implementation (it grew in review). The Sonnet
  confirmation sends chunks off the machine; the owner approves it when it runs. Optional: label `calibration_v2`
  (backlog #48).

## Blockers

- None.
