# Phase 2b Block A — Stage 9: Implementation Readiness report

Target: `docs/designs/phase2b.md`, DetailedRange (lines 646..870). Date: 2026-11-28.
Reviewers, run in parallel in fresh contexts:
- `egm-implementation-readiness` (implementation-readiness standard). Verdict: not ready; 2 Blockers, 13 Majors,
  9 Nits.
- `egm-codebase-details` (implementation-readiness standard). Verdict: not ready; 2 Blockers, 13 Majors, 5 Nits.
- `egm-style`: 0 Blockers, 7 Majors, 14 Nits.

Source tags: IR (implementation readiness), CD (codebase details), Sy (style). Findings raised by more than one
reviewer are merged.

**Verdict: not ready.** Most of the plan is concrete. The gaps fall into three groups:
- places where today's code contradicts the plan;
- the A4 judge and calibration section, where file formats and the selection flow are left to the implementer;
- existing tests that the changes break but the plan doesn't list.

---

## Blockers

### IR-B1: the per-call guard reads a token count that Instructor adds up across retries [CD-B1]
- Scope: item 11 (702–707), A1 per-call guard (372–379).
- Problem: Instructor adds `prompt_tokens` across retry attempts and writes the total back onto the returned
  completion. `get_llm` allows `INSTRUCTOR_MAX_RETRIES = 2`, so an 8,860-token prompt with one JSON reask reports at
  least 17,720 tokens. The guard then raises `PromptTruncatedError` on a prompt that was never truncated. Reask
  prompts are also longer, because they add the failed answer.
- **Elephant verification:** confirmed in `.venv/.../instructor/v2/core/usage.py` lines 27 and 42
  (`total_usage.prompt_tokens += ...`, then `response_usage.prompt_tokens = total_usage.prompt_tokens`), called from
  `retry.py:453` after `hooks.emit_completion_response(response)` at 451.
- Change:
  - Check each attempt's raw response, not the summed usage. Use Instructor's `completion:response` hook, which fires
    before the summing, or wrap the underlying `AsyncOpenAI.chat.completions.create`. Run `check_prompt_fits` there.
  - Add a test: a stub that fails validation once at 9,000 prompt tokens per attempt must not raise.
  - Say how `truncation_check` stays unguarded, for example a `guard=False` option or catching the error.

### IR-B2: a guard error crashes the eval run instead of being recorded as a failed call [IR-B1, CD-B2; = ZO-M4]
- Scope: Step 2 items 11 and 21–22. `eval/harness/adapters/phase1.py` is missing from the file list.
- Problem: `Phase1Adapter.extract` catches only `EXTRACTION_ERRORS = (openai.OpenAIError, InstructorError)`
  (`phase1.py:56`), and `run.main` catches only `ValueError, RuntimeError, OSError`. A plain-`Exception`
  `PromptTruncatedError` aborts the run and nothing is saved. That contradicts CUJ 3. Screening is fine, because it
  uses `gather(return_exceptions=True)`.
- Change: declare `class PromptTruncatedError(RuntimeError)`, add it to `EXTRACTION_ERRORS`, add `phase1.py`
  (Modify) to Step 2, and add a test that the error becomes `ExtractionOutput(error=...)`.

### IR-B3: the calibration and judge-selection flow contradicts itself, and its files have no defined format [IR-B2, IR-M7, IR-M8, CD-M12; = ZO-N3, CR-M6, Z8-5]
- Scope: items 39–45 (794–817), A4 steps 4–5.
- Problem:
  - `--calibration` is meant to try the judges in order on its own, but S3 allows a manual prompt revision between
    attempts.
  - "Records the prompt SHA in `eval/judge.json` before agreement" clashes with `judge.json` holding only the selected
    judge.
  - `--repeat` is defined only for `judge_run`, but agreement needs a calibration repeat.
  - The plan leaves undefined:
    - the formats of `labels.csv`, the per-item context files, `key.json`, `eval/judge.json` and the judge ID;
    - the `Judgment` and `CalibrationItem` fields, and what "input summary" means;
    - whether `faithfulness.json` is a list or a dict, and what "canonical JSON" means;
    - the results-file sections;
    - the prompt texts, and whether `prompt_sha` covers one prompt or both.
