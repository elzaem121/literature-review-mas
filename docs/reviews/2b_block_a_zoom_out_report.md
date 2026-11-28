# Phase 2b Block A — Stage 5: Initial Zoom Out report

Target: `docs/designs/phase2b.md` (full file, lines 1..870). Date: 2026-11-28.
Reviewers: `egm-zoom-out` (Zoom-Out Standard) and `egm-inventive-catalyst`, run in parallel in fresh contexts.
Reading list: `docs/plan_v2.md`, `eval/reports/2a_baseline.md`, `docs/architecture.md`, `docs/decisions.md`,
`docs/reviews/2b_block_a_concepts_brief.md`.

Line numbers refer to the design as it stood at review time.

---

## Part A — Zoom Out (simplicity and scope)

Verdict: **passes, with changes.** The context is enough to follow the design, the root problems are addressed, and
the owner's decisions are respected. There are no Blockers. The Majors are places where new code is built next to
existing code that already does the job, or where `src/` is changed when it doesn't need to be, plus one integration
gap.

### ZO-M1 (Major): `noise.py` repeats what `compare.py` and `scoring._noise` already do
- Scope: A3 (407–412), Step 4 item 30 (777–779), Settled list line 119.
- Why: flips between runs are just the wins and losses on `screening_include`, `screening_exclude` and
  `extraction_found`, and `compare.py` already computes those. `scoring.py:171` (`_noise`) already counts flips within
  one run. The budget is built from `latency_budget_s` values that are already in each results file. A third
  flip-counting path could disagree with the other two.
- Change: drop `eval/harness/noise.py` and its tests. Get the noise from `make eval-compare` on the three baseline
  pairs, and write the budget into `eval/reference.json` by hand, or add a `--budget` flag to `compare`. Update G4 and
  A3 to match.

### ZO-M2 (Major): `check_context_lengths` repeats two failure modes that `check_models` already covers
- Scope: A1 shared Ollama helpers (351–358), Step 2 items 10 and 14 (695–701, 712).
- Why: `eval/harness/ollama_check.py:29` already raises "not reachable" and "not pulled". The eval would show two
  wordings for the same failure.
- Change: move `check_models` and `OllamaCheckError` into `src/llm/ollama.py`. Have `check_context_lengths` call it
  first and add only the `num_ctx` check. Keep one error class, or make the new one a subclass.

### ZO-M3 (Major): the `phase1-k2` calibration run changes pipeline code for an eval-only need
- Scope: A4.2 (423–425), Step 5 items 35–37 (787–790).
- Why: retrieval runs one query per field and `RetrievedChunk` stores `rank`, so top-k 2 is exactly ranks 1 and 2 of
  today's top 5.
- Change: leave `src/pipeline/ingestion/retrieval.py` alone. `Phase1K2Adapter` keeps the chunks with `rank <= 2` and
  records `retrieval_top_k: 2` in its provenance. Drop item 35 and the test at 835.

### ZO-M4 (Major): `PromptTruncatedError` is not wired into the path that is meant to record it
- Scope: CUJ 3 (145–150), A1 per-call guard (372–379), Step 2 items 11 and 14.
- Why: `eval/harness/adapters/phase1.py:56` catches only `EXTRACTION_ERRORS = (openai.OpenAIError, InstructorError)`.
  As designed, a cut prompt crashes `run_eval` instead of being counted as a failed call.
- Change: add `PromptTruncatedError` to `EXTRACTION_ERRORS`, list that file in Step 2, and add a test that a guarded
  call becomes `ExtractionOutput(error=...)` and counts toward the failed-calls gate.

### ZO-M5 (Major): G5 says "none of them baseline values", but three of the four item kinds start from baseline values
- Scope: G5 (74–76), Alternative L (535–539), A4.3 (428–434).
- Change: reword it to "no calibration item is a (value, full context) pair that the judge later scores on the
  baseline". Record this in `decisions.md`.

