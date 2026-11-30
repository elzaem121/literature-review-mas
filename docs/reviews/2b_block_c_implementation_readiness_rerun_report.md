# Phase 2b Block C — Stage 9 re-run, Implementation Readiness

Target: `docs/designs/phase2b.md`, Part 3 after the owner's ten review decisions (2026-11-30, all "yes") and the
agent's fixes from the [consolidated report](2b_block_c_consolidated_review_report.md). DetailedRange at review time:
lines 1503–1687 (spec 1079–1502). Date: 2026-11-30. Same reviewers and standards as the first Stage 9 run
([report](2b_block_c_implementation_readiness_report.md)).

## Reviewer Status

| Reviewer | Status | Findings (B / M / N) | Verdict |
| --- | --- | --- | --- |
| `egm-implementation-readiness` | completed | 0 / 8 / 13 | not ready as written; each Major one or two sentences |
| `egm-codebase-details` | completed | 0 / 12 / 12 | not ready; one short pass; no statement contradicted by the code |
| `egm-style` | completed | 0 / 2 / 8 | mostly plain and factual |

All findings were fixable without an owner decision. The agent applied them after this run; under the review's
one-re-audit cap there is no third Stage 9 run, so the fixes below are not checked by a fresh reviewer.

## The first run's Blockers and Majors

| First run | Status in the re-run | Note |
| --- | --- | --- |
| IR9-1 32k judge would become selected | Resolved (partly, codebase) | Remaining gaps (scoring with a non-selected judge, `--judge` check) → R-M7/C-M8, fixed |
| IR9-2 CX6 cannot be built or judged | Resolved | |
| IR9-3 `create_with_completion` | Resolved | Tokens counted with the tokenizer in the harness; the LLM call is unchanged |
| IR9-4 Step 2 file list | Partly | 2a alone left the suite red → R-M1, fixed |
| IR9-5 adapter contract | Partly | `build_context` output and `ranking` source → R-M2/C-M2, fixed |
| IR9-6 layering and state | Resolved | |
| IR9-7 v1 dedup and tie rules | Resolved | Codebase confirmed the ordinal tie-break matches `chunking.py:27` and `repository.py:210` |
| IR9-8 scaffolding exit | Resolved | |
| IR9-9 `RETRIEVAL_ONLY` | Mostly | Provenance fields needing Ollama → C-M5, fixed |
| IR9-10 compare formulas | Resolved | |
| IR9-11 fixtures | Partly | Inputs undefined → R-M3, fixed |
| IR9-12 v2 schema and consumers | Partly | Extraction node missing from Step 3 → R-M5/C-M6, fixed |
| IR9-13 `extractions` table | Resolved | Moved to Block B |
| IR9-14 versions and model choice | Resolved | |
| IR9-15 oracle swap | Resolved | |
| IR9-16 CX1 and CX4 details | Resolved | CX1 heading left open → R-N12, fixed |
| IR9-17 unseen and Sonnet | Partly | Run and scoring gaps → C-M11, fixed |
| IR9-18 evidence matcher | Mostly | Inputs undefined → C-M9, fixed |
| IR9-19 open questions, Step 1 | Resolved | |
| IR9-20 Step 2 density, criteria | Resolved | |

## New findings and what was done

Prefix key: R = implementation readiness, C = codebase details, T = style. Merged where the reviewers agree.

### 🟡 Majors (all applied)

