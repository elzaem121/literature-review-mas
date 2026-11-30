# Phase 2b Block C — Consolidated review report

Target: `docs/designs/phase2b.md`, Part 3 (lines 1075–1670; FeatureRange 1075–1497, DetailedRange 1498–1670). Lines
1–1074 (S1–S3, Block A) were context only. Date: 2026-11-30. Mode: consolidated (all five stages, no stops, no fixes
applied). Reading list: the files Part 3 links (`docs/plan_v2.md`, `docs/decisions.md`,
`docs/reviews/2b_block_c_concepts_brief.md`, `docs/reviews/2b_block_c_design_draft.md`) plus
`eval/reports/2a_baseline.md`, `docs/architecture.md`, `docs/findings.md`; Stage 9 also had `eval/README.md`.

Stage reports, each with full detail:

| Stage | Report | Reviewers | Raw count (B / M / N) |
| --- | --- | --- | --- |
| 5 Initial Zoom Out | [2b_block_c_zoom_out_report.md](2b_block_c_zoom_out_report.md) | zoom-out, inventive catalyst | 2 / 8 / 6 |
| 6 Comprehension | [2b_block_c_comprehension_report.md](2b_block_c_comprehension_report.md) | comprehension | 0 / 10 / 14 |
| 7 Critic | [2b_block_c_critic_report.md](2b_block_c_critic_report.md) | design, structural, style | 2 / 9 / 15 (merged) |
| 8 Intermediate Zoom Out | [2b_block_c_intermediate_zoom_out_report.md](2b_block_c_intermediate_zoom_out_report.md) | zoom-out | 0 / 4 / 4 new, plus dispositions G1–G15 |
| 9 Implementation Readiness | [2b_block_c_implementation_readiness_report.md](2b_block_c_implementation_readiness_report.md) | implementation readiness, codebase details, style | 4 / 16 / 14 (merged) |

All 10 reviewer runs completed; none was retried or recorded as not run.

## Overall verdict

- **Feature spec (1075–1497): right direction, wrong size, and two of its rules do not work.** Every reviewer
  agrees with the order: measure first, then diagnose, fix the format, and only then experiment. They also agree
  that the problem numbers are correct (the design critic checked them against the code). Two rules cannot work:
  - CX7 can never be kept on its target, because the S1 faithfulness metric drops the values that enforcement
    removes (`compare.py:329`).
  - CX6 has a faithfulness guard that the selected 16k judge cannot read.

  Stage 8 traces most other findings to one cause: the block grew past its purpose. As designed it needs about 13–15
  cluster runs. Decision row 48 asked for about 4 experiments. The `extractions` table and parallel extraction are not
  measured by any Block C run, and the table breaks three plan data rules.
- **Implementation plan (1498–1670): not ready.** Step 4 would silently select the 32k judge. Step 2's switch to
  `create_with_completion` would bypass the retry wrapper and break the fake profile. Step 2's file list misses about
  20 call sites, tests and fixtures. The plan was written before this review and still says "Open Questions: None".
  Rewrite it after the owner decides the list below, then run Stage 9 again on the result.
- **Length:** Stage 8 estimates that the recommended set makes Part 3 about 40–50 lines shorter and removes about 4
  cluster runs. If the owner turns down owner decisions 1–5 below, the changes the agent can make alone still cut
  about 20 lines. Blockers B1 and B2 must be fixed either way.

Line numbers below refer to the unedited design.

---

## 🔴 Blockers (fix before implementation starts)

