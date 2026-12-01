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
| CD1 | 2026-12-01 | C | Oracle diagnostic (Step 4): `ADAPTER=oracle` injects each missing gold chunk (or 2 consecutive same-page chunks) into rank 5 of its field section (`20261201T075035-oracle-1f23efa`) | diagnostic, not compared | corr 6/29 (6/28 judged), faith 25/28, found 28/29, prompt_recall 10/29, evidence 21/28 (75.0%) | corr 7/29 (+1 abs; paired 5W/4L, +1), faith 28/29 (paired 3W/1L, +2), found 29/29 (+1), prompt_recall 29/29 (+19), evidence 17/29 (58.6%) | 0 boundary misses (3 quotes spanned 2 same-page chunks, all swapped); 22/29 wrong with gold chunk present; screening 0/0, 0 failed calls, 0 judge format failures; latency 180 s (ref screening time, report-only) | diagnostic, not compared (ref unchanged; gain +1 < +2 -> CX2–CX5 drop to at most 2, owner picks; 0 boundary misses -> #32 stays out) | `1f23efa` |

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

### CD1 — `20261201T075035-oracle-1f23efa` vs reference `20261201T070129-phase1-c071bef` (diagnostic, not compared)

Diagnostic run; verdict is not used and `eval/reference.json` does not move. Paired table shown for information beside the absolute counts (`docs/decisions.md`, 2026-12-01):

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `search_precision` | not measured | | | not measured until Block B |
| `retrieval_recall` (report only) | 0 | 0 | +0 | no |
| `prompt_recall` | 19 | 0 | +19 | no |
| `extraction_found` | 1 | 0 | +1 | no |
| `faithfulness` | 3 | 1 | +2 | no |
| `correctness` | 5 | 4 | +1 | no |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | pass | 0 gold includes newly missed (0 allowed) |
| failed-calls gate | pass | candidate 0, reference 0 |
| latency gate | report only | candidate 180 s, budget 174 s (ref screening time) |

Reading-rule outcome:
- **Correctness headroom:** 7/29 oracle vs 6/29 reference = **+1** absolute (paired 5 wins, 4 losses, net +1). Because +1 < +2, retrieval candidates CX2–CX5 drop to at most two, which the owner picks after CD2 and CD3.
- **Boundary misses:** 0/29 (0 page-crossing misses; 3 quotes spanned two consecutive 1,200-char chunks on one page — `W4405090304:dataset`, `W4405090304:task`, `W4414975314:method` — and all 3 were swapped as 2 chunks). Token chunking with overlap (backlog #32) stays out.
- **Extraction errors with gold chunk present (22/29):** 15/22 cited a non-gold block (mostly rank 1–2 or another section instead of the injected rank-5 gold chunk), 4/22 cited the gold chunk but over-summarized or picked another sentence, and 3/22 (`W4393202030:main_findings`, `W4393202030:limitations`, `W7162423762:dataset`) matched or included the gold value/quote while the uncalibrated correctness judge penalized extra context not in the one-sentence gold quote. 21/22 wrong fields were still judged faithful (`supported`).
