# Phase 2b Block C — Stage 7, Critic Review

Target: `docs/designs/phase2b.md`, FeatureRange 1075–1497 (Part 3 up to the implementation plan). Date: 2026-11-30.
Standard: `feature-spec-standard` (design, structural); style persona rules (style). Reading list as in Stage 5.

## Reviewer Status

| Reviewer | Status | Raw findings (B / M / N) | Verdict |
| --- | --- | --- | --- |
| `egm-design` | completed | 2 / 6 / 8 | not ready |
| `egm-structural` | completed | 1 / 3 / 7 | revise before approval |
| `egm-style` | completed | 0 / 6 / 10 | mostly factual; repeats, long sentences, idioms |

The design critic checked the problem numbers, the 2.9 s headroom and the unchanged judge cache keys against the
code and found them right (`rebuild_context` already keeps duplicates in field-then-rank order). Merged below:
2 Blockers, 9 Majors, 15 Nits. IDs: `CR-` = merged; the source reviewer is named per item (D = design,
S = structural, T = style).

---

## 🔴 Blockers

### CR-1: CX7 (evidence enforcement) cannot be kept for the effect it is designed to have (D-B1)
**Lines:** 1283–1284, 1346, 1379–1385, 1150–1152

S1 `faithfulness` counts only pairs both runs report `found` (`compare.py:314,329-330`). A dropped unfaithful value
leaves the population; it is not a win. Amendment b only removes the `extraction_found` loss; a dropped faithful
value on a gold field still counts as a loss. So the filter can only produce losses or nothing; any win comes from
re-rolls caused by the owner's new wording. Concepts brief item 13 warned of this ("faithfulness can hardly win").
CG4 (faithful share) would rise, but S1 cannot keep the change that raises it.

**Recommendation:** (a) mirror amendment b: a reference unfaithful `found` value the candidate drops counts as a
faithfulness win; or (b, preferred) run enforcement as an offline post-filter on CF's saved outputs (brief item 22):
wins = unfaithful values dropped, losses = faithful values dropped; deterministic, no cluster run, no owner
enforcement prompt. Add the post-filter to Alternatives with its trade-off. *Same as Stage 5 ZO-1 / IC-2.*

### CR-2: CX6 has a faithfulness guard the selected judge cannot measure (D-B2, S-M3)
**Lines:** 1309–1321 (esp. 1316), 1345, 1150, 1483–1484

Line 1316 keeps the 16k judge selected; full-paper contexts (~23k tokens) exceed it; its guard raises
`PromptTruncatedError`, which nothing catches. If `eval-compare` runs without those judgments, S1 prints "not
measured" and skips the guard (S1 lines 236–237): CX6 could be kept with no faithfulness check. If kept, CX7, CG4,
unseen papers and Sonnet all read full-paper contexts. `calibration_v1` holds only short contexts, so re-calibrating
the 32k judge on it does not test long-context judging. The NFR memory check (1483) covers only eval steps; a kept
CX6 makes the pipeline load the 32k model with no check.

**Recommendation:** if CD2 queues CX6, the 32k judge becomes the selected judge before CX6 runs (`eval/judge.json`
switched, reference re-judged under S3); the comparison refuses rather than skips when faithfulness is the guard.
State the short-context calibration limit as a risk, and what happens to the memory check in production. Structural
offers the minimal form: one clause on the CX6 row, "judged, with its reference, by the 32k judge calibrated in CD2",
paid for by cutting the "S2 and S3 apply as written, except…" sentence (CR-N1). *Same as Stage 5 ZO-2; Stage 6 M2.*

---

## 🟡 Majors

### CR-3: No Risks and Mitigations section (S-B1, D-M6)
**Lines:** missing between 1474 and 1477 (Part 2 has one at 663–675)