- Change:
  - Rewrite item 41 as one judge per call: `--calibration --judge <id>` writes
    `eval/calibration/<id>/<prompt_sha>.json`, refuses a third prompt SHA for the same judge, and writes the top-level
    `judge.json` entry only on a pass. `--calibration --repeat` writes under `.../judgments/<id>/repeat/`.
  - Give the formats:
    - `labels.csv`: `item_id,label,uninformative,note`;
    - context files: `items/<item_id>.json` with `{field, value, chunks}`;
    - `key.json`: `{item_id: {kind, source_run, paper_key, field}}`;
    - `judge.json`: `judge_id, model, digest/identity, prompt_sha, prompt_version, calibration{...}`;
    - judgments: `dict[key, Judgment]`.
  - Define canonical JSON as `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
  - Give the prompt texts, or a fixed list of the sentences they must contain, plus the Pydantic schemas with
    `Literal` types.
  - Define `prompt_sha(kind)`, and say which SHA `judge.json` records.

## Majors

### IR-M1: moving the Ollama helpers into `src/` is under-specified [IR-M1, CD-M1; = ZO-M2]
Items 10 and 13. `configured_context_length` raises the eval-only `OllamaCheckError`, and it depends on
`REQUEST_TIMEOUT_S`, `NUM_CTX_PARAMETER`, `OLLAMA_DEFAULT`, `OPENAI_SUFFIX` and `_error_detail`. `check_models` and
`_answer_one_token`, which stay in eval, share some of these. `test_ollama_check.py:234-242` expects
`OllamaCheckError`. **Change:**
- List every constant and helper that moves.
- Define `OllamaContextError(RuntimeError)` in `src/llm/ollama.py`, and make `OllamaCheckError` a subclass of it.
- `check_context_lengths` calls `/api/tags` first (unreachable or not on the server), then `/api/show` for each
  model.

### IR-M2: the check order contradicts CUJ 2, and the message prefix differs [IR-N2, IR-M13, CD-M2]
Items 12 and 14.
- `precheck_models` already makes a one-token LLM call per model, before the planned `check_context_lengths`.
- The API stores `"Pipeline failed: ..."` (`src/api/main.py:99`), not the bare CUJ 2 text.

**Change:**
- Run `check_context_lengths` first.
- Say where the `test`-profile skip lives.
- State the expected message, prefix included.
- The API test sets `PROFILE=local`, monkeypatches `src.api.main.check_context_lengths` and asserts
  `status == "failed"`.
- Build the model list from `build_provenance()["models"]`, with duplicates removed.

### IR-M3: the existing tests that break are not listed [IR-M2, CD-M3]
Items 21–22. Add:
- `tests/unit/eval/test_run_dry.py:140-144, 162, 184`: the default model. Its fixtures at 83 and 333 patch
  `run_module.configured_context_length`; move those patches to `check_context_lengths` and `ollama_version`.
- `tests/unit/eval/test_phase1_adapter.py:117-119`: the default model.
- `tests/unit/eval/test_phase1_adapter.py:100-105`: `list(ADAPTERS) == ["phase1"]`, which breaks once `phase1-k2` is
  registered.
- `tests/unit/eval/test_truncation_check.py:104, 131`: the default model.
- `tests/unit/test_llm_client.py:47-63`: the stub `create_fn` returns None. The wrapper must keep
  `max_retries=INSTRUCTOR_MAX_RETRIES`, which today comes from the `partial` at `src/llm/client.py:31`.
- `tests/unit/test_settings.py`: rename `test_v1_models_are_the_defaults`, and assert the two new settings.

### IR-M4: the guard wrapper's behaviour is unspecified [IR-M3, CD-N3]
Item 11. The plan doesn't say:
- that `max_retries` passes through;
- that `model` comes from the call's kwargs;
- that `role` is captured from `get_llm(role)`;
- the name and signature of the cache API;
- what the fallback read does on `"ollama_default"` or an error;
- how to avoid a blocking `requests` call inside an async `create`.

**Change:** specify the wrapper exactly. Define `context_length_for(model, base_url) -> int` in `src/llm/ollama.py`,
filled by `check_context_lengths`, with a fallback through `asyncio.to_thread`. Write it together with the IR-B1 fix.

### IR-M5: `ollama_models` leaves the digest, the commands and the file format open [IR-M4, CD-M4, CD-M5]
Items 17–18.
- `dae161e27b0e` is the 12-character `ollama list` ID, while `/api/tags` returns the full `sha256:` digest.
- `ollama create` reading the Modelfile from stdin is unproven.

**Change:**
- State the digest source and the match rule, or pin the full digest.
- Give the exact create command, for example `kubectl exec -i ... -- sh -c 'cat > /tmp/M && ollama create <name> -f
  /tmp/M'`.
