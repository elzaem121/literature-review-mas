# Phase 2b Block C — Stage 6, Comprehension Test

Target: `docs/designs/phase2b.md`, Part 3 (FeatureRange 1075–1497, DetailedRange 1498–1670). Date: 2026-11-30.
Reviewer: `egm-comprehension` (completed). The reviewer read the document alone (Part 3, and Parts 1–2 where Part 3
points back); no reading list and no document standard.

**Verdict:** Part 3 can be paraphrased from the document alone. 0 Blockers, 10 Majors, 14 Nits. One part of C8 cannot
be paraphrased: what "Loop 2" is (M1).

### What this proposes

Block C wants more of the right passages to reach the extraction prompt, and wants extracted values that can be
checked against the paper.

1. **Scaffolding.** One new context builder in `src` decides which chunks the model reads. Each chunk in the prompt
   becomes a "block" with an id, a section, a rank, a page, an ordinal and its text. Every eval run writes these blocks
   to `context.json`. A new metric, `prompt_recall`, counts a field as a hit when its gold quote is anywhere in the
   prompt. It must reproduce 10/29 on the reference run before anything else counts. The S1 decision rule gets nine
   amendments (a to i).
2. **Two diagnostics that never move the reference.**
   - The oracle forces the gold chunk into each field's section.
   - The full-paper run sends whole papers to a 32k model.

   Each has a reading rule, written in advance, that picks the experiments worth running.
3. **Evidence fix.** The output format changes: the model reports status, block id and quote per field, and the
   values are stored in a new `extractions` table. It is accepted through a new `accept fix` verdict.
4. **Placebo.** A run with the block order reversed measures how much a harmless prompt change moves correctness. That
   can raise the keep threshold.
5. **Experiments.** Four or five single-setting experiments are chosen from CX1–CX6 (pin pages, dedup, question
   queries, BM25 hybrid, bge embedder, full paper). Evidence enforcement (CX7) runs last.
6. **Block end.** Parallel extraction, a faithfulness check on about 5 unseen papers, a Claude Sonnet cross-check of
   the judge, and deletion of rejected code.

### How the existing system works, per this document

- **Retrieval.** Each paper's text is cut into 1,200-character chunks, embedded with a MiniLM model that only reads
  the first 256 tokens. For each of five fields, one keyword query keeps the 5 closest chunks.
- **Extraction.** The prompt (version v1) lists the five field sections in a fixed order, with duplicate chunks kept.
  `qwen2.5-coder:7b-ctx16k` returns one free-text string per field, and "not specified" is read as `not_found`.
- **Evaluation.** The harness uses 6 gold papers with 29 gold `found` fields. Per-field recall@5 is 6/29.
  - A calibrated gpt-oss 16k judge rates the baseline 20/25 faithful.
  - An uncalibrated judge rates it 7/25 correct.
  - Both judges rebuild the prompt context from `retrieval.json`.
- **Decision rule.** Experiments are compared with the run named in `eval/reference.json` under S1: a fixed threshold
  of 2, guards, gates, and a latency budget of 174.48 s.

### Findings

**🟡 M1: "Loop 2" is never defined.** Lines 1401, 1408–1409, 1636, 1641.
- C8 says Loop 2 is "not built unless" 3 or more gold fields are `not_found` while their quote is in the prompt. The
  document never says what Loop 2 is: a second extraction pass, a retry, an agent loop?
- Fix: one sentence of definition, or a link.

**🟡 M2: No stated judge for full-paper contexts outside the CD2 diagnostic.** Lines 1315–1316, 1345, 1150–1151,
1158–1160, 1392, 1576–1577; Part 1, line 108.
- CD2 has the 32k judge judge the full-paper run and re-judge the reference, while "the 16k judge stays the selected
  judge for S1"; `eval/judge.json` is not changed.
- CX6 is an S1 comparison with faithfulness as a guard (amendment i). The selected 16k judge cannot read prompts
  longer than 16k. Part 1 (line 108) says Block C "settles how such contexts are judged".
