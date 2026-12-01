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
| D-A | 2026-12-01 | C | Rank-1 oracle diagnostic (extra, eval-only): `ADAPTER=oracle-r1` places every gold chunk (or 2 consecutive same-page chunks) at rank 1 of its field section (`20261201T082026-oracle-r1-b4bb62e`) | diagnostic, not compared | ref: corr 6/29, faith 25/28; CD1: corr 7/29, faith 28/29 | corr 9/29 (+3 abs / +2 paired vs ref; +2 abs / +2 paired vs CD1), faith 26/29 (+0 paired vs ref; -2 paired vs CD1, 3 `quote_not_in_context`), found 29/29, prompt_recall 29/29, evidence 17/29 (58.6%) | gold chunk cited 19/29 (vs 10/29 in CD1); screening 0/0, 0 failed calls, 0 judge format failures; latency 195 s (ref screening time, report-only) | diagnostic, not compared (ref unchanged; D-A − CD1 = +2 < +3 bar -> position helps modestly, 20/29 still wrong at rank 1) | `b4bb62e` (dirty) |
| D-B | 2026-12-01 | C | 14B non-coder Qwen oracle diagnostic (extra, eval-only): `ADAPTER=oracle-nothink`, `EXTRACTION_MODEL=qwen3:14b-ctx16k` (thinking off via `reasoning_effort="none"`, 20 GB / 100% GPU), rank-5 CD1 context (`20261201T084937-oracle-nothink-b4bb62e`) | diagnostic, not compared | ref: corr 6/29, faith 25/28; CD1: corr 7/29, faith 28/29 | corr 7/29 (7/26 judged; +1 abs / +2 paired vs ref; +0 abs / +0 paired vs CD1), faith 21/26 (-2 paired vs ref; -4 paired vs CD1; 4 of 5 unfaithful are `quote_not_in_context` flags), found 26/29 (-2 vs ref, -3 vs CD1), prompt_recall 29/29, evidence 20/26 (76.9%) | gold chunk cited 17/26 (vs 10/29 in CD1); screening 0/0, 0 failed calls, 0 judge format failures; latency 293 s (ref screening time, report-only) | diagnostic, not compared (ref unchanged; D-B − CD1 = +0 < +4 bar; inspection reveals severe uncalibrated correctness-judge strictness against 1-sentence `gold_quote` on 6–8 accurate/richer 14B answers) | `b4bb62e` (dirty) |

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

### D-A — `20261201T082026-oracle-r1-b4bb62e` vs reference and CD1 (diagnostic, not compared)

Diagnostic run (`ADAPTER=oracle-r1`, gold chunk placed at rank 1 of each field section, `qwen2.5-coder:7b-ctx16k`); verdict is not used and `eval/reference.json` does not move.

Against reference `20261201T070129-phase1-c071bef`:

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `prompt_recall` | 19 | 0 | +19 | no |
| `extraction_found` | 1 | 0 | +1 | no |
| `faithfulness` | 2 | 2 | +0 | no |
| `correctness` | 5 | 3 | +2 | no |

Against CD1 `20261201T075035-oracle-1f23efa`:

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 0 | 0 | +0 | no |
| `faithfulness` | 1 | 3 | -2 | yes |
| `correctness` | 2 | 0 | +2 | no |

Reading-rule outcome (`docs/decisions.md`, 2026-12-01): absolute correctness 9/29 (`+3` vs ref 6/29, `+2` vs CD1 7/29; `< +3` bar). Placing the gold chunk at rank 1 lifted gold-chunk citation from 10/29 to 19/29 and gave a clean 2W/0L correctness gain over CD1, but 20/29 fields remain wrong. All 3 unfaithful items in D-A (`26/29`) were judged `supported` and flipped only by `quote_not_in_context`.

### D-B — `20261201T084937-oracle-nothink-b4bb62e` vs reference and CD1 (diagnostic, not compared)

