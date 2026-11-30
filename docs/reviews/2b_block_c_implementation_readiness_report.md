# Phase 2b Block C — Stage 9, Implementation Readiness

Target: `docs/designs/phase2b.md`, DetailedRange 1498–1670 (Detailed Implementation Plan, Verification Plan, Open
Questions). Date: 2026-11-30. Standard: `implementation-readiness-standard` (implementation readiness, codebase
details); style persona rules (style). Reading list as in Stage 5, plus `eval/README.md`.

## Reviewer Status

| Reviewer | Status | Raw findings (B / M / N) | Verdict |
| --- | --- | --- | --- |
| `egm-implementation-readiness` | completed | 2 / 12 / 9 | not ready |
| `egm-codebase-details` | completed | 3 / 15 / 6 | not ready |
| `egm-style` | completed | 0 / 6 / 9 | plain and direct; stale claims, open choices, Step 2 density |

Prefix key: R = implementation readiness (IR-n), C = codebase details (B/M/N-n), T = style (M/N-n). Merged below:
**4 Blockers, 16 Majors, 14 Nits.** The Elephant re-checked the code behind every Blocker: `judge.py:361-374`
(calibration writes `judge.json` on a pass), `judge_clients.py:28-33` (no 32k entry), `judge_clients.py:84-85`
(re-raises `PromptTruncatedError`), `src/llm/client.py:43-58` (only `llm.create` is wrapped), `src/llm/fake.py` (no
`create_with_completion`), `src/pipeline/ingestion/retrieval.py:41` (text dedup within a field). All confirmed.

References that check out (C): `phase1.py:169-171`, `extraction.py:129`, `search_chunks` in both repositories,
`embed_texts` and `retrieve_field_chunks`, `rebuild_context` and `joined_runs` in `text.py`, `quote_in_chunks` at
`judge.py:150`, `v1_status` at `phase1.py:60`, `claude_cli.py`, migrations 0001–0002 (0003 is next).

---

## 🔴 Blockers

### IR9-1: Step 4 cannot calibrate or use the 32k judge without changing the selected judge (R IR-1, C B1)
**Lines:** 1569–1579 (C3 1311–1316)

- `calibrate()` writes `eval/judge.json` whenever a judge passes (`judge.py:361-374`); line 1576 says it "is not
  changed". Run as written, the 32k judge becomes the S1 judge for every later comparison.
- `CLUSTER_JUDGES` (`judge_clients.py:30-33`) has no 32k entry, so `eval-calibrate` refuses it.
- `REASONING_EFFORT` (`judge_clients.py:28`) is keyed by the 16k tag; the 32k judge would run at default effort (8,794
  tokens on one item; format failures).
- `eval-judge` judges only with the selected judge (`judge.py:478-492`); scoring (`scoring.py:311-316`) and compare
  (`compare.py:189,197-200`) read only the selected `judge_id`. CD2's numbers would appear in no results file.

**Fix:** add `judge.py`, `judge_clients.py`, `scoring.py`, `compare.py`, `Makefile` to Step 4: the 32k entries in
`CLUSTER_JUDGES` and `REASONING_EFFORT`; a calibrate option that records without selecting (`--no-select`); a
`--judge <id>` override for judging a run and for `eval-compare`; either a `mode == full` paper filter or a statement
that CD2 is read per paper from the printed wins; tests that a no-select pass leaves `judge.json` unchanged. (Shrinks
if the owner takes Stage 8 G2: the 32k judge is then selected on purpose when CX6 is queued.)

### IR9-2: CX6 (Step 8) cannot be built or judged as written (R IR-2; Stage 7 CR-2, Stage 8 G2/G3)
**Lines:** 1625–1626, 1345, 1313–1316, 1573–1575

- After CF the selected judge is 16k; full-paper prompts (~23k) trip its guard, re-raised by `judge_clients.py:84-85`
  and caught by nothing.
- No v2 full-paper template: Step 4 creates `v1-full`, CX6 runs in v2 format; no file, version name or author.
- "`context.py` full mode with fallback" puts the decision in the builder (`document_processing_node`) but the signal
  (`PromptTruncatedError`) appears in `extraction_node`. Which node catches it, rebuilds v1 blocks and re-renders, and
  how the failed call's time counts in the latency gate, are unstated.

