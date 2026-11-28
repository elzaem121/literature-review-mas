# Phase 2b Block A — Consolidated review report

Target: `docs/designs/phase2b.md` (870 lines; FeatureRange 1..645, DetailedRange 646..870). Date: 2026-11-28.
Mode: consolidated report (all five stages, no stops, no fixes applied).
Reading list: `docs/plan_v2.md`, `eval/reports/2a_baseline.md`, `docs/architecture.md`, `docs/decisions.md`, and
the linked `docs/reviews/2b_block_a_concepts_brief.md`.

Stage reports, each with full detail:

| Stage | Report | Reviewers | Raw count (B / M / N) |
| --- | --- | --- | --- |
| 5 Initial Zoom Out | [2b_block_a_zoom_out_report.md](2b_block_a_zoom_out_report.md) | zoom-out, inventive catalyst | 0 / 12 / 9 |
| 6 Comprehension | [2b_block_a_comprehension_report.md](2b_block_a_comprehension_report.md) | comprehension | 0 / 9 / 11 |
| 7 Critic | [2b_block_a_critic_report.md](2b_block_a_critic_report.md) | design, structural, style | 1 / 20 / 14 (merged) |
| 8 Intermediate Zoom Out | [2b_block_a_intermediate_zoom_out_report.md](2b_block_a_intermediate_zoom_out_report.md) | zoom-out | 0 / 8 / 3 |
| 9 Implementation Readiness | [2b_block_a_implementation_readiness_report.md](2b_block_a_implementation_readiness_report.md) | implementation readiness, codebase details, style | 3 / 18 / 15 (merged) |

## Overall verdict

- **Feature spec (1..645): sound in direction, but it needs one revision pass before it is final.** It addresses the
  real problems from the 2a error analysis. The Stage 8 reviewer warns that applying every finding would grow it by
  200 to 300 lines and pull Block B, C and D work into Block A. This report follows Stage 8's dispositions: apply the
  items below, defer the items listed as deferred, and drop the items listed as cut.
- **Implementation plan (646..870): not ready.** One defect would make the main new mechanism misfire on ordinary
  runs (A1: the guard reads token counts that are summed across retries). Another would crash the eval in the case
  the guard exists to catch (A2). The judge and calibration steps leave file formats and the selection flow to the
  implementer.

Line numbers below refer to the unedited design.

---

## 🔴 Blockers (fix before implementation starts)

| ID | Action | Where |
| --- | --- | --- |
| A1 | **Guard reads per-attempt tokens.** Instructor adds `prompt_tokens` across retries and writes the sum back (confirmed: `instructor/v2/core/usage.py:27,42`). Run the check on each attempt's raw response, through the `completion:response` hook or a wrapper on the underlying OpenAI `create`. Add a test: one reask at 9,000 tokens must not raise. Also check `prompt + completion` against `num_ctx`, so a long output can't overflow silently. | A1 per-call guard (372–379), item 11 |
| A2 | **Guard error becomes a failed call, not a crash.** Declare `PromptTruncatedError(RuntimeError)`, add it to `EXTRACTION_ERRORS` in `eval/harness/adapters/phase1.py` (add the file to Step 2), and add a test. Connection errors and timeouts leave the run `incomplete`. | CUJ 3, A1, items 11, 21–22 |
| A3 | **Make calibration one judge per call, with defined files.** `--calibration --judge <id>` runs one judge. There is one prompt SHA per judge, frozen before it sees the owner labels. The one revision is for format failures only. `judge.json` is written only on a pass, and the report says how many judges and prompts were tried. Define the formats of `labels.csv`, the item files, `key.json`, `judge.json`, `Judgment`, judgments-on-disk and canonical JSON. Give the prompt texts, or the sentences they must contain. | S3 (303–341), A4.4–5, items 39–45 |
| A4 | **Rewrite the Alternatives rejection reasons.** Add one header line linking the 2026-11-28 `decisions.md` rows and the brief's "Alternatives Weighed". Each reason becomes the deciding trade-off, mostly by promoting its Cons line. Name the review behind M and P. Delete K, P and V, which repeat the Non-Goals. Split R. | Alternatives (454–606) |

## 🟡 Major (fix in the same revision)