- Part 3 never says which judge rules on CX6's faithfulness guard, nor which judge serves CG4, the unseen-paper check
  (C7) or the Sonnet agreement if CX6 is kept, nor what happens if the 32k judge fails its re-calibration.

**🟡 M3: The full-paper prompt does not match the evidence format, and "line 129" will go stale.** Lines 1313–1314,
1340, 1345, 1573–1574, 1584–1585, 1617, 1625.
- Step 4 writes the full-paper template as `v1-full`, in the v1 output format, before the evidence fix (Step 5) where
  the owner rewrites the prompt as v2. CX6 runs after Step 5.
- Not stated: who writes a v2-format full-paper template (the plan says the owner writes prompts); its version name;
  how block ids render inside one `full` section.
- CX1 and CD1 refer to "line 129" of `extraction.py`. After the v2 rewrite that line, and possibly that rule, may not
  exist. Fix: name the rule, not the line.

**🟡 M4: How "full paper when it fits" decides "fits" is unclear.** Lines 1313–1315, 1345, 1625; Part 1, CUJ 3, lines
152–156.
- The fallback triggers on `PromptTruncatedError`, which per Part 1 fires after the call returns. A paper that does not
  fit costs one failed 32k call first (latency, possibly the failed-calls gate).
- In `src` (Step 8), CX6 is "context.py full mode with fallback", but the builder runs before any LLM call, so it
  cannot catch an error from the call.
- Is "fits" decided by counting tokens in advance, or by trying the call and catching the error?

**🟡 M5: The offline screen in Step 7 depends on code written only in Step 8.** Lines 1331–1336, 1608–1609, 1613–1615.
- C4 chooses the final 4–5 candidates partly by an offline `prompt_recall` screen of CX2–CX5.
- Step 8 writes each candidate's code, "only the chosen ones". At Step 7 those settings do not exist yet; "whose
  setting exists by then" admits this, but then the screen mostly cannot run.
- CX1 (pinning) also changes `prompt_recall` without an LLM call, yet is left out of the screen with no reason.

**🟡 M6: Step 1 conflicts with the rest of Part 3.** Lines 1083, 1508–1509, 1513, 1542–1543, 1551–1553; Part 1, lines
1 and 260–268.
- Step 1 says "amendments a to h"; C2 and the S1 note list a to i. As written, amendment i gets no S1 note and no
  `decisions.md` row, and `test_compare.py` has no test for it.
- Step 1 says "decisions 9 to 25", but Part 3 also cites decisions 1, 6a, 6b, 6c and 8 without saying where they come
  from.
- Step 1 tells the agent to add this design as Part 3 and change the title; the document already is Part 3, has that
  title and has the S1 notes. What does Step 1 still have to do?

**🟡 M7: Unclear what the scaffolding run does to the reference.** Lines 1097, 1139–1142, 1246, 1264–1266, 1482,
1554–1555.
- CG1 and the C1 exit check work on the existing reference through the backfilled `context.json`. Separately, "the
  scaffolding run re-measures the reference timing once", a new cluster run recorded as row `CS` "fix, no metric".
- Does this run become the reference? Where is the re-measured timing stored? Does the latency gate or CG6 use it?
- `context.json` records "the prompt tokens Ollama reported". Where does the backfill get those numbers for the six
  stored runs?

**🟡 M8: How `keep_threshold` applies is ambiguous.** Lines 1284, 1289, 1325–1327.
- The placebo measures how much correctness moves; if ≥ 2, the target's `keep_threshold` becomes movement + 1.
- Most candidates target `prompt_recall`, which has no LLM noise and which a reordering placebo cannot move. Why should
  correctness noise raise the bar for it?
- How do amendments c and h combine when the target is faithfulness (CX7): `keep_threshold` + repeat difference, or
  2 + repeat difference?

**🟡 M9: The CX5 embedder switch leaves out re-embedding.** Lines 1344, 1480, 1623.
- Switching to bge-small means every stored chunk must be embedded again. When and how: per eval run, a one-off
  backfill, or for the production database if CX5 is kept? "time bge on the 406 chunks before its run" suggests
  during the run, but this is never stated.