**Fix:** name the judge for CX6 and its reference (owner, G2); name the v2 full template, version and author; one
fallback mechanism (G3(c): "fits" decided in the builder from a character estimate before the call; the guard is a
backstop counted as an error).

### IR9-3: `create_with_completion` in the extraction node bypasses retries and the guard re-raise, and breaks the fake profile (C B2)
**Lines:** 1527 (and 1249–1250, 1553)

- `get_llm` wraps only `llm.create` with `_with_retries` (`client.py:43-58`): `INSTRUCTOR_MAX_RETRIES=2` and the
  re-raise of `PromptTruncatedError` out of `InstructorRetryException`. `create_with_completion` bypasses both: the
  reference's retry count changes unnoticed, and Step 4's fallback would see `InstructorRetryException`, recorded by
  `EXTRACTION_ERRORS` (`phase1.py:57`) as an extraction error, not a fallback.
- `FakeLLM` (`src/llm/fake.py:36-51`) has no `create_with_completion` and no usage: the e2e golden test,
  `test_extraction_node.py` and `test_run_dry.py` fail.
- Where the token count goes is unstated; if it enters the node's result, `extracted_papers` in the golden file
  changes too, contradicting "only the state key changes".

**Fix:** add `src/llm/client.py` (wrap `create_with_completion` the same way) and `src/llm/fake.py` (usage stub) as
Modify; state the return shape; reuse or move `reported_prompt_tokens` (`phase1.py:85-95`), which already does this
call.

### IR9-4: Step 2's file list misses call sites, tests and fixtures the step breaks (C B3, R IR-5)
**Lines:** 1517–1553

A write allowlist built from Step 2 would stop `make test` from passing.
- Code: `eval/harness/truncation_check.py:12,61-72` and `eval/gold_build/freeze_search.py:8-29` import
  `Phase1Adapter`, `extraction_messages`, `reported_prompt_tokens`, `SEARCH_*` from `phase1`; `run.py:295` default
  `--adapter phase1`; `run.py:155-161` passes `list[RetrievedChunk]` from `retrieve` to `extract`;
  `calibration.py:161,216` uses `rebuild_context` (and `remove_quote_holders` works on field and rank); `AGENTS.md:177`
  documents `ADAPTER=phase1`.
- Tests: `test_judge.py:11,26,67-75` (`rebuild_context`, `phase1.extraction_messages`); `test_truncation_check.py`,
  `test_gold_build_search.py:22`; `test_run_dry.py:101,121-131,144` (adapter name, exact output file list);
  `test_calibration.py:99`; `test_scoring.py`; `tests/e2e/test_fake_pipeline.py:45`,
  `tests/integration/test_duplicate_doi.py:44` (`retrieved_chunks_by_field`); `test_text.py`.
- Fixture: `tests/fixtures/eval/runs/complete/` has no `context.json`; every judge, scoring, compare and calibration
  test that copies it fails once those modules read it.

**Fix:** list each as Modify (fixture `context.json` as Create) with the intended change. Most of the rename fallout
disappears if the owner cuts the `phase1` → `pipeline` rename (Stage 8 G10).

---

## 🟡 Majors