Diagnostic run (`ADAPTER=oracle-nothink`, `EXTRACTION_MODEL=qwen3:14b-ctx16k` with `reasoning_effort="none"`, rank-5 CD1 oracle context, screening unchanged on `qwen2.5-coder:7b-ctx16k`); verdict is not used and `eval/reference.json` does not move.

Against reference `20261201T070129-phase1-c071bef`:

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `prompt_recall` | 19 | 0 | +19 | no |
| `extraction_found` | 0 | 2 | -2 | yes |
| `faithfulness` | 2 | 4 | -2 | yes |
| `correctness` | 5 | 3 | +2 | no |

Against CD1 `20261201T075035-oracle-1f23efa`:

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 0 | 3 | -3 | yes |
| `faithfulness` | 0 | 4 | -4 | yes |
| `correctness` | 4 | 4 | +0 | no |

Reading-rule outcome (`docs/decisions.md`, 2026-12-01): absolute correctness 7/29 (7/26 judged; `+1` vs ref, `+0` vs CD1; `< +4` bar); faithfulness 21/26 (`-2` paired vs ref, `-4` paired vs CD1). Per-field inspection reveals that `qwen3:14b-ctx16k` actually cited the rank-5 gold chunk on 17/26 found fields (vs 10/29 in CD1) and achieved 76.9% verified evidence (vs 58.6% in CD1), but (a) the uncalibrated correctness judge penalized 6–8 accurate or fuller 14B answers for adding true paper details beyond the 1-sentence `gold_quote` or paraphrasing (`W4414975314:task/main_findings`, `W4416729275:method/dataset/main_findings/limitations`, `W7162423762:method/limitations`), (b) 4 of 5 faithfulness losses were `supported` verdicts flipped only by `quote_not_in_context` (only 1 of 26 was judged `partial`), and (c) 2 of 3 `not_found` drops were on protocol paper `W4393202030` (`dataset`, `main_findings`).

### Correctness judge `v3` re-judging (2026-12-01; no extraction re-runs, reference unchanged)

Re-judged Ref, CD1, D-A, and D-B with correctness prompt `v3` (`gold_value` primary, `gold_quote` and field description as context; `correctness` = `yes` + `partial`, `complete` = `yes` only; `docs/decisions.md` 2026-12-01). Faithfulness judgments were served 100% from cache and did not change; 0 format failures; all 10 owner validation checks passed.

| Run | Run ID | v1 `correctness` (`yes+partial` / old `yes`) | v1 `complete` (`yes`) | v3 `correctness` (`yes+partial`) | v3 `complete` (`yes`) | v3 paired vs Ref (`correctness` / `complete`) |
| --- | --- | --- | --- | --- | --- | --- |
| Reference (CF) | `20261201T070129-phase1-c071bef` | 10/28 (old 6/28) | 6/28 | 16/28 (57.1%) | 3/28 (10.7%) | — |
| CD1 (oracle rank-5, 7B) | `20261201T075035-oracle-1f23efa` | 11/29 (old 7/29) | 7/29 | 18/29 (62.1%) | 3/29 (10.3%) | +1 (6W/5L) / -1 (1W/2L) |
| D-A (oracle rank-1, 7B) | `20261201T082026-oracle-r1-b4bb62e` | 12/29 (old 9/29) | 9/29 | 21/29 (72.4%) | 2/29 (6.9%) | +4 (6W/2L) / -1 (1W/2L) |
| D-B (oracle rank-5, 14B) | `20261201T084937-oracle-nothink-b4bb62e` | 14/26 (old 7/26) | 7/26 | 19/26 (73.1%) | 5/26 (19.2%) | +4 (6W/2L) / +2 (3W/1L) |

Paired against CD1 under `v3`: D-A `correctness` +3 (4W/1L), `complete` -1 (1W/2L); D-B `correctness` +3 (5W/2L), `complete` +3 (4W/1L).
