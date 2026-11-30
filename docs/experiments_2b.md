# Phase 2b experiments

One row per experiment (`docs/plan_v2.md`, Phase 2b rules): one change, measured on the cluster and compared with the
reference run named in `eval/reference.json` (it starts as the cluster baseline `20261127T160606-phase1-e7f7169`). A
change is kept under the decision rule in [phase2b.md](designs/phase2b.md) S1. A kept row carries the `eval-compare`
block and a comparison against the frozen baseline, for information.

| ID | Date | Block | Change | Metric | Before | After | Other metrics | Decision | Commit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | 2026-11-28 | A | #38: derived 16k model as default; fix, no metric | none (fix) | n/a | n/a | cluster checks: no truncation at 8,860 tokens; guard raises on a 20k-token prompt | fix, no metric | see git log |
| CS | 2026-11-30 | C | Scaffolding (Steps 2a, 2b): context builder in `src`, `context.json`, `prompt_recall`, retrieval-only runs, S1 amendments a–i | none (fix) | n/a | n/a | CG1: `prompt_recall` 10/29 on reference, no other number changed, 0 new judge calls, retrieval-only run `20261130T214540-phase1-9c1f754` equal blocks 6/6 and +0 tokens on all 6 papers | fix, no metric | see git log |
