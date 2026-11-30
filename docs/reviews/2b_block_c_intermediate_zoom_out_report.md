# Phase 2b Block C — Stage 8, Intermediate Zoom Out

Target: `docs/designs/phase2b.md`, Part 3 (lines 1075–1670). Date: 2026-11-30. Reviewer: `egm-zoom-out` (completed;
zoom-out standard). Inputs: the Stage 5, 6 and 7 reports; `plan_v2.md` sections 5.3, 6, 7, 10; `decisions.md` rows
32–69; concepts brief items 10–23; `backlog.md` #28, #32, #33, #49–#55. Code checked: `eval/harness/compare.py:326-333`,
`eval/harness/adapters/phase1.py:32,192`, `src/llm/prompts/extraction.py`,
`src/pipeline/screening/screening_agent.py:194-211`.

## Verdict

The order is right: measure, diagnose, fix the format, then experiment. The Stage 5–7 findings point at one root
cause: **Block C has grown past its purpose** (getting the right passage into the prompt and making values
checkable). Cluster work as designed: a scaffolding timing run, oracle, full paper with a 30-call 32k judge
calibration and a reference re-judge, 1–2 evidence-fix runs, placebo, 4–5 candidates, enforcement, unseen papers and
2 end-to-end API runs: **about 13–15 runs**, where decision row 48 asked for "about 4 experiments". Most requested
fixes can be paid for by cutting work that belongs to other blocks or that no measurement uses. **The recommended set
shrinks Part 3 by about 40–50 lines and removes about 4 cluster runs.**

---

## New whole-block findings

### 🟡 NF-1: The `extractions` table breaks two more plan data rules
**Lines:** 1358, 1369–1374; plan_v2 lines 116, 155, 157

- **Append-only:** 1371 says "upserted"; plan line 155: "LLM outputs are append-only … a re-run adds rows and never
  overwrites" (from the Phase 1 review, A7).
- **Three statuses:** the table stores `found`/`not_found`; plan lines 116 and 157 require
  `found | not_reported | missing`, stored separately. Phase 1's reviews flagged mixing them in a shared table as a
  Blocker.