- Say how the existing `num_ctx` is read (`ollama show --parameters` or `/api/show`).
- Define the `models.txt` grammar: whitespace-separated, `#` comments.
- Define the runner signature `run(cmd, stdin=None) -> str` and the exit codes.

### IR-M6: the compare verdict, the gates and their inputs are not fully defined [IR-M5, CD-M7; = CO-M4, Z8-7]
Item 25. **Change:**
- Define `no change`.
- The failed-calls gate counts `screening_1` failed records plus extraction errors.
- Latency comes from `score()` or the committed results file. Don't re-implement it.
- Say what happens when `reference.json` has no budget yet, which is the case between Steps 3 and 4.
- `judge: str | None`.
- TARGET is restricted to the seven metrics other than `correctness`.
- Make `_model_decision` and `_load_screening_run` public, and name them.
- The digest is `ollama_digests[models[role]]`, keyed by tag.
- Resolve run IDs with `outputs_dir(data_dir(), run_id)`.

### IR-M7: the compare tests miss rules the design depends on [IR-M6]
Item 28. Add:
- the failed-calls gate;
- the latency gate;
- faithfulness counting only fields both runs report `found`;
- `correctness` being report-only;
- `BASE` defaulting from `reference.json`.

### IR-M8: noise flips are undefined, and `noise.py` repeats existing code [IR-M12, CD-M8, Sy-M5; = ZO-M1]
Items 30–32.
- Define a flip as "not the same in all three runs".
- Set the population: all `in_screening_set` papers, with `failed` counted as a decision, and all 6×5 extraction
  values.
- Read `latency_budget_s` from the three results files, and reuse `scoring._noise`.
- Say whether `reference.json` is written by a flag or by hand.

Alternatively, drop `noise.py` as Stage 5/8 recommend.

### IR-M9: the `phase1-k2` adapter is not specified [IR-M11, CD-M9; = ZO-M3]
Items 35–37.
- `get_adapter` calls `ADAPTERS[name]()` with no arguments.
- `provenance()` hard-codes `RETRIEVAL_TOP_K`, so a k2 run would record 5.
- The run also screens twice and writes a results file.

**Change:**
- Use a class attribute `retrieval_top_k`, and define `Phase1K2Adapter(Phase1Adapter)` with `name = "phase1-k2"`
  and `retrieval_top_k = 2`.
- Have provenance report the instance value.
- State the command, and whether the results file is committed.

Per ZO-M3, prefer filtering `rank <= 2` in the adapter, which needs no `src/` change.

### IR-M10: the judge tags, the family map and the judge truncation guard are missing [IR-M9, IR-N6, CD-M10, CD-M11; = CR-M10, Z8-4]
Items 34, 38 and 40.
- Name the derived tags, for example `gpt-oss:20b-ctx16k` and `phi4:14b-ctx16k`.
- A prefix map can't classify `deepseek-r1:*`, whose sizes come from different bases. Use full-tag entries, or drop
  this per ZO-N2.
- The family check covers only `provenance.models.values()`, not `embedding_model`.
- Put `check_prompt_fits` in `src/llm/ollama.py` and apply it in `OllamaJudge`.
- Run `check_context_lengths` on the judge model before judging.
- Give `OllamaJudge`'s `max_retries`.

### IR-M11: `judge_run` and calibration miss inputs and risk the import rule [CD-M12]
Items 41–43.
- Both need a `gold_dir` parameter.
- The context rebuild must live outside `phase1.py`, rebuilt from `RetrievedChunk` records in `SCORED_FIELDS` order
  sorted by `rank`. The test can still compare against `phase1.extraction_messages`.
- Name the quote check `quote_on_page` over `joined_runs(chunks)`, and use the same rule to find the chunks for
  leave-one-out.

### IR-M12: the top-up rule contradicts A4, and the calibration details are unspecified [IR-M10, IR-N4, Sy-M4]
Items 43 and test 834.
- `top_up` adds leftover leave-one-out items first, then perturbations, and is triggered when unfaithful < 8 or
  hard unfaithful < 5.
- Give its signature.
- Fix the seed, the perturbation rule, the swap pairing and the counts per kind.
- Give a rounding rule for the scaled thresholds, for example `ceil(n·26/30)`, with the expected values for 34 items.
- Test both triggers.

### IR-M13: scoring needs a test seam for `eval/judge.json` [IR-M8, CD-M13]
Items 44 and 836. Add `judge_file: Path = JUDGE_FILE` to `score()`, so tests, including
`test_rescoring_the_saved_outputs_reproduces_the_results_file`, don't depend on the committed file.