| ID | Source | Lines | Finding | Fix |
| --- | --- | --- | --- | --- |
| IR9-5 | R IR-3, C M6 | 1532–1538, 1561, 1575, 1603; C1 1252–1254 | Adapter contract and `context.json` data flow undefined: blocks come from `retrieve`, tokens from `extract`; `mode` is known only in `extract` after a fallback; `prompt_tokens` has two sources; `extract`'s new signature not given; the oracle's `retrieve(paper_key, pages)` receives no gold. | Give signatures: `retrieve -> Retrieval(blocks, ranking)`; `extract(paper, blocks, topic) -> ExtractionOutput` with `prompt_tokens` and `mode`; `run.py` assembles `PaperContext`; one token source; prompt characters via `_message_characters` (`ollama.py:166`); the oracle loads gold in its constructor. |
| IR9-6 | R IR-4, C M2, M3 | 1519–1526, 1532; C1 1248–1250 | `ContextBlock` in `src/pipeline` consumed by `src/llm/prompts` breaks layering (`architecture.md:37-38`). `retrieved_chunks_by_field` today sits per paper in both `paper` and `paper["paper"]` (`ingestion/node.py:149-153`), not top-level; a top-level key fails `V1_STATE_KEYS`; JSONB storage (`api/main.py:64-66`) and the memory repository's JSON round trip reject dataclass/pydantic objects. A second `ContextBlock` in `eval/harness/records.py` has no stated relation. | Define the block type in `src/llm/prompts` or `src/db/records` (or the renderer takes dicts); `context_blocks` per paper, in both places, as JSON dicts; state that eval keeps its own copy and the adapter converts. |
| IR9-7 | R IR-17, C M4 | 1519–1520, 1547–1548; C1 1234–1236 | "Byte for byte" fails unless the v1 layout keeps two current behaviours: text dedup within a field (`retrieval.py:41`, tested at `test_phase1_adapter.py:232-235`) and distance ties broken by ordinal (`repository.py:210`, `memory_repository.py:179`). Position-based `rank_chunks` guarantees neither. | State both rules for `rank_chunks`/`build_context`; add both to the test list. |
| IR9-8 | R IR-7; T M2 | 1554–1555, 1657–1658; C1 1245–1246, 1252–1258 | Scaffolding exit ambiguous. Does the `CS` run (label never defined) become the reference? If yes, every later comparison is against a re-rolled run, not the CG1 run; if no, its timing is unused (amendment e reads the reference's screening time). Backfilled runs have no Ollama token counts (must be null). CG1 checks only the backfill, which proves scoring, not the new `build_context`/`rank_chunks` path. | Say which (or cut `CS` with the cache, G10); say tokens are null for backfilled runs; add an exit check: `RETRIEVAL_ONLY` on the 6 gold papers must give blocks equal to the backfilled reference's (no LLM; catches IR9-7). |
| IR9-9 | R IR-6, C M5 | 1537, 1545, 1606–1609; C4 1331–1335 | `RETRIEVAL_ONLY` named but not designed: `run_eval` always checks models, screens twice and writes files `score()` needs (`scoring.py:66-73`); `eval-compare` refuses incomplete runs; no Ollama tokens without a call. Step 7 screens candidates whose code is written in Step 8. | Define: retrieval plus `context.json` only, no screening or model check, output `<outputs>/<run>-retrieval/`; a small compare path printing `prompt_recall` wins, losses, win papers; tokens from `tokenizer_prompt_tokens` (`truncation_check.py:42-48`); each candidate's screen at the start of its own Step 8 entry (G11). |
| IR9-10 | R IR-8 | 1542–1543, 1551–1552; C2 1284, 1287, 1289 | Compare amendments untestable without formulas: c + h for a faithfulness target (`max(keep_threshold, 2 + repeat)` or `keep_threshold + repeat`?); `--fix` with no `TARGET` while `--target` is `required=True` (`compare.py:178`) and the Makefile always passes it; `Reference` has `extra="forbid"` (`compare.py:56`) so `keep_threshold` needs a field with default 2. | One sentence per item in C2. The c + h question disappears if CX7 goes offline (G1, G5). |
| IR9-11 | R IR-16, C M1 | 1539, 1547–1551 | Two tests compare against things that no longer exist: "backfill equals `rebuild_context`" (deleted in the same step); "render identical to a stored v1 prompt" (no fixture named, no capture step). | Name frozen fixtures (for example `tests/fixtures/v1_extraction_prompt.txt`, an expected context list); capture them first, from v1 code, before deleting it. |
| IR9-12 | R IR-9, C M9 | 1584–1589, 1596; C5 1358–1363 | v2 output schema shape open (nested `FieldAnswer` or flat keys; nullability when `not_found`; `block_id` validated against sent ids?) — the owner's JSON example must match the agent's schema. Consumers missing from Step 5: `src/ui/app.py:232-243` (renders fields as strings), `tests/fakes.py:41-50` (canned answer must cite a valid id), `tests/integration/test_restart.py:108` and `test_prompts.py:8` (assert `"v1"`), `v1_status` tests (`test_phase1_adapter.py:60-95`). Invalid/missing id and quote-not-in-block cases unhandled. | State the schema in C5 (for example `FieldAnswer{status, value, block_id: str \| None, quote: str \| None}`); add the consumers; add G9's evidence definition. |
| IR9-13 | R IR-10, C M8, T M3 | 1590–1595; C5 1369–1374 | `extractions` table and `store_node` underspecified: file left as "`src/graph/nodes.py` **or** `src/pipeline/store/node.py` (Create)" though `nodes.py` exists; no column types, nullability, unique constraint, enums, indexes, `ON DELETE`; `store_node` needs `paper_id`, which `extracted_papers` lacks (`extraction/node.py:31-40`); graph edge (`extraction_node -> END`, `graph.py:49`) and `current_step` unstated; "upserted" vs append-only and two vs three statuses (Stage 8 NF-1). | If kept in Block C: a short column table, one node path, `paper_id` put on the paper dict in `document_processing_node`. If deferred (G6): remove the bullets. |
| IR9-14 | C M7, T M4 | 1569–1579, 1617, 1625 | Prompt versions and model choice open: how the 32k extraction model is chosen (`EXTRACTION_MODEL` env or adapter; `provenance()` and `run.py:227-233` read settings); `v1-full` needs its own constant (`test_prompts.py:6-8` asserts every version is `"v1"`); CX1's new `PROMPT_VERSION` after v2; "line 129" will not exist after the owner's v2 rewrite (also 1301, 1313, 1340). | Name the selection path and each version constant; name the rule ("limitations-only rule"), not the line. |
| IR9-15 | R IR-11, C M13 | 1561–1563; C3 1299–1301 | Oracle swap rule ambiguous: two chunks → 6 blocks, or ranks 4 and 5 replaced? A quote crossing a page cannot be found by `joined_runs`; sections with fewer than 5 blocks; how "not in that field's section" is computed. | "Nothing else changed" argues for 6 blocks; a page-crossing quote → no swap, recorded as a boundary miss (feeds the CD1 chunking rule); `prompt_hit` restricted to the field's blocks. |
| IR9-16 | R IR-12 | 1617, 1621–1622; C4 1340, 1343 | CX1: position, heading and separator of the `front` section, version value, limitations-rule wording. CX4: BM25 tokenization, variant and parameters, query text (keywords or CX3 questions if kept), vector-ranking depth fed to RRF, tie order. Each changes the measured result. | One line each. |
| IR9-17 | R IR-13, C M10 | 1645–1647; C7 1389–1399 | Unseen papers: `run.py` extracts only gold papers with a SHA check (`run.py:122-127,249-251`); `judge_run` indexes `extraction[gold.paper_key]` (`judge.py:258-259`) → `KeyError`; PDF source and "retrievable" undefined; an `eval/` module running the pipeline outside `adapters/` breaks `architecture.md:39-42`. Sonnet: prompt author, response schema, how omitted values count in the 80%, `make eval-confirm` args; if the Sonnet prompt enters `prompt_sha()` (`judge_prompts.py:73-82`) the selected judge is rejected (`judge.py:480-483`) and every cache key changes. | One route (G13: `eval-run` with a paper list, plus a gold-free judge path); list `run.py`, `judge.py`, `Makefile` changes; reuse `freeze_paper` (`extraction_prepare.py:75`); keep Sonnet outside `prompt_sha`; name its module and target. |
| IR9-18 | C M12 | 1381–1383, 1632–1633 | The `src` evidence matcher is not defined against `quote_in_chunks`, which splits at ellipses and sentence ends and accepts spans across two chunks (`judge.py:137-161`); test list omits these; CG5 scoring would import from `judge.py`. | Move `squash`/`quote_in_chunks` to `eval/harness/text.py` (the Block A pattern), or one `src` matcher eval imports (Stage 8 NF-6); either way, state the cases and test them. |
| IR9-19 | R IR-14, R IR-15, C M11, T M1 | 1506–1515, 1542, 1662–1666 | The plan predates the Stage 5–8 dispositions, so "Open Questions: None" is wrong; ten owner decisions change which steps exist (Step 9 still runs a cluster CX7 that cannot be kept). Step 1 lists work already committed in 8440325 (title, S1 notes a–i, decisions rows, plan goal, backlog #55) and says "a to h" where i exists; line 1666 itself says the decisions are recorded. | Replace "None" with the pending owner decisions; Step 1 → "Done in 8440325"; rewrite Steps 2–11 after the owner answers; re-run Stage 9 on the result. |
| IR9-20 | T M5, T M6, R IR-23 | 1517–1557, 1657, 1659 | Step 2 is ~40 lines of semicolon chains touching ~30 files, repeating C1/C2. Verification criteria not checkable: "10/29" names no metric; "each run complete" undefined; "one run within 174.48 s" names no run. | Split Step 2 into 2a (`src` builder, repository, render; golden updated) and 2b (`context.json`, `prompt_recall`, amendments, backfill); one clause per file entry pointing to C1/C2; "`prompt_recall` = 10/29 on the reference"; define "complete"; "the final configuration's cluster run". |

---

## 🟢 Nits

| ID | Source | Lines | Finding and fix |
| --- | --- | --- | --- |
| IR9-N1 | R IR-18, C M14 | 1654 | "Golden transcript regenerated only in Steps 2 and 5" is wrong: any kept default flip (CX1–CX5, CX7) changes the fake run. Allow regeneration in any step that moves a default. |
| IR9-N2 | R IR-21, C N1 | 1522 | Key the query-embedding cache by (model, prefix, query style), or tests switching CX3/CX5 in one process get stale vectors. Moot if the cache is cut (G10). |
| IR9-N3 | R IR-22 | 1573–1575 | The `full` section's rendering (no separator, per-chunk separator, page markers) is not given. One line. |
| IR9-N4 | R IR-19 | 1603 | Placebo: are block ids renumbered after reversing (v2 renders ids)? Blocks from the builder or from the reference's `context.json`? |
| IR9-N5 | R IR-20, C M15 | 1638–1639 | "A failed paper does not stop the others" is new behaviour (exceptions propagate today, `extraction/node.py:77-80`); say what the state records. Moot if deferred (G7). |
| IR9-N6 | C N2 | 1569, 1576 | "Second attempt record" is wrong: calibration writes per judge id, so the 32k record is the first for that id. The existing Modelfile is `eval/ollama/Modelfile` (no suffix); choose `Modelfile.ctx32k` on purpose. |
| IR9-N7 | C N3 | 1521, 1532 | New home of `RETRIEVAL_TOP_K` (imported by `phase1.py:35` and tests) not stated; state the conversion between the `src` and eval `ContextBlock`. |
| IR9-N8 | C N4, N5 | 1645–1647 | Name reuse: `freeze_paper` for unseen page text, `tokenizer_prompt_tokens` for offline tokens. `Makefile` (`eval-confirm`, unseen target) not listed in Step 11. |
| IR9-N9 | C N6 | 1611–1623 | CX5 is "settings only", contradicting the generic "its code in `src/pipeline/retrieval/`" at 1613. |
| IR9-N10 | T N1 | 1556, 1565, 1580, 1597, 1599, 1624 | "(a few lines in chat, no code tour)" repeated five times after the intro says it; CX5's learning point unbolded; 1599 orphaned by a blank line. Keep "**Learning point:** <topic>". |
| IR9-N11 | T N2, N3 | 1535, 1569–1570, 1579, 1590, 1613–1615, 1640 | Verbless fragments and run-on chains; "(Create, Modify)" over three files. Rewrites given in the raw style report. |
| IR9-N12 | T N4, N6 | 1544, 1553, 1604 | "only the state key changes" stated as checked fact; `keep_threshold` "written" twice (use "updated" in Step 6). |
| IR9-N13 | T N5, N7, N8 | 1560, 1577, 1579, 1603, 1645, 1664–1666; 1264/1554/1657 | Unanchored terms ("the fixed rule", "reading rule row"); compressed Open Questions sentence; CG1 exit check stated three times (keep it in C1). |
| IR9-N14 | T N9 | 1545, 1556, 1565, 1580, 1597, 1599, 1603 | Lines past the ~120-character wrap; 1603 starts with a fragment. |
