# Phase 2b Block C — Stage 5, Initial Zoom Out

Target: `docs/designs/phase2b.md`, Part 3 (lines 1075–1670). Date: 2026-11-30. Reviewers: `egm-zoom-out` (zoom-out
standard), `egm-inventive-catalyst` (zoom-out standard). Reading list: `docs/plan_v2.md`, `docs/decisions.md`,
`docs/reviews/2b_block_c_concepts_brief.md`, `docs/reviews/2b_block_c_design_draft.md`, `eval/reports/2a_baseline.md`,
`docs/architecture.md`, `docs/findings.md`.

## Reviewer Status

| Reviewer | Status | Findings (B / M / N) |
| --- | --- | --- |
| `egm-zoom-out` | completed | 2 / 3 / 4 |
| `egm-inventive-catalyst` | completed | 0 / 5 / 2 (advisory lens; Major is its highest level) |

Both reviewers checked claims against the code (`eval/harness/compare.py`, `eval/harness/judge_clients.py`,
`eval/harness/adapters/phase1.py`, `src/pipeline/ingestion/retrieval.py`, and others).

---

## Zoom-out reviewer

**Verdict:** changes needed before approval. The goals follow from the problem and the order (measure, diagnose,
fix, experiment) is the right shape. One experiment cannot pass its own keep rule, the full-paper path has a judge
gap and makes the retrieval half unkeepable, and the block carries pipeline work no Block C measurement touches.

### 🔴 ZO-1: Evidence enforcement (CX7) can never be kept on its target metric
**Lines:** 1346, 1379–1385, 1628–1634, 1288 (amendment g), 1150–1152 (CG4)

S1 `faithfulness` compares only fields both runs report `found` (`compare.py:329`, `both_found`). The drop rule only
removes values; surviving values have the same judge cache key and the same verdict. So the mechanism adds 0
faithfulness wins, and "net ≥ 2" is unreachable through it. Correctness on surviving values is equally unchanged, so
amendment g guards nothing. The only source of wins is the owner's enforcement wording in the prompt (Step 9), which
re-rolls every value: a second change inside the experiment. CG4 (a faithful *share*, which the drop does raise) and
the S1 comparison measure different things.

**Recommendation (shortens the design):** run enforcement as an offline post-filter on the saved outputs of the CF
reference: no cluster run, no extra owner prompt, no amendment g. Decide it with `accept fix`: `extraction_found` is
the guard (under 6a, dropped faithful values are losses, dropped unfaithful ones are not); report the faithful share
(CG4) and evidence share (CG5) beside it. An enforcement prompt, if still wanted, is its own experiment or a backlog
item.

### 🔴 ZO-2: On the full-paper path the selected judge cannot judge
**Lines:** 1315–1316, 1345, 1576–1577, 1150–1160

The faithfulness judge reads every sent block (S3). Full-paper prompts run to about 23k tokens. The 16k judge's client
passes `PromptTruncatedError` straight through (`judge_clients.py:84-85`), which stops the judge step. So CX6's
faithfulness guard cannot be measured, and if CX6 is kept every later faithfulness number breaks (CF if later, CX7,
CG4, unseen papers, Sonnet). CD2 already calibrates the 32k judge and re-judges the reference with it.

**Recommendation:** one sentence: when CX6 enters the queue, the 32k judge becomes the selected judge in
`eval/judge.json` (it has passed the S3 gate and the reference is already judged by it); otherwise CX6 is dropped.

### 🟡 ZO-3: Full paper is built twice, and if it wins it rules out the retrieval candidates
**Lines:** 1309–1321, 1319 vs 1348–1349, 1345, 1285 (amendment d), 1427–1431, 1575, 1625–1626

- CD2 (`full_paper.py`, eval) and CX6 (full mode in `context.py`, src) do the same thing. Alternative B's reason
  ("make no sense in production") holds for oracle and placebo, not for full paper.
- Line 1319 says CX6 "enters the queue first"; line 1348 says "CX1 to CX6 in table order".
- If CX6 is kept, 5 of 6 papers stop using retrieval; under amendment d no retrieval candidate can then be kept.
  Line 1320 points at this without drawing the conclusion.
- Plan line 177 adopts full paper "only if it wins on latency and faithfulness"; amendment i makes correctness the
  target. Needs a plan edit or a decisions row.

**Recommendation:** build full mode once, as an off-by-default builder setting; run CD2 as that setting with a
"diagnostic, not compared" row; delete `full_paper.py`. State two branches at CD2: *qualifies* → CF, placebo, CX6,
CX7, CX1–CX5 not built; *does not qualify* → CF, placebo, screened retrieval candidates, CX7. Fix line 1348.