### Decision rule (S1)
| ID | Action | Where |
| --- | --- | --- |
| A5 | Add about 5 definition lines: "guard" means every target-or-guard row except the target; `correctness` and the gates are outside rule 2; a guard that is not judged is skipped; a target that is not judged is refused. Verdicts: `keep` means all three conditions are met, `reject` means a gate failed or a guard got worse, `no change` covers everything else. Only `keep` moves the pointer. | S1 (200–254), item 25 |
| A6 | Add one note handing three things to Block C, to be settled with a `decisions.md` row before its first extraction experiment: (a) whether dropping an unfaithful guess counts as an `extraction_found` loss; (b) how judge disagreement affects a faithfulness win; (c) the recall depth if top-k changes. Add one line on why the eval.md repeat-run link was dropped. | S1, Alternative J |
| A7 | Add a noise tripwire: any gold-include flip, or 2 or more flips on any metric, in A3 means Block A does not close until a `decisions.md` row sets the response. Define a flip as "not the same in all three runs", and give the populations it is counted over. | S1 threshold note, A3 |
| A8 | Each kept row also records `eval-compare BASE=<frozen baseline>` for information. Fix the Cons of Alternative G. | S1, Alternative G |
| A9 | Fill in the compare details: the failed-calls gate counts `screening_1` failures plus extraction errors; latency comes from `score()` or the results file; say what happens before a budget exists; `judge: str \| None`; the allowed TARGET values; make the two scoring helpers public; digests are keyed by tag. Add tests for the failed-calls gate, the latency gate, the faithfulness population, the report-only `correctness`, and the `BASE` default. | items 25–28 |

### Context guard and Ollama helpers (A1)
| ID | Action | Where |
| --- | --- | --- |
| A10 | Move `check_models` and `OllamaCheckError` into `src/llm/ollama.py` along with the other helpers, listing every constant that moves. Use one error class tree, `OllamaContextError(RuntimeError)`, with the eval class as a subclass. Check `/api/tags`, then `/api/show`. Run it **before** `precheck_models`. State the API message with its prefix. Say where the `test`-profile skip lives. | A1 helpers, items 10, 12–14 |
| A11 | Specify the guard wrapper: `max_retries` passes through, plus the `model` and `role` sources and `context_length_for(...)` with a `to_thread` fallback. The guard is off when `num_ctx` is unset or `MIN_CONTEXT_LENGTH=0`, and that setting is called a debug switch. Move the Instructor mechanics out of the Technical Plan into Step 2. | A1, item 11, Rollback NFR |
| A12 | Add one cluster probe: an oversized prompt sent twice (the second call hits the cache), and the guard fires both times. Record `ollama_version`. Rewrite CUJ 3 as a configuration error. Write one exact error template in A1 and have CUJ 2 and CUJ 3 quote it. | G1, CUJ 2–3, verification |
| A13 | `ollama_models`: give the digest source and match rule (or pin the full digest), the exact create command, how `num_ctx` is read, the `models.txt` grammar, the runner signature and the exit codes. | items 17–18 |
| A14 | List the tests that break: `test_run_dry.py` (140–144, 162, 184, fixtures at 83 and 333), `test_phase1_adapter.py` (100–105, 117–119), `test_truncation_check.py` (104, 131), `test_llm_client.py` (47–63), and `test_settings.py`. | items 21–22 |

### Model identity
| ID | Action | Where |
| --- | --- | --- |
| A15 | Define identity as (base digest, Modelfile SHA). Use it in the cache key, `judge.json`, `models.txt` and `RunProvenance`. Keep the derived digest for information only. `eval-compare` gives one warning when identity or `ollama_version` differs. Define it for the Ollama judge only. | S3 cache (326–331), judge table, compare warning |

### Judge and calibration (A4)
| ID | Action | Where |
| --- | --- | --- |
| A16 | Rewrite G5 as "passes the S3 calibration gate (including at least 4 of 5 hard values); no item pairs a baseline value with its own baseline context". Add a `decisions.md` row. Add section pointers to all goals. | G5 (74–76), Alt L, item 43 |
| A17 | `phase1-k2`: filter `rank <= 2` in a subclass adapter that reports `retrieval_top_k: 2`. Make no change in `src/`. State the run command and whether its results file is committed. | A4.2, items 35–37 |
| A18 | Name the judge tags. Replace `families.py` with `BARRED_PREFIXES` plus a judge allow-list, checked against `provenance.models` only. Build `OllamaJudge` only, with no protocol. The judge client applies `check_prompt_fits` and the context-length check. State in S3 that a context over 16k can't be judged and is Block C's limit. Narrow the "8,860 tokens" claim to the 6 gold papers. Add the Non-Goal "judging or guarding contexts over 16k; Block C". | S3, items 34, 38, 40 |
| A19 | Specify top-up (leftover leave-one-out first, then perturbations; triggered by unfaithful < 8 or hard < 5), the seed, the perturbation rule, the swap pairing, the counts per kind, and the threshold rounding. Add the `gold_dir` parameters. Keep the context rebuild outside `phase1.py`, and use `quote_on_page` over `joined_runs`. Add `score(judge_file=...)`. Delete the co-residence sentence at 417–418. | A4.1–4, items 41–44 |