**🟡 M10: The evidence checks in CG5, C5 and C6 disagree, and an invalid `block_id` is not handled.** Lines 1153–1155,
1359–1361, 1370–1371, 1376–1377, 1381–1382.
- CG5: quotes found "in the sent context"; C5: "in the cited block"; C6: drops values whose quote is not in "the sent
  blocks". Different tests; which does CG5 mean?
- `evidence_page` and `evidence_ordinal` come from `block_id`. What happens with no block id, a non-existent id, or an
  id whose block does not contain the quote?

**🟢 N1: Many references are bare decision numbers.** Lines 1282–1290, 1296, 1307, 1312, 1315, 1352, 1406, 1409.
"decisions 1, 13" cannot be read without `decisions.md`; "'beyond' read as 'at least'" quotes text not in this
document; 6a/6b/6c match S1's "Handed to Block C" items (a)/(b)/(c) but the link is never stated.

**🟢 N2: "F6" is undefined, and "20/25" means two things.** Lines 1273–1274, 1092–1093, 1150; Part 1, line 60. "20/25"
is the baseline faithful share (line 1150); Part 1 line 60 uses "20 of the 25" for values whose passage was not in
context, later corrected to 16 of 25.

**🟢 N3: Several run names and row ids are undefined.** Lines 1257, 1261, 1554, 1241. `phase1-k3`; "the laptop
baseline" (no run id); row id `CS`; which `phase1.py` in "`phase1.py:169-171`".

**🟢 N4: The current embedder is named late.** Lines 1113, 1167, 1244. "MiniLM" first appears at 1244; the non-goal
"Embedders other than `bge-small-en-v1.5`" reads as if bge is current.

**🟢 N5: The "v1 order" of the five field sections is not stated.** Line 1234.

**🟢 N6: Loose wording in the CD1 and CD2 reading rules.** CD2 (1321): "any paper above the chosen size" — which
size? "the fallback paper" implies exactly one. CD1 (1299–1302): does a quote across consecutive chunks make the
rank-5 slot two blocks? Is "correctness on the oracle minus correctness on the reference" a difference of totals or a
paired S1 net?

**🟢 N7: CG7 and C7 disagree on the Sonnet confirmation.** Lines 1159–1160, 1389–1399. 80% of "fields" vs. of
"`found` values"; why Sonnet also judges the frozen baseline; "about 5" vs. a rule that gives exactly 5;
"paper-key order", "t1/t2/t3", "as the gold build does" undefined.

**🟢 N8: Parallel extraction (C8, Step 10) has no motivation.** Lines 1403–1406. No Problem or Goal mentions it;
"end-to-end API run" not explained.

**🟢 N9: A Step 2 test compares against a function the same step deletes.** Lines 1539, 1550–1551. "backfill equals
`rebuild_context` on fixtures", but Step 2 deletes `rebuild_context`. Compare against stored fixtures.

**🟢 N10: The `extractions` table key can be overwritten.** Lines 1369–1374. Context experiments (CX2–CX5) share model
and prompt version, so upserts overwrite earlier rows; whether eval runs go through `store_node` is unstated;
`chunker_version` undefined.

**🟢 N11: Some Step 5 and Step 11 details are open.** Lines 1592, 1647, 1650. `store_node` location left as "or";
`make eval-confirm` missing from the Makefile changes; "drift check", "plan boxes" undefined.

**🟢 N12: The CX6 model default is ambiguous.** Lines 1345, 1614, 1625. Does keeping CX6 change the default
extraction model for every paper, including fallbacks?

**🟢 N13: Terms used before definition.** Lines 1101, 1296–1297, 1332–1333, 1501. "a guarded fix"; "the agent";
"harness machine".

**🟢 N14: Which file holds the diagnostic rules is ambiguous.** Lines 1296–1297. "The rules below go into those rows"
after naming both `decisions.md` and `experiments_2b.md` rows.