### 🟡 ZO-4: Correctness, the block's real target, is handled through scattered exceptions
**Lines:** 1146–1149, 1288 (g), 1290 (i), 1325–1327, 1345

Line 1148 says correctness is "not a metric an experiment is kept on", yet amendment i makes it CX6's target,
amendment g a CX7 guard, and the placebo threshold comes from correctness movement. Meanwhile `prompt_recall` rises by
construction when more text is sent. An uncalibrated judge decides several keeps through one-off flags while the
written rule says it decides none. "Above 7/25" is ambiguous once CF lets the model set its own status (count or
share?).

**Recommendation:** replace g and i with one Block C amendment: correctness is a guard in every Block C comparison,
no flags. Fix line 1148 to match; settle CX6's target with plan line 177. If the owner wants correctness as a real
target, the root fix is backlog #49 (about 20 owner labels); decision 55 defers it, so it is the owner's call.

### 🟡 ZO-5: Pipeline work no Block C measurement exercises
**Lines:** 1153–1155, 1369–1374, 1401–1406, 1590–1593, 1636–1640

- The `extractions` table (migration `0003`, `store_node`, `save_extractions`, graph change) is never run by an eval:
  the adapter calls `extract_from_retrieved_chunks` directly (`phase1.py:192`). CG5's evidence check is met by run
  outputs. Block B already plans a store node and a screenings table (plan line 266; plan line 74: one store node
  "writes screenings and extractions").
- Parallel extraction (C8) has no goal, no gate and no eval exposure, and is not about paper reading.

**Recommendation:** keep evidence in run outputs for CG5; move the table and store node to Block B (one migration,
one store node); move parallel extraction to Block D's end-to-end run or Phase 3. Both need a plan edit (owner).

### 🟢 ZO-6: Scaffolding pulls in candidate-specific and cosmetic changes
**Lines:** 1243–1246, 1260–1262, 1522, 1531, 1534–1535, 1545

- The `embed_documents`/`embed_queries` split and `embedding_query_prefix` exist only for CX5: move to CX5's step.
- The query-embedding cache is an unmeasured optimisation (five short MiniLM encodes), and it changes reference timing
  inside the step meant to reproduce the reference. Measure first or drop.
- The `phase1` → `pipeline` rename changes no behaviour but touches run IDs, Makefile, tests, calibration source
  names, docs. Keep the old names.

### 🟢 ZO-7: The offline retrieval screen runs only once
**Lines:** 1331–1335, 1606–1609

A kept CX1 removes exactly the misses later candidates would win, so Step 7's numbers go stale. Re-run the free
screen against the current reference before each retrieval candidate.

### 🟢 ZO-8: New paths where existing ones would do
**Lines:** 1389–1393, 1645, 1256–1258

- `eval/harness/unseen.py` adds a third run-and-judge path; prefer a paper-list option on `run_eval` plus
  `make eval-judge`.
- The backfill covers six runs, but only the reference and the two calibration sources (k2, k3) are read again.

### 🟢 ZO-9: Code-level detail in the plan; amendment ranges disagree
**Lines:** 1498–1650; 1508, 1513, 1542

- Signatures, helper names, flag names and test-case lists across about 150 lines; keep files and exit checks.
- Steps 1 and 2 say "amendments a to h"; C2 lists a to i.

---

## Inventive-catalyst reviewer

**Already resolved without compromise:** the offline `RETRIEVAL_ONLY` screen (1331–1336); the query cache
(1243–1246); `context.json` as the one record for metric, judge and enforcement (1252–1258); the `accept fix`
verdict (1287); "full paper when it fits" switching on length.

### 🟡 IC-1: CX6 first plus the two-paper rule shuts down every retrieval candidate; CX6's position is inconsistent
**Lines:** 1319–1321, 1348–1349, 1611, 1289 (d), 1132

If CX6 goes first and is kept, the 5 papers that fit reach full `prompt_recall` by construction; the one left is
likely the 59-page paper (5 fields). Amendment d then makes CX1–CX5 unkeepable, and the screen drops them all — on
the paper where retrieval is hardest and where production needs it most.

**Resolution (segmentation):** keep table order (CX1–CX5 in fields mode on all 6 papers, so the two-paper rule holds);
run CX6 last against the improved reference ("is the whole paper better than our best retrieval?"); take up the
brief's item 23: count tokens of the stored screening-set PDFs to learn how often production would fall back. Cut
the 1319–1321 wording. *Liabilities:* CX6 faces a stronger reference; cluster runs may go to retrieval candidates that
later serve only papers above 32k.