- Fixing all three (with CR-6's review dependence) is data-model design, not paper reading: the strongest argument
  for moving the table out of Block C (G6).

### 🟡 NF-2: Backlog #49's own trigger is met, while decision row 55 defers it
**Lines:** 1146–1149, 1288, 1290, 1302–1304, 1318–1319, 1325

#49 says "calibrate correctness … when correctness drives a decision"; here it drives five. Either the owner overrides
the trigger on the record, or the design reduces correctness's roles. Recommended: a recorded override plus owner
review of flipped verdicts (G4).

### 🟡 NF-3: Moving the evidence fix (CF) before the diagnostics removes a template, a leakage path and a format mismatch
**Lines:** 1304, 1313–1314, 1348–1350, 1573–1574, 1584

- The diagnostics run in v1 format but choose experiments that run in v2; Step 4 writes `v1-full`, and CX6 then needs
  an unspecified v2 full template (Stage 6 M3).
- 1304 sends the oracle's wrong-field list to the owner "for the evidence prompt": gold leaking into a prompt scored
  on the same 6 papers.
- Proposed order: scaffolding, CF, CD1, CD2, CD3, candidates, CX7. CF depends on neither diagnostic once the 1304 clause
  is cut, and the order meets row 68's own reason better. Changes the recorded order (owner).

### 🟡 NF-4: The block is about twice the size the plan set
**Lines:** whole Part 3; plan line 249, decision row 48

The dispositions below remove the timing run (G10), the CX7 cluster run and wording (G1), parallel extraction and its
2 end-to-end runs (G7), and the table, migration and store node (G6): about 9–11 cluster runs.

### 🟢 NF-5: Step 1 describes work already done
**Lines:** 1506–1515

S1 notes a–i (lines 260–268), decisions rows 49–69, the plan's Block C goal and checklist (273–288) and backlog #55
already exist. Replace Step 1 with "Done in 8440325; review edits update the same files." The plan line 177 edit (G4)
is the only new item. Also removes the "a to h" error at 1508, 1513, 1542.

### 🟢 NF-6: Write the evidence matcher once, in `src`
**Lines:** 1376–1377, 1381–1383, 1632

Eval may import `src` (it already does, `phase1.py:32`). One matcher in `src/pipeline/extraction/evidence.py`; CG5
scoring imports it. Replaces IC-7's agreement test. The judge's own `quote_in_chunks` (which splits at ellipses) stays.

### 🟢 NF-7: Parallel extraction has no proven bottleneck
**Lines:** 1403–1406, 1636–1640

`OLLAMA_NUM_PARALLEL` is fixed on the shared deployment (a Non-Goal to change, 1175); the production target is a 16 GB
laptop (plan line 131); plan line 115 ties parallel extraction to Loop 2, which is not expected to trigger.

### 🟢 NF-8: Future Improvements belongs in the backlog
**Lines:** 1445–1446, 1489–1494

#55 already holds the token-budget builder; the other three bullets are later-block ideas. Move them; delete the
section and the backlog sentence in Alternative D.

---

## Dispositions of the Stage 5–7 findings

| Group | Findings | Disposition | Minimal form | Reason |
| --- | --- | --- | --- | --- |
| **G1** CX7 cannot be kept on its target | ZO-1, IC-2, CR-1 | **APPLY** (owner) | Offline post-filter on the current reference's saved outputs and stored judgments. Keep when dropped-unfaithful − dropped-faithful ≥ 2, from ≥ 2 papers, and `extraction_found` not worse. Cut amendment g, `--guard-correctness`, the CX7 cluster run and the owner's enforcement wording. | A post-filter adds no S1 wins (`compare.py:329`); the only wins would come from the new wording, a second change. Offline is deterministic. |
| **G2** Selected judge cannot judge full-paper prompts | ZO-2, CR-2, M2 | **APPLY** (owner) | One clause on CX6: "if CD2 queues CX6, the 32k judge (passed in CD2) becomes the selected judge in `eval/judge.json` from CX6 on." Risk row: `calibration_v1` has only short contexts. **CUT** "refuse rather than skip" and IC-5's 16k-on-neighbours option. | One clause fixes the blocker; the reference is already re-judged at 32k in CD2. |
| **G3** Full paper built twice; position; "fits" | ZO-3, IC-1, IC-5, IC-6, M3, M4, CR-8, N12 | **APPLY** part, **CUT** part | (a) One `src` builder setting, off by default; CD2 runs the `pipeline` adapter with it on; `full_paper.py` and `v1-full` go (owner, row 66). (b) CX6 stays last among candidates (fix 1319). (c) The builder decides "fits" before the call from a conservative character estimate; the guard stays as a backstop counted as an error. (d) CD2 rule: count tokens of the stored screening-set PDFs for the production fallback rate (brief item 23). **CUT** IC-6's control and ZO-3's two-branch plan. | One code path, no wasted 32k call, fallback rate learned at no run cost. |
| **G4** Correctness via scattered exceptions | ZO-4, IC-4, CR-5, NF-2 | **APPLY** (owner) | In place of g: in Block C, correctness is a guard whenever it is not the target. Keep i (row 67). When correctness decides a verdict, the owner reviews only the flipped fields. Oracle and CD2 rules use absolute correct counts out of 29, paired net beside. Edit plan line 177 to match row 67. **CUT** IC-4b ("useful `prompt_recall`"). **DEFER** #49 with a decisions row overriding its trigger for Block C. | Closes the "CX1 kept while correctness drops by 3" hole with one rule. |
| **G5** Placebo threshold on a noiseless metric | IC-3, CR-4, M8 | **APPLY** (owner, row 63) | Amendment h applies only to LLM-judged targets (CX6's correctness); `prompt_recall` keeps 2. A guard flip ≥ 2 in the placebo → a `decisions.md` row sets the response before the first experiment (A3-style tripwire). The c + h question goes away once CX7 is offline. | Same length; the rule lands where the noise is. |
| **G6** `extractions` table, `store_node`, migration `0003` | ZO-5, CR-6, N10, N11, CR-N11, NF-1 | **DEFER to Block B** (owner) | Evidence stays in run outputs; CG5 measured there. Block B already builds a store node and a `screenings` table (plan line 266). In Block B's checklist: append-only key with a "current row" rule, three statuses, research question out of the field prompt. | No Block C measurement exercises the table (`phase1.py:192`); fixing it here breaks plan rules or needs data-model decisions. |
| **G7** Parallel extraction (C8) | ZO-5, N8, CR-N11, NF-7 | **DEFER** to Block D's end-to-end run, or with Loop 2 (owner) | Keep the Loop 2 trigger as one sentence, linked to plan section 5.3 (fixes M1). | No goal, gate or eval exposure; likely no speedup on the shared deployment. |
| **G8** No Risks section; gold leakage | CR-3 | **APPLY** | 5 rows: (1) 32k judge fails calibration or GPU never free → CD2 and CX6 dropped and recorded; (2) scaffolding ≠ 10/29 → stop and fix; (3) long-context judging uncalibrated → caveat; (4) owner writes queries/prompts knowing the gold → CX3 questions committed before the screen, topic-independent (brief item 10); cut the 1304 clause; (5) placebo tripwire (G5). Paid for by G12. | Standard requires it; Part 2 has one. |
| **G9** Evidence defined three ways; invalid `block_id` | IC-7, M10, CR-7, NF-6 | **APPLY** | Defined once, in C5: evidence = quote found in the **cited** block. Missing or unknown id, or quote not in the cited block → no evidence: counts against CG5, and CX7 drops it. One matcher in `src`. | Removes three definitions and one matcher. |
| **G10** Scaffolding scope | ZO-6, M7, CR-N10, ZO-8 | **APPLY / CUT** | Move the embed split and query prefix to CX5 (agent). **CUT** the query cache and with it the `CS` timing run, 1245–1246, the last sentence of 1482, 1554–1555 (owner, row 69). **CUT** the `phase1`→`pipeline` rename (owner, row 69; it breaks Block A's `phase1-k2` names). Backfill only reference, k2, k3 (agent). | CG1 becomes a pure reproduction with no cluster run. |
| **G11** Offline screen | ZO-7, M5 | **APPLY** (agent) | Each retrieval candidate's step starts with `RETRIEVAL_ONLY` against the current reference, CX1 included; failing the screen → not run on the cluster, code deleted. Step 7 keeps only the diagnostics' choice. | Fixes the dependency on later code; keeps numbers current. |
| **G12** Document hygiene | ZO-9, M6, CR-9, CR-10, CR-11, CR-N1–N7, N1–N14, CR-N14–N15 | **APPLY** cuts, **CUT** additions | CR-11 dedupe (~15–20 lines). Drop "Rejected by author" prefixes; F/G/H point to Non-Goals. One sentence: "decision N" = brief item N. Step 1 → one line. Future Improvements → backlog. Word-level fixes only (CG7 "`found` values"; "limitations-only rule" for "line 129"; MiniLM named in the Problem). Drop signatures and test lists in Steps 2–11 that repeat C1–C6. **CUT** fixes that add lines (CD2 prerequisites as a list, CUJ additions). | Net cut; pays for G8. |
| **G13** Unseen papers | ZO-8, CR-N4, CR-N13, N7 | **APPLY** (agent) | `make eval-run` with a paper list, then `eval-judge`; drop `unseen.py`. "About 5" → "5". Fix CG7 wording. | Reuse; shorter C9. |
| **G14** CX5 re-embedding | M9 | **APPLY** one clause, **DEFER** production | The eval re-embeds every chunk on every run; production re-embedding goes with Block D's migration item (plan line 294). | Already planned there. |
| **G15** Small technical nits | CR-N8, CR-N9, CR-N12 | **APPLY** clauses | Define `ContextBlock` where `src/llm/prompts` can import it without importing `pipeline`. Record the last attempt's prompt tokens. Backfill keeps k2/k3's own top-k. | A word or two each. |

---

## Where the earlier reviewers disagree

1. **`extractions` table: move to Block B (ZO-5) or fix review dependence (CR-6).** Move (G6): CR-6's fix puts a
   second change into CF or knowingly breaks a plan rule; NF-1 adds two more broken rules.
2. **CD2: `src` setting (ZO-3, IC-5) or eval adapter (row 66, Alternative B).** `src` setting: Alternative B's reason
   holds for oracle and placebo, not full paper; row 66's own reason ("the eval measures the pipeline's own code; no
   parallel paths") favours it. Owner.
3. **CX6 first (1319, IC-5) or last (IC-1, ZO-3).** Last among candidates, before CX7: already the recorded order
   (row 68), so only 1319's "first" is wrong (agent fix). Rejected: ZO-3's "qualifies → CX1–CX5 not built" (leaves the
   long-paper case unmeasured; G3(d) answers the production question more cheaply).
4. **CX7: offline (ZO-1, IC-2, CR-1b), mirror amendment b (CR-1a), or `accept fix` (ZO-1).** Offline with IC-2's
   rule. Not CR-1a (changes the faithfulness population for every experiment); not `accept fix` (enforcement is not
   required by the plan, so it should show a benefit).
5. **Correctness: guard everywhere, drop i (ZO-4); guard when not target (IC-4a); absolute counts plus owner review
   (CR-5).** IC-4a plus CR-5; keep i; edit plan line 177.
6. **Placebo: threshold only for LLM targets and placebo flips set "worse" (IC-3), or a tripwire row (CR-4).** Narrow
   h, and use CR-4's tripwire for the guards (no new rule).
7. **Query cache: "resolved without compromise" (IC) or unmeasured optimisation (ZO-6).** Cut: it is the only reason
   for the `CS` run and makes CG1 more than a reproduction.
8. **Risks section: Blocker (structural) or Major (design).** Major, 5-row form.
9. **32k judge: switch when CX6 queued (ZO-2); plus refuse-not-skip and production memory (CR-2); 16k on neighbours
   (IC-5).** ZO-2's single clause.

---

## Owner decisions required

1. Move the `extractions` table and `store_node` to Block B (plan lines 74, 280; section 6); record the append-only and
   three-status conflicts (NF-1).
2. Move parallel extraction out of Block C (plan line 285; row 53).
3. CX7 as an offline post-filter, no enforcement wording, no amendment g (row 57); the wording goes to the backlog.
4. Full-paper mode as a `src` builder setting used by CD2 (row 66).
5. Order: CF before the diagnostics, and cut 1304's "listed for the evidence prompt" (NF-3; row 68).
6. Correctness a guard in every Block C comparison; override #49's trigger with owner review of flipped verdicts
   (S1 line 214; rows 55, 57; #49).
7. Amendment h narrowed to LLM-judged targets, plus a guard-flip tripwire (row 63).
8. The 32k judge becomes the selected judge if CX6 is queued (1316; rows 44, 54).
9. Edit plan line 177 so CX6 can be kept on correctness (row 67 vs the plan).
10. Cut the query cache and the `phase1`→`pipeline` rename (row 69). Low stakes.

**The agent can settle alone:** line 1319, Step 1, the dedupe, the evidence definition (G9), the pre-call "fits"
check, the Loop 2 link, screen timing (G11), `eval-run` for unseen papers, backfill scope, the embed split to CX5 (once
the cache is cut), and the nits.

**Backlog on deferral:** the enforcement prompt wording; pinning the first N tokens; graded evidence status. The
research-question removal goes to Block B's checklist as a prerequisite of the shared table.

---

## Net length estimate (Part 3, about 596 lines)

| Cuts | Lines | Additions | Lines |
| --- | --- | --- | --- |
| Step 1 | −8 | Risk table | +9 |
| CR-11 dedupe | −15 to −20 | CX7 offline rule | +2 |
| Alternatives prefixes, F/G/H | −8 | 32k judge clause | +1 |
| Table, store node, migration | −11 | Correctness rule, owner review, absolute counts | +3 |
| Parallel extraction | −7 | Amendment h scope, tripwire | +2 |
| CX7 run, wording, amendment g | −3 | Evidence definition | +3 |
| Cache and `CS` run | −4 | Pre-call "fits", token count | +2 |
| Rename | −3 | Screen timing | +1 |
| `full_paper.py`, `v1-full` | −4 | Decision-number sentence | +1 |
| Future Improvements → backlog | −6 | Loop 2 link, plan 177 note, CX5 clause | +1 |
| Signatures and test lists | −5 to −10 | | |
| **About −70** | | **About +25** | |

**Net: about −40 to −50 lines.** If the owner declines all of decisions 1–5, the agent-settled set alone nets about
−20, and G1 and G2 must still be fixed (blockers).