### IR-M14: Step 1's doc edits are partly done already, and some needed edits are missing [Sy-M1, CD-M6, IR-N1; = ZO-N7]
Items 1–3.
- `phase2b.md` is marked Create but was committed in 6e52276.
- Already done in `plan_v2.md`: line 85, line 167, the box at line 253, and line 342.
- Still to edit in `plan_v2.md`: line 165, line 188, §10, §11 and line 338. Lines 244 and 285 also still contradict
  S1.
- `docs/architecture.md`: the Configuration section (104–112) has the old default and lacks the two new settings,
  and the Layout section (21–28) lacks `eval/ollama/`, `reference.json` and `judge.json`.
- `eval.md` line 147 (G10) also needs the superseded note.

### IR-M15: many edit items are noun phrases, not instructions [Sy-M2]
Lines 663, 666–669, 672–684, 726–730, 785–786. **Change:** start each item with a verb and say what to write, for
example "Add `MIN_CONTEXT_LENGTH` (default 16384) and ...".

### IR-M16: wrong command at line 783 [Sy-M3]
`eval/results/*.json` is written by `make eval-score`, not `make eval-run`.

### IR-M17: the cluster verification steps leave out required conditions and steps [Sy-M6]
Lines 857–862.
- Step 4 needs: back to back, one warm-up call, the baseline digests, `make eval-score`, the noise computation and
  writing the budget.
- Split step 6 into sub-steps: pull the judges with the memory check, build the set, owner labels, `--calibration`,
  `--repeat`, judge the reference run, `make eval-score`.
- Step 5: give the literal reference ID and say "(the reference compared with itself)".

### IR-M18: the fallback exit at 863–866 is unclear [Sy-M7]
**Change:** "Block A is done when G1–G6 are met, or when `eval/reports/2b_block_a.md` and A4 record which goal was
not met and why. If no judge passes, record each tried judge's 2×2 table and recall by kind, and state that
baseline faithfulness is not reported."

## Nits

- **IR-N1** [IR-N3, CD-N1, Sy-N11]: add `ollama-models eval-compare eval-judge eval-calibrate` to `.PHONY`. Give the
  `eval-calibrate` recipe, and say whether `eval-judge` accepts `REPEAT=1`.
- **IR-N2** [CD-N2]: the AGENTS.md "Evaluation harness" block (147–153) should list the new targets.
- **IR-N3** [IR-N7]: the G5 "not baseline values" wording affects what the item-mix test asserts (= CR-M14).
- **IR-N4** [IR-N8]: note that new runs must keep writing provenance through `RunProvenance` and `dump_json`, so the
  round trip stays byte-identical.
- **IR-N5** [IR-N9]: the digest warning compares per model tag, not per role.
- **IR-N6** [Sy-N1]: line numbers in edit targets will go stale. Name the bullet, and keep line numbers as hints.
- **IR-N7** [Sy-N2]: use "section" or "§" consistently.
- **IR-N8** [Sy-N3]: inline code is broken across line wraps (718–722, 760–761). Use fenced blocks.
- **IR-N9** [Sy-N4]: line 648 should say "one commit per step" and link the Definition of Done in AGENTS.md.
- **IR-N10** [Sy-N5]: write "model not found (404)" consistently.
- **IR-N11** [Sy-N6]: line 705 is passive. Say "`get_llm` replaces the client's `chat.completions.create` ...".
- **IR-N12** [Sy-N7, Sy-N8]: explain compare's `judge` parameter, and fix "them" and "they" at line 758.
- **IR-N13** [Sy-N9, Sy-N10]: the lead-in at line 762 doesn't match its list, and "reused by" at 778 should be
  "used only for".
- **IR-N14** [Sy-N12, Sy-N13]: "with evidence" (844) and "move on to Block B" (848) should be concrete and
  checkable.
- **IR-N15** [Sy-N14]: the golden transcript is unchanged also because the context check is skipped on `test`. Say
  so.

## Confirmed sound (no change)
- `RunProvenance` has no `context_lengths` or `ollama_version` today.
- `exclude_unset=True` keeps old results byte-identical.
- These line references are correct: `test_settings.py:15-17`, `test_run_status.py:87-89`, `test_restart.py:107`,
  `plan_v2.md` 85, 165–167, 188 and 338, and `eval.md` 4 and 859–862.
- `eval/ollama/Modelfile` exists with `num_ctx 16384`.
- `retrieval_hit` and `field_found` are public.
- No model names appear in the golden transcript fixtures.
- The API importing `src/llm/ollama.py` fits the layering.