### 🟡 IC-2: CX7's target and its special guard cannot see what enforcement does
**Lines:** 1346, 1379–1385, 1288 (g), 1628–1634

Same mechanism as ZO-1: dropped values leave both the `faithfulness` and `correctness` populations
(`compare.py:314-330`), so a pure post-filter scores net 0 and always gets `no change`; any win comes from the
enforcement wording, a bundled second change.

**Resolution:** decide CX7 offline on the reference from stored judgments: keep when dropped-unfaithful minus
dropped-faithful ≥ 2, from at least 2 papers, and `extraction_found` not worse. Enforcement wording, if wanted, is a
separate prompt experiment. Cuts: the CX7 cluster run, amendment g, `--guard-correctness`. *Liabilities:* a new offline
verdict path in `compare.py`; production filter must match the eval matcher exactly (IC-7).

### 🟡 IC-3: The placebo threshold is applied to the one metric with no noise, not to the noisy guards
**Lines:** 1323–1327, 1289 (h), 1340–1344

`keep_threshold` raises the bar "for the target"; for CX1–CX5 the target is `prompt_recall`, computed from
`context.json` with zero noise. The LLM-derived guards (`faithfulness`, `extraction_found`) keep "worse" at 2, and the
placebo's reported flips change nothing. A harmless reorder that flips 2 faithfulness values would still reject a
good retrieval candidate.

**Resolution:** split metrics into deterministic (`prompt_recall`, gates) and LLM-derived. `keep_threshold` applies
only to LLM-derived targets (CX6, CX7 if it stays a run); the placebo's per-metric flips set "worse" for LLM-derived
guards. Narrows amendment h, adds no rule. *Liabilities:* looser guards on 29 fields; one placebo sample used in more
places.

### 🟡 IC-4: Context candidates are kept on a stand-in metric known before the run; the real target never guards them
**Lines:** 1146–1149, 1125–1127, 1331–1336, 1288, 1290, 1299–1307

For CX1, `prompt_recall` rises by construction and the offline screen knows its value before the run; the cluster run
only checks guards, and correctness is not one. CX1 can be kept while correctness drops by 3, and CG3 fails at block
end with no experiment to blame.

**Resolution:** (a) one rule in place of flags g and i: correctness is a guard whenever it is not the target.
(b) Use the oracle run as a lookup: in the offline screen, count only new prompt hits on fields the oracle answered
correctly ("useful `prompt_recall`"). One more number in the screen, no extra run. *Liabilities:* an uncalibrated judge
can block a keep; the oracle estimate is approximate.

### 🟡 IC-5: CD2 and CX6 are the same setup, built and run twice; after CF, CX6 has no full-paper template
**Lines:** 1309–1321, 1345, 1348–1352, 1567–1580, 1625–1626, 1316

CD2 is an eval adapter with a `v1-full` template; CX6 is a `src` setting doing the same thing (the parallel path
Alternative A was rejected for). CD2 runs before CF, in the old format, so CX6 must rerun in v2, and no v2 full-paper
template (block ids, quotes) is specified.

**Resolution:** order scaffolding, CD1, CF, CD3, then CD2 run as the CX6 setting in `src`; read it under the CD2 rule;
if it qualifies, compare the same run under S1. Cuts: `full_paper.py` and tests, `v1-full`, one 32k run and one judging
round. Optional: after CF, the 16k judge judges full-paper values on cited blocks plus neighbours, removing the 32k
judge, its calibration and memory check. *Liabilities:* reverses the owner's order decision (2026-11-30); CX6 code
written before it qualifies; the judge option changes S3 for every run after CF.

### 🟢 IC-6: The fallback paper can test whether the 32k model change has any effect
**Lines:** 1313–1315, 1350–1352, 1345

CX6 is really three changes (model, context, line-129 template). The fallback paper gets the reference's blocks and
template on the 32k model: compare its values word for word with the reference. Equal at temperature 0 → the model
change has no effect. Weak 5-field control.

### 🟢 IC-7: Evidence is defined three ways and checked by two matchers
**Lines:** 1154–1155 ("in the sent context"), 1376–1377 ("in the cited block"), 1381–1383 ("in the sent blocks")

Pick one definition (cited block, the stricter) for CG5, C5 and C6, and add a test that
`src/pipeline/extraction/evidence.py` agrees with `quote_in_chunks` on shared fixtures.

**Net length (IC):** findings 1, 2, 5 and 7 cut more than they add; 3 and 4 swap flags g and h's scope for one rule
each. Nothing goes to the backlog.