The standard requires failure modes with mitigations. Handled inline: GPU check (1483), CF retry (1366–1367),
full-paper fallback (1314), missed-goal rule (1162). Unmitigated:
- the 32k judge fails re-calibration (1311): CD2 and CX6 have no faithfulness judge;
- the shared GPU never has enough free memory for the 32k models;
- the scaffolding does not reproduce 10/29 (CG1 gates everything);
- a large placebo movement (≥ 5) makes every candidate unkeepable via `keep_threshold`;
- the offline screen disagrees with the cluster run;
- gold leakage: the owner writes CX3 queries and the evidence prompt while seeing the gold, and the oracle lists
  wrong fields "for the evidence prompt" (1304); the brief's item 10 mitigation (commit query text first, keep it
  topic-independent) was dropped;
- long-context judging not covered by calibration (CR-2);
- model swap cost: with `OLLAMA_MAX_LOADED_MODELS=1`, a kept CX6 swaps models in every real run, hidden by the eval's
  warm-up (1481);
- the unseen-paper check rests on one judge and no correctness.

**Recommendation:** a 5-row table in Part 2's format (Risk | Effect | Mitigation | Where). Pay with cuts: Overview
items 1–6 (1095–1106) shortened to two sentences (D), or the cuts in CR-5 / CR-9 (S, T).

(Structural rated this Blocker as a standard-compliance gap; the design critic rated it Major. Kept as Major here
because the blocking risks themselves are already Blockers CR-1 and CR-2.)

### CR-4: The placebo threshold is applied to a metric with no noise (D-M2)
**Lines:** 1289, 1323–1327, 1331–1335

Movement is measured on correctness; `keep_threshold` then raises the bar for `prompt_recall`, which is deterministic
and computed offline. The noise that can flip a decision hits the guards (faithfulness, `extraction_found`), whose
"worse" stays at 2; their placebo flips trigger nothing. The oracle (+2, 1303) and CD2 (+2, 1318) rules are read
before any noise is measured. How amendments c and h combine for a faithfulness target is ambiguous.