### ZO-N1 (Nit): a speculative `Judge` protocol and cache-key variants for clients that may never exist
- Scope: line 326, Step 5 item 40. Change: build `OllamaJudge` only, and add the protocol if a fallback is reached.

### ZO-N2 (Nit): `families.py` is a general taxonomy where a short barred list is enough
- Scope: 319–324, item 38. Change: use `BARRED_PREFIXES` plus a two-entry allow-list of judge prefixes. Leave distill
  handling to Block D.

### ZO-N3 (Nit): `--calibration` loops over judges automatically, but the process needs a manual prompt revision
- Scope: A4.5 (443–445), S3 (313–317), item 41. Change: use `--calibration --judge <id>`, one judge per call. The
  owner follows the order by hand.

### ZO-N4 (Nit): `search_precision` is built and tested in A2 but stays 0 until Block B
- Scope: 220, 241–242, 771. Change: keep the table row as the contract, and implement it in Block B. For now
  `compare` prints "not measured until Block B".

### ZO-N5 (Nit): the Technical Plan goes down to Instructor internals, and the unset-`num_ctx` case is not stated
- Scope: 372–379, items 10–11, Rollback 623–624. Change: keep only the contract in the Technical Plan, move the
  mechanics to Step 2, and state the behaviour when `num_ctx` is unset (for example, the guard is disabled and logs a
  warning). That is exactly the state that `MIN_CONTEXT_LENGTH=0` creates.

### ZO-N6 (Nit): the "Settled by the author" list repeats section content at mixed levels of detail
- Scope: 109–120. Change: replace it with one line pointing to the sections and to `decisions.md`.

### ZO-N7 (Nit): part of Step 1's doc amendments has already landed
- Scope: Step 1 item 2 (656–664). The §5.1 data flow, the §7 judge sentence and the §12 Groq row are already in
  `plan_v2.md`. Still to do: the role list at 165, the family rule at 188, §10, §11 and line 338. Change: list only
  the remaining edits.

Reuse the reviewer confirmed: `retrieval_hit`, `field_found`, `quote_on_page`, `normalize_ws`,
`configured_context_length`, `native_root` and `run_claude`. It also suggests reusing `eval/gold_build/files.py` and
the seeded sample in `blind_sample.py` for the labeling sheet, and adding a docstring that tells
`eval/harness/compare.py` apart from `eval/gold_build/compare.py`.

---

## Part B — Inventive Catalyst (false compromises)

Verdict: **real false compromises found.** In review mode the persona allows only Major or Nit. IC-M1 would be a
Blocker on the Blocker/Major/Nit scale.

### IC-M1 (Major, Blocker-level): the decision rule punishes abstaining from unfaithful guesses
- Scope: S1 `extraction_found` row (222), `faithfulness` row and note (223, 239–240), Problem (49–51),
  Alternative J (520–525).
- Contradiction: the stated aim is to make "a Block C change that makes the model guess less" visible. But every
  abstention on a gold-`found` field counts as an `extraction_found` loss, and faithfulness only counts fields that
  both runs report `found`. In the baseline, 20 of 25 `found` values had no gold passage in context, so a change that
  correctly drops 2 or more guesses is rejected.
- Resolution: split `extraction_found` by the reference's faithfulness verdict. A drop from found-but-unfaithful to
  `not_found` counts as a faithfulness win, not a loss. Define the faithfulness population as "fields the reference
  reports `found`". Add a fixture test where dropping 3 unfaithful guesses gives `keep`.
- Cost: `extraction_found` then depends on the judge, and needs a fallback when faithfulness is not judged.

### IC-M2 (Major): the judge rebuilds the model's context from `retrieval.json` using phase1's prompt layout
- Scope: S3 faithfulness input (285–291), Step 5 item 41 (800–802), test 822.
- Contradiction: this ties the judge to one pipeline version. Block C candidates (pages 1–2, full paper, reranking,
  overlapping chunks) break the rebuild.
- Resolution: the adapter writes `extraction_context.json`, the exact text the model received, and the judge reads
  that file. A legacy `phase1.rebuild_context(run_dir)` handles the existing reference run. Add a contract test across
  all adapters.