| ID | Action | Where | Owner? |
| --- | --- | --- | --- |
| B1 | **CX7 becomes an offline post-filter.** Apply it to the current reference's saved outputs and stored judgments. Keep it when dropped-unfaithful − dropped-faithful ≥ 2, from ≥ 2 papers, and `extraction_found` is not worse (amendment b already exempts dropped unfaithful values). Cut amendment g, `--guard-correctness`, the CX7 cluster run and the owner's enforcement wording (which goes to the backlog as its own prompt experiment). Add the post-filter to Alternatives. | C4 CX7 row 1346, C6 1379–1385, C2 g 1288, Step 9 1628–1634 | Yes (decision 3) |
| B2 | **Name the judge for full-paper contexts, and make the tools able to run a second judge.** One clause on CX6: if CD2 queues CX6, the 32k judge (which passed in CD2) becomes the selected judge in `eval/judge.json` from CX6 on. Add a risk row: `calibration_v1` holds only short contexts. Step 4 adds the 32k entries in `CLUSTER_JUDGES` and `REASONING_EFFORT` (`low`). It also adds a calibrate option that records a pass without selecting, since today a pass writes `judge.json` (`judge.py:361-374`), and a `--judge <id>` override on `eval-judge` and `eval-compare`, with tests. | C3 1309–1316, CX6 1345, Step 4 1569–1579 | Yes (decision 8) |
| B3 | **One full-paper path, decided before the call.** Full mode is one builder setting in `src`, off by default. CD2 runs the normal adapter with it on, so `full_paper.py` and `v1-full` go. The builder decides "fits" from a conservative character estimate; the prompt guard stays as a backstop that counts as an error. Name the v2 full template, its version and its author. CX6 stays last among the candidates (fix "enters the queue first" at 1319). The CD2 rule also counts the tokens of the stored screening-set PDFs, which shows how often production would fall back. | C3 CD2 1309–1321, C4 1345–1352, Steps 4 and 8 1567–1580, 1625–1626 | Partly (decision 4); position and "fits" are agent fixes |
| B4 | **Wrap `create_with_completion` like `create`.** `_with_retries` wraps only `llm.create` (`src/llm/client.py:43-58`). The new call would drop the retry count and the `PromptTruncatedError` re-raise, so the fallback would be recorded as an extraction error. Add `src/llm/client.py` and `src/llm/fake.py` (a usage stub; `FakeLLM` has no such method) to Step 2. State where the token count goes. Reuse `reported_prompt_tokens` (`phase1.py:85-95`). | Step 2 1527, C1 1249–1250 | No |
| B5 | **Complete Step 2's file list.** Missing: `truncation_check.py`, `gold_build/freeze_search.py`, `run.py` (`--adapter` default, retrieve→extract types), `calibration.py` (`rebuild_context` ×2), `AGENTS.md:177`. Missing tests: `test_judge.py`, `test_truncation_check.py`, `test_gold_build_search.py`, `test_run_dry.py`, `test_calibration.py`, `test_scoring.py`, `test_text.py`, `tests/e2e/test_fake_pipeline.py:45`, `tests/integration/test_duplicate_doi.py:44`. Missing fixture: `tests/fixtures/eval/runs/complete/context.json`. Most of the rename fallout goes away if the rename is cut (M9). | Step 2 1517–1553 | No |

---

## 🟡 Majors