| ID | Finding | Applied fix |
| --- | --- | --- |
| R-M1 | Step 2a deletes code the adapter still imports, so `make test` fails at the end of 2a | 2a and 2b are reviewed separately and land as one commit |
| R-M2, C-M2, C-N2 | `build_context`'s output and the source of `ranking` and `mode` are undefined; `retrieval.json` "before dedup" contradicts today's file | `build_context(repository, paper_id) -> BuiltContext(blocks, ranking, mode)`; rank counted after the in-field text drop, as today; `retrieval.json` keeps its meaning; `Retrieval` in `records.py` |
| C-M1, R-N3 | `embed_texts` loses its home when `ingestion/retrieval.py` is deleted | `src/pipeline/retrieval/embedding.py` is created in 2a; CX5 adds only the prefix logic; a rejected CX5 deletes only that |
| R-M3, C-N3 | The two v1 fixtures have no defined inputs; `v1_context.json` did not fit the backfill test | Both captured from `tests/fixtures/eval/runs/complete/retrieval.json`, with title "T" and question "RQ" for the prompt |
| R-M4, C-M3, R-N2 | Token counting may sit inside the timed spans and creates an import cycle; the 32k model's load would be timed | Counter moved to `eval/harness/tokens.py`, tokenizer loaded once, counted after the timed calls; Step 5 adds a warm-up call after screening |
| C-M4 | `context.py` would make scoring import `src` through the adapter | `context.py` (loader, `prompt_hit`; imports only `records` and `text`) and `context_tools.py` (backfill, `compare`; uses the adapter) |
| C-M5, R-N4 | A retrieval-only provenance cannot be valid without Ollama; `timings.json` would fail validation | Empty `ollama_digests`, optional `context_length`, no `timings.json`, no model check |
| R-M5, C-M6 | Step 3 omits the extraction node, yet the UI needs the page | Node stores an `evidence` entry per field beside `rag_extraction`; node test added |
| R-M6, C-M10 | After the judge switch, `judge.json` has no repeat difference, and the frozen baseline has no 32k judgments | CX6 entry: calibrate (cached), then `REPEAT=1` (30 calls), then judge the reference and the frozen baseline |
| R-M7, C-M8, R-N1 | The 32k-judge fallback cannot be built; `--judge` checks nothing; scoring and the Makefile read only the selected judge | `--judge <id>` needs a passed attempt record and checks identity; `--correctness-only`; scoring and compare read a given judge; `JUDGE`, `NO_SELECT`, `ONLY_MODE` in the Makefile |
| R-M8 | "CF rejected twice" has no implementation | C5: revert Step 3 except the matcher; diagnostics in v1; CD2 uses `v1-full`; CX7 dropped |
| C-M7 | Registering the oracle and placebo breaks `test_phase1_adapter.py`'s adapter list | Steps 4, 6 and the clean-up list `__init__.py` and that test |
| C-M9, R-N8 | The evidence matcher's inputs are undefined (any next chunk or the next sent block?) | `has_evidence(blocks, block_id, quote) -> Evidence \| None`; the next sent block with the next ordinal on the same page; split at ellipses only, on purpose unlike the judge |
| C-M11, R-N6 | The unseen run needs a status, a scoring branch, a hash source and a stored pick | `unseen.json` in the gold folder (key, topic, `pdf_sha256`) from `includes_text.py`; status in `records.py`; scoring without screening or timings |
| C-M12, R-N7 | Copying judgments whole into the CX7 derived run makes scoring fail; the provenance mark would be lost | Judgments filtered to the surviving values; mark in `context_settings["evidence_enforcement"]`; Step 9 states the default flip and reference move |
| T-M1 | The `compare.py` bullet restated the amendments and drifted from f and i | "amendments a to i as in C2 (the table is the specification)" |
| T-M2 | Step 8's loop was one dense sentence | Four numbered steps |

### 🟢 Nits (applied unless noted)

- R-N5, C-N5: new `FieldRecord` and provenance fields optional; `context` and evidence sections omitted or "not
  measured" for older runs.
- R-N9: `block_id` and `quote` are `null` for `not_found`.
- R-N10, C-N9, T-N9: `prompt_versions["extraction_full"]`; per-paper version in `context.json`.
- R-N11, C-N4: `ONLY_MODE` limits extraction metrics only; `--target` passed only when `TARGET` is set.
- R-N12, C-N9: CX1's front-section heading, separator and block labels stated.
- R-N13: fewer than 4 candidates allowed; the owner picks if CD1 limits retrieval candidates to two.
- C-N1: `REASONING_EFFORT` keyed by the tag `gpt-oss:20b-ctx32k`.
- C-N6: one `build_messages` in `src/llm/prompts/extraction.py`, used by the node and the adapter.
- C-N7: `includes_text.py` re-applies the fit rule from settings instead of importing the builder.
- C-N8: the raw answer under enforcement is kept in `rag_extraction_raw`.
- C-N10: the calibration builder orders blocks by block id.
- C-N11: the placebo's numbers come from `eval-compare FIX=1`, verdict not used.
- C-N12: general rule that `eval/README.md` and `docs/architecture.md` get an entry in the step that adds a command.
- T-N3 to T-N10: fragments rewritten, Step 6's new value stated, verification "each compared run", Step 1 wording,
  `JUDGE=gpt-oss-20b-ctx32k` written out, the qwen 32k Modelfile named `Modelfile.qwen-ctx32k`, formatting.
- T-N7 (shorter test lists): applied in part. The lists of modified test files became "the tests of each changed
  module", except files outside the step's modules, which stay named because they would otherwise be missed (the
  first codebase review found them that way).

## Residual

- The fixes above were not reviewed by a fresh reviewer (cap reached).
- Part 3 grew from 596 to about 660 lines. The cuts (table, store node, parallel extraction, CX7 cluster run,
  query cache, rename, Future Improvements, Alternatives F–H) were outweighed by the contracts Stage 9 asked for and
  the risk table. This goes against the owner's "pair each addition with a cut" rule; the owner may want to trim
  before implementation.