### Noise and latency
| ID | Action | Where |
| --- | --- | --- |
| A20 | Drop `noise.py`. Get the flips from `eval-compare` on the baseline pairs, and write the budget from the three results files. Apply S2's one retry to the per-experiment latency gate as well. Describe the per-run `latency_budget_s` as "the run's latency estimate" in prose only, with no code rename. | A3, S2, items 30–32 |

### Document structure and plan text
| ID | Action | Where |
| --- | --- | --- |
| A21 | Add a short Risks and Mitigations table (6 to 8 rows pointing to existing sections). Promote Additional Resources and Future Improvements to H2. Replace the settled list at 109–120 with a pointer to the sections and `decisions.md`, and keep the Q1–Q7 table. Fix the Cost NFR (Claude CLI subscription). | 96–126, 610–645 |
| A22 | Overview: add one sentence each for Blocks B, C and D, and link `plan_v2.md`. Add links for the `test`/`local` profiles (and say cluster runs use `local`) and for `<data>` (`eval/README.md`). | 11–29, 181, 364, 705 |
| A23 | Step 1: list only the doc edits still to do. Add `plan_v2.md` 244 and 285, the `architecture.md` Configuration and Layout sections, and eval.md G10. Change Create to Modify. Start each edit item with a verb and say what to write. Fix `make eval-score` at line 783. | items 1–3, 652–690, 783 |
| A24 | Verification plan: expand step 4, split step 6 into sub-steps, give the literal reference ID in step 5, and rewrite the fallback exit at 863–866. | 850–866 |

## 🟢 Nits (apply while editing nearby text)

| ID | Action |
| --- | --- |
| A25 | Use one term each: "truncated"; "faithfulness judge" and "correctness judge"; "selected judge"; say once that the owner and the author are the same person. |
| A26 | Link cross-doc references and backlog `#nn` numbers. Fix the diagram's right border. Remove the second "two parts" paragraph. Make horizontal-rule placement consistent. |
| A27 | Loose wording at 13–17, 33, 53–54, 317, 340, 449, 612 and 242. Cite the laptop measurement for "about 2,050 tokens". Gloss terms at first use (`phase1-k2`, natural and hard, flip). Link eval.md for the gold-set terms rather than adding a glossary. |
| A28 | Plan text: add the `.PHONY` entries and the `eval-calibrate` recipe; list the new targets in the AGENTS.md eval block; use fenced code for wrapped commands; name the bullet rather than giving only line numbers; "one commit per step"; "model not found (404)"; active voice at line 705; the lead-in at 762; make 844 and 848 checkable; give the golden-transcript reason in full. |
| A29 | `search_precision`: keep the table row, but implement it in Block B, and have `compare` print "not measured until Block B". |
| A30 | The judge prompt puts chunks in delimited blocks; add one Privacy NFR line about paper text going into the judge prompt. |

## Deferred, with a note in the design

| Item | Defer to | Note goes in |
| --- | --- | --- |
| IC-M1 abstaining from unfaithful guesses; CR-M5 judge error and threshold; CR-M12(b) recall depth | Block C | S1 note (A6) |
| IC-M2 / CR-N12: the adapter writes `extraction_context.json` | Block C, with its first context-changing adapter | one S3 sentence |
| Pre-call token estimate; per-role `min_context_length`; 32k default `num_ctx` (CR-M3) | Block C | the Non-Goal in A18; at most one line in Alternatives |

## Cut, or sent to the backlog

| Item | Reason |
| --- | --- |
| IC-M7 paired A-B latency ratio | Contradicts the owner's latency budget. Goes to the backlog next to the token-count proxy (line 641). |
| CR-M4 frozen-baseline gate | Contradicts the owner's "compare with the last accepted state". It becomes information only (A8). |
| CR-M8 forced fresh reference on an Ollama version change | Process to decide when it happens. The warning (A15) is enough now. |
| CR-M9 `load_duration` per call | `/v1` does not return it, and the native API was rejected (Alternative B). The latency retry (A20) covers this. |
| IC-M5 pre-designed noise response | Only the tripwire is kept (A7). The cluster scores matched the laptop's. |
| IC-M4 construction-labelled dev set | A3 covers the selection bias at lower cost. |
| IC-N1 KV-prefix argument for Q7; IC-N2 stale-cache test | Q7 matters only if a fallback is reached. The stale cache becomes one clause in A11. |
| CR-N6 heading renames; the glossary | Churn. Links do the job. |

## Needs the owner's decision