| ID | Action | Where | Owner? |
| --- | --- | --- | --- |
| M1 | **Bring the plan in line with the review.** Step 1 → "Done in 8440325; review edits update the same files" (title, S1 notes a–i, decisions rows 49–69, plan goal and backlog #55 already exist; it also says "a to h"). Replace "Open Questions: None" with the owner decisions until they are answered, then rewrite Steps 2–11 and run Stage 9 again. Split Step 2 into 2a (`src` builder, repository, render; golden updated) and 2b (`context.json`, `prompt_recall`, amendments, backfill). Make the verification criteria checkable ("`prompt_recall` = 10/29"; define "complete"; name the run for CG6). | 1506–1515, 1517–1557, 1652–1666 | No |
| M2 | **One rule for correctness.** In Block C, correctness is a guard whenever it is not the target; this replaces amendment g. Keep amendment i (CX6 targets correctness, row 67) and edit plan line 177 ("adopted only if it wins on latency and faithfulness") to match. When correctness decides a verdict, the owner reviews only the flipped fields. The oracle and CD2 rules use absolute correct counts out of 29, with the paired net beside them. Add a decisions row that overrides backlog #49's own trigger ("calibrate when correctness drives a decision") for Block C, and add the option to Alternatives. Line 1148 changes to match. | CG3 1146–1149, C2 g/i 1288–1290, CD1 1302–1304, CD2 1318–1319 | Yes (decisions 6, 9) |
| M3 | **Placebo noise applies where the noise is.** Amendment h (`keep_threshold`) applies only to LLM-judged targets (CX6's correctness); `prompt_recall` is deterministic and keeps 2. If a guard flips by 2 or more in the placebo, a `decisions.md` row sets the response before the first experiment (A3-style tripwire). With B1, the question of how c and h combine goes away. | C2 h 1289, CD3 1323–1327 | Yes (decision 7) |
| M4 | **Move the `extractions` table, `store_node` and migration `0003` to Block B.** No Block C run exercises them: the adapter calls extraction directly (`phase1.py:192`). The table breaks three plan rules: review-independent fields (plan line 154), append-only (155; the design says "upserted") and `missing` stored separately from `not_reported` (157). Evidence stays in the run outputs, where CG5 is measured. Block B's checklist gets the three rules. If the owner keeps the table here, it needs a column table, one node path and `paper_id` on the paper dict (Stage 9 IR9-13). | CG5 1153–1155, C5 1369–1374, Step 5 1590–1595 | Yes (decision 1) |
| M5 | **Defer parallel extraction; define Loop 2.** Parallel extraction has no goal, gate or eval exposure, and it is unlikely to speed anything up on the fixed shared deployment. It goes to Block D's end-to-end run, or with Loop 2. Keep the Loop 2 trigger as one sentence, linked to plan section 5.3; today the design never says what Loop 2 is. | C8 1401–1409, Step 10 1636–1641 | Yes (decision 2) |
| M6 | **Run CF before the diagnostics, and stop the gold leak.** Order: scaffolding, CF, CD1, CD2, CD3, candidates, CX7. This leaves one full-paper template (v2), and the diagnostics are read against the reference the experiments use. Cut "listed for the evidence prompt" at 1304, because it puts gold from the 6 scored papers into the owner's prompt. | 1304, C4 1348–1350 | Yes (decision 5) |
| M7 | **Add a 5-row Risks and Mitigations table** in Part 2's format: (1) the 32k judge fails calibration or the GPU is never free → CD2 and CX6 dropped and recorded; (2) the scaffolding does not give 10/29 → stop and fix; (3) long-context judging is not calibrated → caveat; (4) the owner writes queries or prompts while knowing the gold → the CX3 questions are committed before the screen and stay topic-independent (brief item 10); (5) the placebo tripwire (M3). Pay for it with M15's cuts. | between 1474 and 1477 | No |
| M8 | **Define evidence once, and the v2 schema.** Evidence means a quote found in the **cited** block. A missing or unknown `block_id`, or a quote not in the cited block, means no evidence: it counts against CG5, and CX7 drops it. Use one matcher, written once (in `src`, which eval imports, or `quote_in_chunks` moved to `eval/harness/text.py`). State its cases: ellipses, spans across two chunks, line-break hyphens. Fix the schema in C5 (for example `FieldAnswer{status, value, block_id, quote}`). Add the consumers to Step 5: `src/ui/app.py:232-243`, `tests/fakes.py`, `test_restart.py:108`, `test_prompts.py`, the `v1_status` tests. | CG5 1153–1155, C5 1358–1377, C6 1381–1383, Step 5 1584–1596 | No |
| M9 | **Cut the scaffolding to a pure reproduction.** Cut the query-embedding cache, and with it the `CS` timing run (whose label is never defined and whose reference status is unclear). Cut the `phase1` → `pipeline` rename, which breaks Block A's `phase1-k2` names. Move the `embed_documents`/`embed_queries` split and the query prefix to CX5. Backfill only the reference, k2 and k3, each keeping its own top-k; their token counts are null. Add a live check: `RETRIEVAL_ONLY` on the 6 gold papers must give blocks equal to the backfilled reference. | C1 1243–1262, Step 2 exit 1554–1555, NFR 1482 | Partly (decision 10: cache and rename) |
| M10 | **Pin the context builder contract.** Give the adapter signatures (`retrieve → Retrieval(blocks, ranking)`; `extract(paper, blocks, topic)` returns `prompt_tokens` and `mode`; `run.py` assembles `PaperContext`; one token source; the oracle loads the gold in its constructor). Define the block type in `src/llm/prompts` or `src/db/records`, never in `pipeline`. Store `context_blocks` per paper, in both places `retrieved_chunks_by_field` sits today, as JSON dicts. To match v1 byte for byte, keep v1's text dedup within a field (`retrieval.py:41`) and its ordinal tie-break (`repository.py:210`). Capture the v1 prompt and context fixtures before deleting v1 code; no test may compare against the deleted `rebuild_context`. | C1 1229–1250, Step 2 1519–1553 | No |
| M11 | **Design `RETRIEVAL_ONLY` and screen each candidate when it is built.** The mode writes retrieval plus `context.json` only, with no screening or model check, to `<outputs>/<run>-retrieval/`. A small compare path prints `prompt_recall` wins, losses and win papers against the current reference. Tokens come from `tokenizer_prompt_tokens`. Each retrieval candidate's Step 8 entry starts with its screen, CX1 included; if it fails, it is not run on the cluster and its code is deleted. Step 7 keeps only the diagnostics' choice. Record the last attempt's prompt tokens, not the sum Instructor reports. | C4 1331–1336, Steps 2, 7 and 8 1537, 1606–1615 | No |
| M12 | **Write the compare formulas in C2.** `--fix` makes `--target` optional and treats every "target or guard" metric as a guard (`compare.py:178` requires a target today). `Reference` gets a `keep_threshold` field with default 2 (`extra="forbid"`). | C2 1284–1289, Step 2 1542–1543 | No |
| M13 | **One line each for the choices that change measured results.** Oracle: a quote across two chunks gives 6 blocks; a page-crossing quote gives no swap and is recorded as a boundary miss. CX1: position, heading and version of the `front` section, and the limitations rule named, not "line 129". CX4: tokenization, BM25 variant and parameters, query text, RRF depth, tie order. CX5: the eval re-embeds every run; production re-embedding goes with Block D's migration. Version constants for `v1-full`/v2/CX1, and how the 32k extraction model is selected. Placebo: are block ids renumbered? `full` section rendering. | C3, C4, Steps 3, 4, 6 and 8 | No |
| M14 | **Unseen papers and Sonnet fit the harness.** Run `make eval-run` with a paper list, then `eval-judge` through a gold-free judge path; drop `unseen.py`. The current paths raise `KeyError` on non-gold papers (`judge.py:258-259`). Reuse `freeze_paper`. "About 5" → 5. CG7 says "`found` values". Sonnet's prompt stays outside `prompt_sha()`, or the selected judge is rejected. Name its module, schema, `make eval-confirm` and how omitted values count. | CG7 1157–1160, C7 1387–1399, Step 11 1645–1647 | No |
| M15 | **Shorten and clean the text (pays for M7).** Remove the repeats (10/29 ×4, CG1 exit ×3, the order rationale, Non-Goals vs Alternatives F–H, about 15–20 lines). Add one intro line to Alternatives linking the decisions rows, and drop the nine "Rejected by author" prefixes; rewrite A–C from their Cons. Add one sentence: "decision N" is item N of the brief's Key Decisions list. Move Future Improvements to the backlog. Drop signatures and test lists in Steps 2–11 that repeat C1–C6. | Throughout | No |

---

## 🟢 Nits (apply with the edit pass; full lists in the stage reports)

- **Words for non-native readers:** "not in front of the model", "by construction", "re-rolls", "pins the v1 render"
  (clashes with CX1 pinning), "the most retrieval can buy", "read beside"; "real target" → "main target"; drop
  "exactly", "small", "a few seconds", "fastest to write" (Stage 7 CR-N14, CR-N15).
- **Undefined labels:** F6, `phase1-k3`, the laptop baseline, `CS`, "a guarded fix", "harness machine", "the fixed
  rule", "reading rule row"; MiniLM named late; Non-Goal 1167 reads as if bge is current (Stage 6 N1–N4, N13; Stage 7
  CR-N6, CR-N7).
- **Structure:** Part 3's Alternatives reuse Part 2's letters (rename CA–CI); the diagram's src/eval labels are wrong;
  "S2 and S3 apply… except" suggests a hidden S3 change; the CUJs omit the placebo's `keep_threshold` write and CF's
  revise path; Alternative C merges two options (Stage 7 CR-N1–N5).
- **Plan details:** the golden transcript is regenerated in any step that moves a default, not only Steps 2 and 5;
  "second attempt record" is wrong; the home of `RETRIEVAL_TOP_K`; the CX5 "settings only" contradiction; the
  repeated learning-point parenthetical; wrapped line widths (Stage 9 IR9-N1–N14).

---

## Owner decisions (one list; the agent cannot settle these)

Each item changes a recorded decision or the plan. The recommended answer is Stage 8's, after checking the code.

1. **Move the `extractions` table, `store_node` and migration `0003` to Block B** (M4). *Recommended: yes.* The
   table breaks three plan data rules, and no Block C run uses it.
2. **Move parallel extraction out of Block C**, to Block D's end-to-end run or with Loop 2 (M5). *Recommended: yes.*
3. **CX7 as an offline post-filter, with no enforcement wording and no amendment g** (B1). *Recommended: yes.* As
   written, it cannot be kept.
4. **Full-paper mode as one `src` builder setting, used by CD2** instead of an eval adapter (B3; row 66).
   *Recommended: yes.* It is the same code as CX6.
5. **Order: CF before the diagnostics, and cut "listed for the evidence prompt"** (M6; row 68). *Recommended: yes.*
6. **Correctness is a guard in every Block C comparison where it is not the target; override backlog #49's trigger,
   with owner review of flipped verdicts** (M2). *Recommended: yes.* The alternative is to calibrate correctness
   now (#49, about 20 owner labels).
7. **Narrow amendment h to LLM-judged targets, plus a guard-flip tripwire** (M3; row 63). *Recommended: yes.*
8. **The 32k judge becomes the selected judge if CX6 is queued** (B2). *Recommended: yes.* Otherwise CX6 is dropped.
9. **Edit plan line 177 so CX6 can be kept on correctness** (M2; row 67 conflicts with the plan). *Recommended: yes.*
10. **Cut the query-embedding cache (and the `CS` run) and the `phase1` → `pipeline` rename** (M9; row 69).
    *Recommended: yes.* Low stakes.

**The agent can apply the rest without owner input:** B3's position and "fits" fixes, B4, B5, M1, M7–M15 and the
nits. **Backlog on deferral:** the enforcement prompt wording, pinning the first N tokens, graded evidence status.

---

## Traceability matrix

| Consolidated | Stage 5 | Stage 6 | Stage 7 | Stage 8 | Stage 9 |
| --- | --- | --- | --- | --- | --- |
| B1 | ZO-1, IC-2 | — | CR-1 | G1 | (IR-14 note) |
| B2 | ZO-2 | M2 | CR-2 | G2 | IR9-1, IR9-2 |
| B3 | ZO-3, IC-1, IC-5, IC-6 (cut) | M3, M4, N12 | CR-8 | G3 | IR9-2 |
| B4 | — | — | — | — | IR9-3 |
| B5 | — | — | — | — | IR9-4 |
| M1 | ZO-9 | M6 | — | NF-5 | IR9-19, IR9-20 |
| M2 | ZO-4, IC-4 | — | CR-5 | NF-2, G4 | — |
| M3 | IC-3 | M8 | CR-4 | G5 | IR9-10 (part) |
| M4 | ZO-5 | N10, N11 | CR-6, CR-N11 | NF-1, G6 | IR9-13 |
| M5 | ZO-5 | M1, N8 | CR-N11 | NF-7, G7 | IR9-N5 |
| M6 | — | — | CR-3 (leakage) | NF-3 | — |
| M7 | — | — | CR-3 | G8 | — |
| M8 | IC-7 | M10 | CR-7 | G9, NF-6 | IR9-12, IR9-18 |
| M9 | ZO-6, ZO-8 (backfill) | M7, N3 | CR-N10, CR-N12 | G10 | IR9-8, IR9-N2 |
| M10 | — | N5, N9 | CR-N8 | G15 | IR9-5, IR9-6, IR9-7, IR9-11, IR9-N7 |
| M11 | ZO-7 | M5 | CR-N9 | G11 | IR9-9 |
| M12 | — | M8 (c + h) | — | — | IR9-10 |
| M13 | — | M9, N6 | — | G14 | IR9-14, IR9-15, IR9-16, IR9-N3, IR9-N4, IR9-N9 |
| M14 | ZO-8 | N7 | CR-N4, CR-N13 | G13 | IR9-17, IR9-N8 |
| M15 | ZO-9 | N1, N2, N13, N14 | CR-9, CR-10, CR-11 | NF-8, G12 | IR9-N10–N14 |
| Nits | — | N1–N4, N13 | CR-N1–N7, CR-N14, CR-N15 | — | IR9-N1, IR9-N6 |
| Context (no action) | — | — | — | NF-4 (block size; drives the verdict) | — |

---

## Resolution (2026-11-30)

The owner answered "yes" to all ten owner decisions. The agent applied them together with B3's ordering and "fits"
fixes, B4 (made moot: prompt tokens are now counted with the tokenizer in the harness, so the LLM call is unchanged),
B5, M1 and M7 to M15, and the nits. The owner's hand-written parts are now the CF evidence prompt and the CX3
questions; the enforcement wording is gone (backlog #56). The decisions are rows in `docs/decisions.md` (2026-11-30);
the plan, the S1 notes and the backlog (#49, #56 to #58) are updated. Stage 9 was re-run once on the rewritten plan
([re-run report](2b_block_c_implementation_readiness_rerun_report.md)): no Blockers; its Majors and nits were applied
without a further re-audit.