**Recommendation:** apply `keep_threshold` only to LLM-dependent targets; state that for retrieval candidates the
cluster run checks only the guards; state what a guard flip ≥ 2 on the placebo triggers (at least a `decisions.md`
row, like A3's tripwire); state the c + h combination. *Same as Stage 5 IC-3; Stage 6 M8.*

### CR-5: The uncalibrated correctness judge decides most choices, with no risk statement or alternative (D-M3)
**Lines:** 1146–1149, 1173, 1288, 1290, 1302–1304, 1318–1319, 1325

Called report-only, correctness decides five things: oracle rule, CD2 rule, CX6 keep (i), CX7 guard (g), placebo
threshold. "Correctness on the oracle minus correctness on the reference" (1302) is undefined: paired S1 net (which
leaves out newly found fields, exactly what retrieval fixes) or an absolute count out of 29?

**Recommendation:** define the oracle and CD2 numbers as absolute correct counts out of 29, with the paired count
beside; whenever correctness decides a comparison, the owner reviews only the flipped fields (usually < 10);
add "calibrate correctness (backlog #49)" to Alternatives with its trade-off. *Related: Stage 5 ZO-4, IC-4.*

### CR-6: The shared `extractions` table would store review-dependent values (D-M4)
**Lines:** 1369–1374, 1491

Plan section 6 (plan_v2 line 154): "Shared extractions hold only fields that do not depend on the review." The
extraction prompt puts the review's research question before every field (`extraction.py:73-75`), and 1491 concedes
the t2 task values restate it. Rows keyed by (paper, field, model, prompt version) let a second review overwrite the
first's values.

**Recommendation:** choose and say which in C5: (a) the owner's v2 prompt keeps the research question for
`relevance_to_research_question` only (moves the 1491 bullet into CF; CF then carries two changes, needing an explicit
owner exception); or (b) state that the table breaks the plan rule until that change lands. *Stage 5 ZO-5 proposes
moving the table to Block B instead.*

### CR-7: "Every `found` value has evidence" has no validation rule and three match scopes (D-M5, T-M2, S-N4)
**Lines:** 1153–1155, 1358–1363, 1376–1377, 1381–1383

No rule for a cited `block_id` that was not sent, a missing id, or a quote not in the cited block; then
`evidence_page` and `evidence_ordinal` cannot be filled. Scope differs: CG5 "sent context", C5 "cited block", C6 "any
sent block" (separate `src` matcher). Hyphen rule also differs: "word for word", "line-break hyphens",
"hyphenation".

**Recommendation:** constrain `block_id` to sent ids in the schema and say what an invalid or missing citation
becomes; one scope (cited block) and one matcher phrase everywhere, defined once in C5; a shared fixture so the `src`
and `eval` matchers cannot drift; say what the block does if CF is rejected twice (for example CX7 cancelled,
experiments in v1 format). *Same as Stage 5 IC-7; Stage 6 M10.*

### CR-8: The full-paper fallback is decided after a wasted call; its place in `src` is unstated (D-M1)
**Lines:** 1313–1315, 1345, 1252–1253

The guard checks after the call (`src/llm/ollama.py:176-187`), so the oversize paper costs a full truncated 32k call
first, and its time lands in the latency gate. As a `src` setting, the builder runs in `document_processing_node` but
the error surfaces in extraction, splitting the decision across two nodes. The guard also trips on prompt plus
completion, so a paper that fits with a long answer also falls back.

**Recommendation:** decide the mode before the call, in the builder, with a conservative character-based estimate;
keep the guard as a backstop that counts as an error; say whether a failed attempt's time counts. One sentence.
*Same as Stage 6 M4.*

### CR-9: Rejections attributed to "the author" without a link; three reasons restate the choice (S-M1, T-M5)
**Lines:** 1424, 1431, 1438, 1445, 1452, 1456, 1461, 1466, 1473

The standard forbids pinning a rejection on a maintainer without a link. A, B, C give the chosen design as the reason,
not the trade-off; I cites "author's clean-code rule" unlinked. F, G, H have no Pros/Cons; I has no Pros. The rest of
Part 3 says "owner", not "author". Part 2 (499–501) solves this with one linked intro line.

**Recommendation:** one intro line linking the 2026-11-29/30 `decisions.md` rows and the brief; delete the nine
"Rejected by author (…):" prefixes (net cut); rewrite A–C reasons from their Cons. Style adds: F, G, H can shrink to
one line pointing at the matching Non-Goal.

### CR-10: "Decision N" references cannot be resolved (S-M2, T-M5, D-N1)
**Lines:** 1079, 1157, 1255, 1282–1292, 1296, 1306, 1312, 1315, 1326, 1351, 1384, 1398, 1406, 1408

The numbers are items of the concepts brief's "Key Decisions & Staging" list (brief lines 252–309), but the header
points to `decisions.md`, whose rows are dated, not numbered. The C2 Source column mixes "decisions 1, 13",
"decision 6a", "evidence answer, 2026-11-30", "owner decision 2026-11-30"; "evidence answer" is never explained.

**Recommendation:** one sentence after 1081: "decision N" is item N of the brief's Key Decisions list, each also a
dated `decisions.md` row; one citation form in every Source cell. *Same as Stage 6 N1.*

### CR-11: Facts stated two or three times (T-M1, S cuts)
**Lines:** 10/29 at 1097/1141/1264/1273; CG1 exit check 1139–1142 vs 1264–1266 (and 1657); render test 1236 vs 1266;
order rationale 1101–1102 vs 1349–1350 (and Overview 1095–1106 vs C4 1348–1352); placebo timing 1324 vs 1348; 2.9 s
1131 vs 1456; re-measured timing 1246 vs 1482; recall depth 1255 vs 1292; token chunking 1169–1170 / 1306–1307 / 1468;
Non-Goals 1166–1170 vs Alternatives F–H 1454–1468; off by default 1331 vs 1486; matcher rules 1376–1377 vs 1382;
token-budget builder 1445–1446 vs 1493.

**Recommendation:** C1 exit check → "Exit check: CG1." plus the render-test sentence only; drop "On the reference it
gives 10/29" at 1273; drop the C4 order paragraph except the CX6 "two changes" sentence; one place for the Non-Goals
/ F–H reasons; drop the last sentence of 1482, the "defaults off" clause in 1486, the backlog sentence in 1445–1446.
Saves about 15–20 lines; pays for CR-3.

---

## 🟢 Nits

| ID | Source | Lines | Finding and fix |
| --- | --- | --- | --- |
| CR-N1 | S | 1083–1084 | "S2 and S3 apply as written, except that the judge reads `context.json`" suggests an undeclared S3 change (S3 lines 317–319 already cover it). Cut the clause. Out of range: Overview line 38 still says "two parts"; Part 3 is H2 while Parts 1–2 are H3. Fix line 38 or accept; do not re-level (anchors). The paragraph also cites S1–S3 and C1 before the Overview explains them (T). |
| CR-N2 | S | headings, 1493 | Repeated H3 names get `-1` anchors; Alternative letters A–I repeat Part 2's, so 1493's "Alternative D" is ambiguous. Rename CA–CI. |
| CR-N3 | S | 1207–1222 | Diagram column labels contradict the src/eval boundary (extraction LLM, store node, `extractions` sit under "eval harness"). Tag boxes src/eval. |
| CR-N4 | S, T, D | 1158–1160, 1389–1390, 1398 | CG7 "fields" vs C7 "`found` values"; "about 5" vs a rule fixing exactly 5; the unseen half of CG7 has no pass bar (rename "reported" or set a bar). |
| CR-N5 | S | 1189–1200 | CUJ 3 omits that the placebo may write `keep_threshold`; CUJ 2 omits run/judge steps and the reject-then-revise path. |
| CR-N6 | S, T | 1166–1175 | Non-Goals bold leads end three ways; 1167 reads as if bge is current (MiniLM is). "Heavy retrieval work" → "Retrieval steps with a high latency cost". |
| CR-N7 | S, T | 1241, 1273–1274 | `phase1.py:169-171` has no path (`eval/harness/adapters/phase1.py`); "F6" unlinked (`docs/findings.md`). |
| CR-N8 | D | 1207–1227, 1231 | Name where the block type lives: if in pipeline, `src/llm/prompts` would import pipeline, breaking layering. Put it in `llm` or `db/records`. |
| CR-N9 | D | 1252–1254, 1275–1276, 1333 | Instructor sums prompt tokens across retries (Block A, A1): record the last attempt's count; name the offline token estimator for `RETRIEVAL_ONLY`. |
| CR-N10 | D | 1243–1245, 1344 | The query prefix reads as a second CX5 setting; derive it from the model name. Key the query-embedding cache by (model, query style). |
| CR-N11 | D | 1373, 1403–1406 | `store_node` and `extraction_concurrency` are never run by the eval (`phase1.py:192` calls extraction directly), against Alternative A's rationale. State that only unit tests cover them. *Stage 5 ZO-5.* |
| CR-N12 | D | 1256–1258 | Say the backfill keeps `pipeline-k2`/`-k3`'s own top-k, not a fixed 5. |
| CR-N13 | D | 1391 | The unseen-paper command is missing from C9's clean-up; reuse `eval-run` with a paper list or list it. *Stage 5 ZO-8.* |
| CR-N14 | T | 1091, 1117, 1126, 1128, 1241, 1266, 1303, 1430, 1148/1151 | Idioms for non-native readers: "not in front of the model", "works against", "by construction", "re-rolls", "goes", "pins the v1 render" (clashes with CX1 pinning), "the most retrieval can buy", "make no sense", "read beside". Rewrites given in the raw report (style M6). |
| CR-N15 | T | 1124–1126, 1150–1152, 1252–1258, 1270–1272, 1309–1316, 1331–1336; 1095, 1101, 1111, 1113/1466, 1148, 1301/1314/1340, 1334, 1351–1352, 1383, 1405, 1422, 1433–1438 | Long clause-packed sentences (split; CD2 prerequisites as a list; `prompt_recall` as three steps); "a guarded fix" undefined at first use; "the 23 fields it misses" (say per-field); "ends" vs "cut tail"; "real target" → "main target"; name the limitations-only rule instead of "line 129"; drop "a few seconds", "exactly", "small", "fastest to write"; "its row says so" — which row; "Real run time" → wall-clock; split Alternative C into two. |

Style KEEPs: the "only 1 gold quote starts in such an end" qualifier (1113–1114), "a net gain of 2 can come from one
paper" (1132–1133), the GPU figure (1484), the "no gate" note (1406).