Five findings would reopen 2026-11-28 owner decisions: IC-M1, IC-M7, CR-M4 as a gate, CR-M5's threshold, and
CR-M12(b). The plan above avoids reopening them in Block A: A6 records the first three questions for Block C, and
A8 makes the frozen-baseline compare information only. If you want any of them decided now instead, that needs a new
`decisions.md` row.

---

## Traceability matrix

| Action | Raw findings |
| --- | --- |
| A1 | IR-B1 (CD-B1), CR-M2 (D5) |
| A2 | IR-B2 (IR-B1, CD-B2), ZO-M4, CR-M11 (D14) |
| A3 | IR-B3 (IR-B2, IR-M7, IR-M8, CD-M12), IC-M4, CR-M6 (D9), CO-M6, ZO-N3, Z8-5 |
| A4 | CR-B1 (St1, D2, Sy-N6), CR-N1 (St6), Z8-8.3 |
| A5 | CO-M4, CO-M5, CR-M12(a, d) (D15, Sy-M5), IR-M6, Z8-7, CO-N4 |
| A6 | IC-M1, CR-M5 (D8), CR-M12(b), Z8-2 |
| A7 | IC-M5, CR-M12(c), IR-M8 (IR-M12, CD-M8, Sy-M5), Z8-6b |
| A8 | CR-M4 (D7), Z8-6c |
| A9 | IR-M6 (IR-M5, CD-M7), IR-M7 (IR-M6), IR-N5 |
| A10 | ZO-M2, IR-M1 (IR-M1, CD-M1), IR-M2 (IR-N2, IR-M13, CD-M2, CD-N4) |
| A11 | ZO-N5, IC-N2, IR-M4 (IR-M3, CD-N3), CR-M20 (Sy-M10, D16), CR-M18 (Sy-M9) |
| A12 | IC-M6, CR-M1 (D4, D3a), CR-M17 (St12, Sy-M2, Sy-M3), CO-N11, Z8-4 |
| A13 | IR-M5 (IR-M4, CD-M4, CD-M5) |
| A14 | IR-M3 (IR-M2, CD-M3) |
| A15 | IC-M3, CR-M7 (D10), CR-M8 (D11), ZO-N1, Z8-3 |
| A16 | ZO-M5, CO-M1, CO-M2, CR-M14 (St3, Sy-M1, D6), IR-N3 (IR-N7) |
| A17 | ZO-M3, IR-M9 (IR-M11, CD-M9) |
| A18 | ZO-N1, ZO-N2, CR-M10 (D13, Sy-M6), IR-M10 (IR-M9, IR-N6, CD-M10, CD-M11), Z8-4, Z8-11 |
| A19 | IR-M11 (CD-M12), IR-M12 (IR-M10, IR-N4, Sy-M4), IR-M13 (IR-M8, CD-M13), CR-M19 (Sy-M8), CR-M9 (Sy-M7, D12 partial), Z8-8.5 |
| A20 | ZO-M1, IR-M8, CR-N13 (D19), CR-M9 (D12 partial), CO-M3, CR-M18 (latency part), Z8-6a, Z8-8.2 |
| A21 | CR-M13 (St2, D1), CR-M16 (St4), CR-M15 (St5, Sy-N3), ZO-N6, CR-M20 (Sy-M11), Z8-6, Z8-8.1 |
| A22 | CO-M7, CO-M8, CO-M9, CO-N8, Z8-10 |
| A23 | ZO-N7, IR-M14 (Sy-M1, CD-M6, IR-N1), IR-M15 (Sy-M2), IR-M16 (Sy-M3), CD-N5 |
| A24 | IR-M17 (Sy-M6), IR-M18 (Sy-M7), CO-N11 |
| A25 | CR-M18 (Sy-M4), CO-N5 |
| A26 | CR-N2 (St7), CR-N3 (St8, Sy-N5), CR-N4 (St9), CR-N5 (St10) |
| A27 | CR-N7, CR-N8, CR-N9, CR-N10, CO-N1, CO-N2, CO-N3, CO-N6, CO-N7, CO-N10 |
| A28 | IR-N1, IR-N2, IR-N4, IR-N6–N15, CO-N9 |
| A29 | ZO-N4 |
| A30 | CR-N14 (D20) |
| Deferred | IC-M1, CR-M5, CR-M12(b), IC-M2, CR-N12, CR-M3, the IC-M6 pre-call estimate and per-role minimum |
| Cut | IC-M7, CR-M4 (as a gate), CR-M8 (re-reference), CR-M9 (`load_duration`), IC-M5 (response), IC-M4 (dev set), IC-N1, IC-N2 (test), CR-N6 |
