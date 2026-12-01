# Phase 2b experiments

One row per experiment (`docs/plan_v2.md`, Phase 2b rules): one change, measured on the cluster and compared with the
reference run named in `eval/reference.json` (it starts as the cluster baseline `20261127T160606-phase1-e7f7169`). A
change is kept under the decision rule in [phase2b.md](designs/phase2b.md) S1. A kept row carries the `eval-compare`
block and a comparison against the frozen baseline, for information.

| ID | Date | Block | Change | Metric | Before | After | Other metrics | Decision | Commit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | 2026-11-28 | A | #38: derived 16k model as default; fix, no metric | none (fix) | n/a | n/a | cluster checks: no truncation at 8,860 tokens; guard raises on a 20k-token prompt | fix, no metric | see git log |
| CS | 2026-11-30 | C | Scaffolding (Steps 2a, 2b): context builder in `src`, `context.json`, `prompt_recall`, retrieval-only runs, S1 amendments a–i | none (fix) | n/a | n/a | CG1: `prompt_recall` 10/29 on reference, no other number changed, 0 new judge calls, retrieval-only run `20261130T214540-phase1-9c1f754` equal blocks 6/6 and +0 tokens on all 6 papers | fix, no metric | see git log |
| CF | 2026-12-01 | C | Evidence fix (Step 3): per-field schema (`status`, `value`, `block_id`, `quote`), `[Bn p.k]` block labels, agent-written `v2` evidence prompt, `has_evidence` matcher, adapter/scoring/UI updates (`20261201T070129-phase1-c071bef`) | none (`FIX=1`) | faith 20/25, corr 7/25, found 25/29, prompt_recall 10/29, evidence n/a | faith 25/28 (+2), corr 6/28 (-1), found 28/29 (+3), prompt_recall 10/29 (+0), evidence 21/28 (75.0%) | screening 0/0, 0 failed calls, 0 judge format failures; latency 200 s vs 174.48 s budget (ref screening time, report-only in Block C, decision 2026-12-01) | accept fix (new reference) | `c071bef` |

## Comparison blocks

### CF — `20261201T070129-phase1-c071bef` vs reference / frozen baseline `20261127T160606-phase1-e7f7169`

**eval-compare** candidate `20261201T070129-phase1-c071bef` against reference `20261127T160606-phase1-e7f7169`

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `search_precision` | not measured | | | not measured until Block B |
| `retrieval_recall` (report only) | 0 | 0 | +0 | no |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 3 | 0 | +3 | no |
| `faithfulness` | 4 | 2 | +2 | no |
| `correctness` | 3 | 4 | -1 | no |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | pass | 0 gold includes newly missed (0 allowed) |
| failed-calls gate | pass | candidate 0, reference 0 |
| latency gate | report only | candidate 200 s, budget 174 s (ref screening time) |

Verdict: **accept fix** (fix)

Warning: runs differ in Ollama version unrecorded vs 0.40.14