### IC-M3 (Major): using the derived-model digest as identity breaks after every pod restart
- Scope: S3 cache and storage (326–331), judge table (308–309), `eval-compare` digest warning (111, 253–254).
- Contradiction: the digest of a derived 16k model changes when the model is re-created
  (`2a_baseline.md:145`, brief M3). With no persistent volume, every restart causes a cache miss, a mismatch with
  `judge.json` that triggers recalibration, and compare warnings.
- Resolution: define identity as (base digest, Modelfile SHA-256), which the table already lists as "pinned by", and
  use it in the cache key, `judge.json` and `RunProvenance`. Record the derived digest and `ollama_version` for
  information only, and warn when `ollama_version` changes.

### IC-M4 (Major): up to 8 judge and prompt attempts are selected on the same 30–34 owner labels
- Scope: S3 (303–304, 314–317, 333–341), A4 step 5 (443–445).
- Contradiction: prompt revisions are fitted to the labels, so the 2×2 table reported for the winner is optimistic.
- Resolution: build a dev set whose labels are known by construction (swaps, number perturbations) and do all prompt
  and format fixes on it. Each judge then gets one frozen shot on the owner labels, and the report states the number
  of judges tried. Alternatively, hold out the top-up items as a confirmation set.

### IC-M5 (Major): there is no branch for the case where cluster noise is not zero
- Scope: S1 include gate (225), threshold note (243–244), A3 (410–412).
- Contradiction: the threshold of 2 and the zero-tolerance include gate assume identical runs agree, but A3 only
  "reports" the noise.
- Resolution: add a pre-registered tripwire. If A3 shows any gold-include flip, or 2 or more flips on any metric,
  Block A does not close until a `decisions.md` row sets the response. Name the default now: re-screen the lost
  includes 3 times and use the majority, or run the candidate twice and count only wins that appear in both runs.

### IC-M6 (Major): truncation is detected only after the call, and only ever tested on a stub
- Scope: A1 per-call guard (372–379), CUJ 3 (145–150), cluster verification (856–862).
- Contradiction: CUJ 3 presents a full-paper experiment being rejected as a good outcome, but that is a
  configuration error. The `num_ctx − 256` test rests on one laptop observation with Ollama 0.34.4, while the cluster
  runs an unpinned `ollama:latest`.
- Resolution: estimate the prompt's tokens before sending and raise early, keeping the post-call guard as a backstop.
  Add one cluster probe that sends an oversized prompt. Reword CUJ 3, since a full-paper experiment needs its own
  derived model with a larger context (a per-role `min_context_length`).

### IC-M7 (Major): the latency budget stacks three margins on top of noisy, unpaired timings
- Scope: S2 (261–274), Future Improvements (641).
- Contradiction: the budget is the slowest of 3 runs, times 1.2, plus a best-of-two retry. A real 30% slowdown could
  pass, and a busy GPU could fail a good change.
- Resolution: time the reference and the candidate back to back in one session (A-B, or A-B-A when it is close) and
  gate on the ratio. Keep the absolute budget only as a ceiling.

### IC-N1 (Nit): Q7 assumes per-value judge calls cost 5 times as much
- Scope: Q7 (124–126), Alternative U (594–599). With the stable prefix first, Ollama's KV prefix reuse serves the
  shared chunks. Decide Q7 from measured cached tokens.

### IC-N2 (Nit): the per-process `num_ctx` cache can go stale across a pod restart
- Scope: line 376, item 10 (701). `check_context_lengths` should overwrite the cache on every run start. Add a
  two-run test.

---

## Overlaps to carry forward

- ZO-N5, IC-M6 and IC-N2 all concern the per-call guard. Its contract, its behaviour when `num_ctx` is unset, and its
  freshness need one rewrite.
- ZO-M1 and IC-M5 both concern A3. If `noise.py` is dropped in favour of `compare`, the tripwire becomes a check on
  the compare output.
- ZO-N1 and IC-M3 both concern the judge cache key.
