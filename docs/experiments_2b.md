# Phase 2b experiments

One row per experiment (`docs/plan_v2.md`, Phase 2b rules): one change, measured on the cluster and compared with the
reference run named in `eval/reference.json` (it starts as the cluster baseline `20261127T160606-phase1-e7f7169`). A
change is kept under the decision rule in [phase2b.md](designs/phase2b.md) S1. A kept row carries the `eval-compare`
block and a comparison against the frozen baseline, for information.

| ID | Date | Block | Change | Metric | Before | After | Other metrics | Decision | Commit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | 2026-11-28 | A | #38: derived 16k model as default; fix, no metric | none (fix) | n/a | n/a | cluster checks: no truncation at 8,860 tokens; guard raises on a 20k-token prompt | fix, no metric | see git log |
