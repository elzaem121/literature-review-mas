# Phase 2b — Shared rules and Block A (Setup and judges)

*   **Author:** Mohamed Elsayed
*   **Status:** Proposed
*   **Date:** 2026-11-28
*   **Predecessor:** [Block A concepts brief](../reviews/2b_block_a_concepts_brief.md); owner decisions in
    [decisions.md](../decisions.md) (2026-11-28 rows)

--------------------------------------------------------------------------------

## Overview

Phase 2b improves the pipeline in four blocks (A to D). Each block runs experiments on the university cluster's Ollama
and keeps a change only if it measurably helps. Block A runs no experiment. It builds what every later experiment
depends on:

1. **A pipeline that cannot run on a cut-off prompt without failing loudly** (backlog #38). Ollama silently cuts
   prompts at about 2,050 tokens unless the model is configured with a larger `num_ctx`. The derived model
   `qwen2.5-coder:7b-ctx16k` becomes the default, and the pipeline checks the context size before it runs.
2. **One written decision rule** that says, for every metric, what counts as a win and a loss, and when a change is
   kept. It replaces the paired model-selection rule in `docs/designs/eval.md` and settles backlog #41.
3. **A latency budget** measured from three cluster baseline runs.
4. **An extraction judge** that scores whether each extracted value is supported by the text the model was given
   (faithfulness), and whether it matches the gold quote (correctness). The faithfulness part is checked against the
   owner's hand labels before its numbers are used.
5. **The baseline's faithfulness and correctness numbers**, so Block C has something to beat.

This document has two parts. "Shared rules (all blocks)" holds the decision rule, the latency budget and the judge
contract; Blocks B to D link to it rather than copy it. "Block A" holds the work items A1 to A5.

## The Problem

Phase 2a measured the baseline but left four gaps that make Phase 2b's experiments untrustworthy as they stand.

**The context length is not guaranteed.** The cluster baseline ran on `qwen2.5-coder:7b-ctx16k` because the eval
harness was pointed at it by hand. The pipeline default is still `qwen2.5-coder:7b`, which on Ollama's defaults keeps
only the last ~2,050 tokens of a prompt. The largest extraction prompt is 8,860 tokens. A run on the wrong model
loses the system prompt and most chunks, and nothing reports it. The derived model also disappears whenever the
cluster pod restarts, because the deployment has no persistent volume.

**There is no rule that two people would apply the same way.** The plan says "kept only if its metric improves and no
other metric gets worse", but it does not say what one unit of improvement is, or which metrics count as "other".
Metrics count different things: screening counts papers, extraction counts gold fields, search precision cannot be
paired paper by paper because a changed search returns different papers, and latency is a limit, not a count. The
existing screening rule counts only gold includes, and the baseline already has 22/22 of them, so no screening change
can ever improve it (backlog #41). A rule that pools includes and excludes would let a change trade lost includes for
gained excludes, which is the wrong trade for a literature review.

**Faithfulness is not measured at all.** The Phase 2a error analysis found that for 20 of the 25 values the baseline
reported as `found`, the gold passage was not in the model's context. Those values may be guessed. No metric shows
this today, so a Block C change that makes the model guess less, or guess more, would go unseen.

**The latency budget has no margin.** The cluster figure of 145.4 s comes from one run on a shared GPU, so normal
timing noise could fail a good change.

## Goals

Each goal is checked at the end of Block A.

*   **G1. No silent truncation.** The pipeline default is `qwen2.5-coder:7b-ctx16k`. A run against a model whose
    `num_ctx` is unset or below the configured minimum stops before its first LLM call, with a message that names
    the model and the make target that fixes it. Unit tests cover: context large enough, unset, too low, model not
    found, Ollama unreachable, and the `test` profile making no HTTP call. `truncation_check` on the cluster reports
    no truncated prompt.
*   **G2. One-command recovery after a pod restart.** A make target re-creates the derived model, refuses to proceed
    if the base model's digest is not the pinned one, and does nothing harmful if the model already exists.
*   **G3. One tested decision rule.** A committed table gives each metric its unit, its population, what counts as a
    win and a loss, and whether it is a target or a gate. A comparison tool reads two runs and prints the wins,
    losses and verdict. Fixture tests cover each metric, the include gate, the edge at exactly 2, and comparing a run
    with itself ("no change"). This settles backlog #41.
*   **G4. A recorded latency budget.** The slowest of three cluster baseline runs, times 1.2, with the fixed search
    component stated. The same three runs report how much screening decisions and extraction statuses flip between
    identical runs.
*   **G5. A calibrated faithfulness judge.** On about 30 owner-labelled values, at least 8 of them unfaithful and none
    of them baseline values, the judge agrees with the owner on at least 26 of 30, and catches at least 7 of 8
    unfaithful values. The full 2×2 table is reported.
*   **G6. Baseline numbers.** Faithfulness (calibrated) and correctness (reported without calibration, marked as such)
    for the cluster reference run `20261127T160606-phase1-e7f7169`.

## Non-Goals

*   **Changing the shared cluster Ollama deployment**, including a server-wide `OLLAMA_CONTEXT_LENGTH`. The deployment
    is shared and not ours to change.
*   **Treating #38 as an experiment.** The baseline already ran at 16k, so no metric should move. It gets a "fix, no
    metric" row in `experiments_2b.md`, not a measured comparison.
*   **The search judge and live search re-runs.** Every baseline top-10 paper already has a gold label, so a search
    judge would make zero calls in Block A. It moves to Block B, where the first search experiment needs it.
*   **Any paid API.** The Claude CLI already used for gold labeling runs on the owner's subscription. It is used as
    the faithfulness judge only as the last fallback, when no other judge passes calibration, and never for
    correctness.
*   **A string-overlap faithfulness checker.** It fails on paraphrased values.
*   **Evidence pointers (chunk, page) per extracted field.** That is a Block C candidate.
*   **Derived `num_ctx` models for Block D candidate models.** Block D creates its own.
*   **Any improvement to screening, search, retrieval or extraction.** Those are Blocks B to D.

## Open Questions

Q1 to Q6 were settled by the author while drafting the Technical Plan (2026-11-28):

| # | Question | Decision | Where |
| --- | --- | --- | --- |
| Q1 | Second calibration source | A run of the 6 extraction-gold papers with 2 retrieved chunks per field instead of 5 | A4 |
| Q2 | Where the `num_ctx` check runs; per-call guard | At pipeline run start and in the eval precheck. A per-call guard in `get_llm` raises on a cut prompt | A1 |
| Q3 | Judge-family rule | No judge from qwen or any family Block D may test: qwen, llama, gemma, mistral | S3 |
| Q4 | No judge passes | The Claude CLI is the last fallback, for faithfulness only | S3 |
| Q5 | Where the last accepted state is recorded | A committed pointer file, `eval/reference.json` | S1 |
| Q6 | Mix of unfaithful values | At least 5 hard unfaithful values; the judge must catch at least 4 of them | S3 |

Settled by the author at the end of drafting (2026-11-28), all as recommended:

*   `eval-compare` warns, not refuses, when model digests differ; `ollama-models` refuses a changed base digest.
*   The old hard-errors gate is replaced (S1). The Block C latency check uses the harness formula with one retry (S2).
*   The two new latency runs are made after A1, with the same models and digests as the baseline.
*   Eval modules may import `src/llm/ollama.py`.
*   Truncation margin 256 tokens; model `uncertain` counts as neither include nor exclude until Block B (#37);
    `partial` is unfaithful and not correct; "uninformative" counts as faithful; a quote not in the context is
    unfaithful.
*   Leave-one-out also draws on the `phase1-k2` run; a JSON failure counts as the judge's one prompt revision.
*   Groq and Claude CLI clients are built only if reached; `eval/harness/noise.py` computes the A3 numbers.
*   GPU: a 40 GB A100 slice, shared namespace; free memory is checked before each judge pull (A4).

Still open:

*   **Q7. Groq and Claude CLI call unit.** Faithfulness is judged one value per call. If the judge falls back to Groq
    or the Claude CLI, the author re-decides this, because per-value calls cost about 5 times more than per-paper
    calls. This is decided only if that fallback is reached.

## Critical User Journeys (CUJs)

### CUJ 1: Recover after a cluster pod restart

*   **Given**: the cluster's Ollama pod restarted, so every pulled and derived model is gone; the port-forward is open.
*   **When**: the owner runs `make ollama-models WHERE=cluster`.
*   **Then**: each base model in `eval/ollama/models.txt` is pulled and its digest checked against the pinned one. Each
    derived 16k model is created. A second run of the command changes nothing and says so. If a base digest differs,
    the command stops and names both digests, and nothing is created.

### CUJ 2: A run on a model without enough context

*   **Given**: `EXTRACTION_MODEL=qwen2.5-coder:7b` (no `num_ctx`) is set by mistake.
*   **When**: the owner starts a review in the UI, or runs `make eval-run`.
*   **Then**: no LLM call is made. The UI run ends `failed` with "Model `qwen2.5-coder:7b` has no `num_ctx` set, below
    16384; run `make ollama-models WHERE=<local|cluster>`". The eval stops with the same message.

### CUJ 3: A prompt longer than the context

*   **Given**: a Block C experiment sends a full paper of about 40k tokens to the 16k model.
*   **When**: the extraction call returns.
*   **Then**: `get_llm`'s guard sees `prompt_tokens` close to 16384 and raises `PromptTruncatedError`, naming the role,
    model and token count. The eval records the call as failed, and the failed-calls gate rejects the experiment.

### CUJ 4: Decide an experiment

*   **Given**: an `experiments_2b.md` row names the change and its target metric, and the candidate run is complete and
    judged.
*   **When**: the owner runs `make eval-compare CAND=<run_id> TARGET=extraction_found`.
*   **Then**: the tool compares the candidate with the run in `eval/reference.json` and prints wins, losses, worse flags,
    gates and the verdict as a Markdown block. If the verdict is `keep`, the same commit adds the block to the row and
    moves the pointer to the candidate.

### CUJ 5: Calibrate the faithfulness judge

*   **Given**: the `phase1-k2` run is saved and the calibration set is built.
*   **When**: the owner labels every item in `labels.csv`, then runs `python -m eval.harness.judge --calibration`.
*   **Then**: the judges are tried in order, and the first to pass is written to `eval/judge.json`, with its prompt SHA
    and its 2×2 table. A run started before every item is labelled is refused.

## Technical Plan (Architecture)

### How the pieces fit

```text
                      Block A builds                         used by every Phase 2b experiment
 ┌────────────────────────────────────────────┐
 │ A1  make ollama-models  ──► derived 16k models on the cluster (qwen + judges)
 │     src/llm/ollama.py   ──► num_ctx check at run start / eval precheck
 │     get_llm guard       ──► raises when a prompt was cut
 └────────────────────────────────────────────┘
                 │
                 ▼
 make eval-run ──► <data>/outputs/<run_id>/  (provenance, screening, retrieval, extraction, timings)
                 │
                 ├──► python -m eval.harness.judge <run_id>  ──► outputs/<run_id>/judgments/<judge>/*.json
                 │          (eval-only client; cached by judge, prompt and input hash)
                 ▼
 make eval-score ──► eval/results/<run_id>.json  (reads judgments; never calls a model)
                 │
                 ▼
 make eval-compare CAND=<run_id> TARGET=<metric>
        BASE defaults to eval/reference.json ──► wins, losses, gates, verdict ──► experiments_2b.md row
```

The design has two parts. **Part 1, Shared rules (S1 to S3)**, applies to every block and is written once; Blocks B to
D link to it. **Part 2, Block A (A1 to A5)**, is the work of this block.

### Part 1 — Shared rules (all blocks)

#### S1. Decision rule

Every Phase 2b experiment is one change, run on the cluster, and compared with the **reference run**. The reference run
is the last accepted state. Its run ID is in the committed file `eval/reference.json`, which starts as the cluster
baseline `20261127T160606-phase1-e7f7169`. When an experiment is kept, its run becomes the reference, and the same
commit updates `eval/reference.json` and adds the experiment's row to `experiments_2b.md`. The phase end (Block D) is
reported against the frozen cluster baseline, not against the pointer.

Before an experiment runs, its `experiments_2b.md` row names its **target metric**. A change is **kept** when all of
these hold:

1.  On the target metric, wins − losses ≥ 2.
2.  On every other metric in the table, losses − wins ≤ 1. A metric is **worse** at losses − wins ≥ 2.
3.  Every gate passes.

The metric table. "Ref" is the reference run, "cand" the candidate run. Screening reads `screening_1.json`, the same
pass the scores already use.

| Metric | Unit and population | Win | Loss | Kind |
| --- | --- | --- | --- | --- |
| `screening_include` | Paper; gold includes in the screening set (22) | Cand `include`, ref not `include` | Ref `include`, cand not `include` | Target or guard |
| `screening_exclude` | Paper; gold excludes in the screening set (36) | Cand `exclude`, ref not `exclude` | Ref `exclude`, cand not `exclude` | Target or guard |
| `search_precision` | Relevant top-10 slot, pooled over 3 topics (30); not paired | Cand count − ref count, when positive | Ref count − cand count, when positive | Target or guard |
| `retrieval_recall` | Gold `found` field (29) | Gold quote in cand's top 5, not in ref's | The reverse | Target or guard |
| `extraction_found` | Gold `found` field (29) | Cand `found`, ref `not_found` | The reverse | Target or guard |
| `faithfulness` | (Paper, field) that **both** runs report `found` | Cand faithful, ref unfaithful | The reverse | Target or guard |
| `correctness` | (Paper, field) gold `found` and reported `found` by both | Cand correct, ref not | The reverse | Report only (uncalibrated) |
| Include gate | Gold includes | — | Any gold include that ref includes and cand does not | Gate: 0 allowed |
| Failed-calls gate | Screening `failed` records plus extraction errors | — | Cand count > ref count | Gate |
| Latency gate | The harness formula `latency_budget_s` of the candidate run | — | Above the budget in S2 | Gate |

Notes on the table:

*   Gold `uncertain` papers (2) are left out of both screening metrics. A model `uncertain` counts as "not include" and
    "not exclude". If Block B sends `uncertain` papers downstream (backlog #37), it revisits this with a
    `decisions.md` row.
*   The include gate is the hard version of the `screening_include` loss: any single newly missed gold include fails
    the experiment, whatever else improves. This settles backlog #41. Pooled include and exclude counts can no longer
    trade a lost include for gained excludes.
*   The old "hard errors" gate in `eval.md` is replaced. The include half is the include gate; the exclude half (gold
    exclude, model include) is a loss on `screening_exclude`.
*   `faithfulness` counts only fields both runs report `found`. A candidate that abstains more does not look more
    faithful, and abstaining shows up as a loss on `extraction_found`.
*   `search_precision` cannot be paired because a changed search returns different papers. Until Block B adds live
    search re-runs, both runs score the same frozen snapshots and this metric is always 0.
*   The threshold is fixed at 2 by the owner. The flip-based threshold in `eval.md` (N = flips + 1, at least 2) is
    replaced. The noise the 3 latency runs measure (A3) is reported but does not change the threshold.

The rule replaces `docs/designs/eval.md`, "Model-selection rule for Phase 2b (G10)", which is marked superseded. The
macOS memory gate is dropped, because all Phase 2b runs are on the cluster.

**Comparison tool.** `python -m eval.harness.compare` (`make eval-compare CAND=<run_id> TARGET=<metric> [BASE=<run_id>]`)
reads the two outputs folders (and their judgments, if present), computes every row of the table, and prints a
Markdown block: wins, losses, net, and "worse" flag per metric; each gate; the verdict (`keep`, `reject`, or
`no change`). The block is pasted into the experiment's row. It refuses when the two runs have different
`gold_version` values, or when either run is `incomplete`. It prints a warning line when the Ollama digests of a role
differ between the runs, so a model re-created after a pod restart is visible.

#### S2. Latency budget

The budget is computed once, in Block A, and stored in `eval/reference.json` as `latency_budget_s`:

```text
latency_budget_s = 1.2 × max(latency_budget_s of the 3 cluster baseline runs)
```

*   The 3 runs are the existing baseline `20261127T160606-phase1-e7f7169` and two new runs made after A1, with the
    same models and digests, back to back after one warm-up call.
*   Each run's `latency_budget_s` is the existing harness formula: search time + 25 × screening time per paper + 10 ×
    retrieval-plus-extraction time per paper.
*   The search part (27.9 s) is the mean `duration_s` of the frozen laptop search snapshots. It is the same constant in
    every run until Block B re-runs search live; then Block B states how it changes the budget.
*   Taking the slowest run and also adding 20% counts the margin twice. The owner chose this to absorb the shared GPU's
    timing noise.
*   The Block C latency check ("one run within the latency budget", plan section 11) uses the same formula on an eval
    run, not wall-clock time of a `new_topic` run. If it fails once, it is run once more; it passes if the second run
    is within the budget.

#### S3. Judge contract

The judges are **eval-only**. They live under `eval/harness/`, build their own clients, and are never reached through
`get_llm` or the pipeline. `judge` is not a `get_llm` role. Plan section 7 and `architecture.md` are amended to say so.

**Separate step.** `python -m eval.harness.judge <run_id>` reads a run's saved outputs and writes verdicts to
`<data>/outputs/<run_id>/judgments/<judge_id>/`. `score()` only reads those files, so re-scoring still makes no model
call and gives the same file for the same inputs.

**Faithfulness** (calibrated). One call per value that the run reports `found`. The call gets:

*   the field name and the value;
*   every chunk the extraction model saw for that paper, rebuilt from `retrieval.json` in the same grouping and order
    `render_user_prompt` uses (by field, then rank, duplicates removed within a field as retrieval does).

At 16k context no extraction prompt is cut (the largest is 8,860 tokens), so these chunks are exactly the text the
model had. The judge returns `verdict` (`supported`, `partial` or `unsupported`), `support_quote` (a verbatim span from
the chunks) and a one-sentence `reason`. `partial` and `unsupported` count as unfaithful. A `supported` verdict whose
quote is not found in the chunks (normalised match, using `eval/harness/text.py`) also counts as unfaithful and is
flagged `quote_not_in_context`. The title and the research question are not given to the judge, so they cannot count
as support. `not_found` values are not judged.

**Correctness** (report only, uncalibrated). One call per (paper, field) that is gold `found` and reported `found`. The
call gets the field name, the value and the gold quote. It does not get the chunks, and the faithfulness call does not
get the gold quote, so neither verdict leaks into the other. It returns `correct` (`yes`, `partial`, `no`). `partial`
counts as not correct. It is never judged by a Claude model, because Claude pre-filled the extraction gold.

**Which judge.** Tried in this order. A judge is kept if it passes calibration; at most one prompt revision is allowed
per judge.

| Order | Judge | Where | Pinned by |
| --- | --- | --- | --- |
| 1 | `gpt-oss:20b`, derived 16k model | Cluster Ollama | Base digest and Modelfile |
| 2 | `phi4:14b`, derived 16k model | Cluster Ollama | Base digest and Modelfile |
| 3 | A Groq model from an allowed family | Groq free tier | Model ID; limits checked live and recorded first |
| 4 | `claude-opus-5-5` through the Claude CLI, faithfulness only | Owner's subscription | `run_claude`'s pinned-model check |

The tags in rows 1 and 2 are checked against the Ollama library before pulling. If a judge's output fails Instructor's
JSON validation (for example `gpt-oss` writing reasoning text), the fix counts as that judge's one prompt revision; if
it still fails, the next judge is tried with the same labels. Block A builds only the cluster judge
client. The Groq and Claude CLI clients are built only if the order reaches them; the author first re-decides the call
unit (Q7). If all four fail, the design records why, which the plan allows.

**Family rule.** No judge may come from a barred family: qwen (the current generating model) and llama, gemma and
mistral (the families Block D may test). A family is decided by the base weights, so DeepSeek-R1 distills count as
qwen or llama. `eval/harness/families.py` maps model tags to families. The judge step refuses to run when the judge's
family is barred, when it matches the family of any model in the run's provenance, or when a run model's family is
not in the map. Block D may not test a family outside llama, gemma, mistral and qwen without a new judge and a new
calibration.

**Cache and storage.** Each verdict is stored with its key: SHA-256 of the judge ID, the model digest (or Groq model ID,
or Claude model), the prompt SHA and the canonical JSON of the call's input. A re-run of the judge step skips values
whose key is already stored. `--repeat` ignores stored verdicts and writes to `judgments/<judge_id>/repeat/`, to
measure the judge's repeat-run difference. The chosen judge (ID, model, digest, prompt SHA, calibration result) is
committed in `eval/judge.json`. A changed judge means re-calibrating on the stored owner labels and re-judging the
reference run.

**Calibration gate** (Block A, A4). The judge passes when, on the owner-labelled calibration set:

*   it agrees with the owner on at least 26 of 30 values (at least 86.7% if the set grows past 30);
*   it catches at least 7 of 8 unfaithful values (at least 87.5%);
*   it catches at least 4 of 5 **hard** unfaithful values (at least 80%). Hard means natural, leave-one-out or
    perturbed. Swaps between papers are easy and do not count as hard.

The full 2×2 table, recall by kind and the repeat-run difference are reported. Its prompt SHA is frozen before
agreement is computed.

### Part 2 — Block A

#### A1. Context length fix (backlog #38)

**Default model.** The default for `search_model`, `screening_model` and `extraction_model` becomes
`qwen2.5-coder:7b-ctx16k`. A new setting `min_context_length` (default 16384) is the smallest `num_ctx` a role model
may have, and `truncation_margin_tokens` (default 256) is the margin for the per-call guard.

**Shared Ollama helpers.** `native_root` and `configured_context_length` move from `eval/harness/ollama_check.py` into
a new `src/llm/ollama.py`, because `src` may not import `eval`. `eval` imports them from there. A new function
`check_context_lengths(models, base_url, minimum)` returns each model's `num_ctx` or raises `OllamaContextError` with
one of three messages:

*   Ollama is not reachable at `<root>`.
*   Model `<tag>` is not on the server; run `make ollama-models WHERE=<local|cluster>`.
*   Model `<tag>` has `num_ctx` `<n>` (or none set), below `<minimum>`; run `make ollama-models WHERE=<local|cluster>`.

Reading `num_ctx` from `/api/show` cannot see a server-wide `OLLAMA_CONTEXT_LENGTH`. A server that sets one gets the
third message even though its context is large enough. The message says so, and the README documents it. The shared
cluster deployment sets none.

**Where the check runs.** On the `test` profile it is skipped and makes no HTTP call.

*   At pipeline run start: `run_graph_in_background` calls it before the graph runs. On failure the run is finished as
    `failed` with the message, which the UI shows when it polls. The API itself starts even when Ollama is not
    reachable.
*   In the eval precheck: `run_eval` calls it for every role model after `precheck_models`. On failure the eval stops
    before any call. It replaces today's call that only records the extraction model's context length.

**Per-call guard.** `get_llm` returns a client whose `chat.completions.create` calls Instructor's
`create_with_completion`, reads `usage.prompt_tokens`, and raises `PromptTruncatedError` (role, model, tokens, `num_ctx`)
when `prompt_tokens ≥ num_ctx − truncation_margin_tokens`. Ollama reports the token count after cutting, so a cut
prompt shows up as a count close to `num_ctx`. Callers still get the parsed model back, so call sites do not change.
The role's `num_ctx` comes from the run-start check (cached per model); if that has not run, the guard reads it once.
`create_with_completion` itself stays unguarded, so `truncation_check`, which exists to measure cutting, still works.
The fake LLM on the `test` profile is not wrapped; the guard is unit-tested with a stub client that returns a usage
count.

**Provenance.** `RunProvenance` gains `context_lengths` (per model) and `ollama_version` (from `/api/version`). Both are
optional, so old provenance files still load. `score()` dumps provenance with `exclude_unset`, so re-scoring an old run
gives the same results file as before.

**Re-creating the models.** `make ollama-models WHERE=cluster|local` creates every derived model listed in the
committed `eval/ollama/models.txt` (one line each: derived name, Modelfile, base tag, pinned base digest). For each
model, `python -m eval.harness.ollama_models` (Python rather than shell, so it gets unit tests):

1.  pulls the base tag;
2.  refuses, naming both digests, if the base digest is not the pinned one;
3.  skips the model if it already exists with the expected `num_ctx`;
4.  otherwise creates it from the Modelfile.

On the cluster it uses `kubectl exec -n mas-project deploy/ollama-deployment`, so no pod name is copied by hand, and it
sends the Modelfile on standard input instead of `kubectl cp`. The qwen line pins base digest `dae161e27b0e`; A4 adds
the judge lines. The shared deployment is not changed.

**Not an experiment.** The fix gets a "fix, no metric" row in `experiments_2b.md`. The baseline already ran on the
derived model, so it is not re-run for the fix.

#### A2. Decision rule code

`eval/harness/compare.py` implements S1 exactly. It reuses the per-paper and per-field functions in
`eval/harness/scoring.py` (`retrieval_hit`, `field_found`, the screening decision lookup) rather than recomputing
them. `eval/reference.json` is created holding `reference_run`; A3 adds `latency_budget_s`.

#### A3. Latency budget and noise

Two more `make eval-run` runs on the cluster, after A1, back to back after a warm-up call. The budget is written to
`eval/reference.json` (S2), with the three run IDs. From the same three runs, the report gives the noise: screening
decisions that differ between runs (pass 1 of each), and extraction statuses that differ, as counts. The noise is
reported only.

#### A4. Judge build, selection and calibration

1.  **Pull the judges.** The GPU is a 40 GB slice of an A100, in the shared namespace `mas-project`. qwen at 16k plus
    `gpt-oss:20b` should fit, but other users of the namespace may hold memory. Before each pull, read free GPU memory
    in the pod (`nvidia-smi`, or `ollama ps` if `nvidia-smi` is not in the image). Pull only if the judge's size plus
    its 16k KV cache fits; otherwise wait or record why not. Then add `gpt-oss:20b` and `phi4:14b` with derived 16k
    Modelfiles to `eval/ollama/models.txt`, pin their base digests, and record the memory each takes next to qwen.
    `OLLAMA_MAX_LOADED_MODELS=1` means a judge evicts qwen. Judges never run during a timed run, and `run_eval`'s
    one-token precheck reloads qwen before timing starts.
2.  **Natural calibration run.** A calibration-only adapter variant, `phase1-k2`, runs the 6 extraction-gold papers
    with a retrieval top-k of 2 per query instead of 5. `retrieve_field_chunks` gains a `top_k` parameter that defaults
    to `RETRIEVAL_TOP_K`, so the pipeline is unchanged. It is not an experiment and is not compared.
3.  **Build the calibration set.** `python -m eval.harness.calibration build` writes about 30 items to
    `<data>/labeling/calibration_v1/`:
    *   16 natural: a seeded sample of the `found` values of the `phase1-k2` run, with that run's chunks;
    *   leave-one-out: `found` values of the baseline run and of the `phase1-k2` run whose gold quote is in a
        retrieved chunk, with every chunk that holds the quote removed (up to 6 in the first sheet, the rest kept for
        top-up);
    *   4 swaps: a baseline value of one paper with another paper's chunks, same field;
    *   perturbations up to 30: a baseline `found` value that contains a number, with the number changed, and the
        paper's own chunks.

    Each item is a context file plus one row in `labels.csv`. Items are shuffled with a fixed seed and get opaque IDs,
    so the owner cannot tell their kind or source.
4.  **Owner labels, blind.** For each item: `supported`, `partial` or `unsupported`, an `uninformative` flag (a generic
    value such as "empirical study", which counts as faithful), and an optional note. About 2 to 4 minutes per item,
    1 to 2 hours in total. The truth is always the owner's label, whatever the item's kind. If the labelled set has
    fewer than 8 unfaithful or fewer than 5 hard unfaithful values, more items are built and labelled until it does:
    the remaining leave-one-out items first, then number perturbations. Each top-up item costs about 3 minutes.
5.  **Freeze, then measure.** `python -m eval.harness.judge --calibration` refuses to run until every item is labelled.
    It records the prompt SHA in `eval/judge.json` before it computes agreement. It then runs the judges in S3 order,
    stopping at the first that passes. The kept judge runs once more with `--repeat`.

#### A5. Baseline numbers

The kept judge judges the reference run `20261127T160606-phase1-e7f7169`. Before that, check that its outputs folder
is synced to the data repository. Re-scoring writes faithfulness (calibrated) and correctness (marked uncalibrated) into
`eval/results/20261127T160606-phase1-e7f7169.json`. The Block A report `eval/reports/2b_block_a.md` gives these
numbers, the calibration table, the latency budget and the noise counts.

## Alternatives Considered

From the brief's "Alternatives Weighed" and from the author's choices while drafting.

### Context length (#38)

#### Alternative A: Server-wide `OLLAMA_CONTEXT_LENGTH=16384` on the cluster

*   **Pros**: no derived model, no make target, nothing lost on a pod restart beyond the base model.
*   **Cons**: changes a shared deployment; invisible to `/api/show`.
*   **Reason for Rejection**: Rejected by author: the shared cluster deployment is not changed.

#### Alternative B: Per-request `num_ctx` through `/v1` or the native `/api/chat`

*   **Pros**: the context size is set in code, not in a model.
*   **Cons**: the OpenAI-compatible endpoint takes no `num_ctx`. Passing it in `extra_body` is unproven. The native API
    bypasses Instructor's OpenAI path in `src/llm/client.py`.
*   **Reason for Rejection**: Rejected by author: unproven or a second client path, for no gain over a derived model.

#### Alternative C: #38 as a measured experiment

*   **Pros**: a number for the fix.
*   **Cons**: the baseline already ran at 16k, so the number would be "no change".
*   **Reason for Rejection**: Rejected by author: a fix with a test, not an experiment.

#### Alternative D: Check at API startup, or at all three sites

*   **Pros**: a misconfigured model is seen before anyone uses the UI.
*   **Cons**: under docker compose the backend crash-loops when the port-forward is not up yet. A pod restart during a
    session is still not caught.
*   **Reason for Rejection**: Rejected by author: the check runs at run start and in the eval precheck.

#### Alternative E: No per-call guard, or a guard that only records

*   **Pros**: no change to `get_llm`; or runs always finish.
*   **Cons**: with no guard, a prompt over 16k is cut silently. With a recording guard, a cut value is scored as if it
    were real unless someone reads the flag.
*   **Reason for Rejection**: Rejected by author: the guard raises.

### Decision rule

#### Alternative F: Pooled include and exclude counts (#41 as drafted)

*   **Pros**: one screening number.
*   **Cons**: gaining 5 excludes and losing 3 includes nets +2 and "improves".
*   **Reason for Rejection**: Rejected by author: one metric per decision kind, plus a hard include gate.

#### Alternative G: Every experiment against the frozen baseline

*   **Pros**: one fixed reference.
*   **Cons**: earlier kept changes mix into later comparisons, and tolerated single losses add up unseen.
*   **Reason for Rejection**: Rejected by author: each experiment is compared with the last accepted state; the phase end
    with the frozen baseline.

#### Alternative H: Reference read from `experiments_2b.md`, or always given by hand

*   **Pros**: no extra file.
*   **Cons**: parsing a Markdown table breaks when its format changes; a hand-given base differs between people.
*   **Reason for Rejection**: Rejected by author: a committed pointer file, `eval/reference.json`.

#### Alternative I: Threshold from measured noise (N = flips + 1)

*   **Pros**: follows the cluster's real noise.
*   **Cons**: the threshold moves with every noise measurement.
*   **Reason for Rejection**: Rejected by author: fixed at 2. The noise is still measured and reported.

#### Alternative J: One ordered outcome per field

*   **Pros**: status, faithfulness and correctness in one metric, ranking a made-up value below abstaining.
*   **Cons**: the ranking of the outcomes is itself a judgement call, and the metric is harder to read.
*   **Reason for Rejection**: Rejected by author: separate metrics, with faithfulness counted only where both runs
    report `found`.

#### Alternative K: Keep the macOS memory gate

*   **Pros**: catches a model that spills out of GPU memory.
*   **Cons**: no Phase 2b run is on the laptop.
*   **Reason for Rejection**: Rejected by author: dropped. A GPU-residency check for Block D goes to the backlog.

### Faithfulness calibration

#### Alternative L: Label the 30 baseline values

*   **Pros**: no extra run, realistic values.
*   **Cons**: the judge would be calibrated on the same values it is reported on.
*   **Reason for Rejection**: Rejected by author: calibration values are not baseline values.

#### Alternative M: A truncated-context run (2,050 tokens or `num_ctx 2048`)

*   **Pros**: many unfaithful values.
*   **Cons**: truncation removes the instructions, which gives broken output rather than subtle unfaithfulness. "What
    the model saw" would then need the tokenizer.
*   **Reason for Rejection**: Rejected by author after the review.

#### Alternative N: Another extraction model, or the same config on other papers

*   **Pros**: realistic values. Other papers keep the judged config exactly.
*   **Cons**: another model makes different errors and bars its family as judge. Other papers need page text that the
    data folder does not have.
*   **Reason for Rejection**: Rejected by author: a top-k 2 run of the same 6 papers.

#### Alternative O: Any mix of negatives, or no swaps at all

*   **Pros**: any mix is simplest; no swaps means every negative is realistic.
*   **Cons**: any mix lets easy swaps carry the 7/8. With no swaps, the 8 may not be reachable.
*   **Reason for Rejection**: Rejected by author: at least 5 hard unfaithful values, with at least 4 caught.

#### Alternative P: A string-overlap faithfulness check

*   **Pros**: no model, deterministic.
*   **Cons**: fails on paraphrased values.
*   **Reason for Rejection**: Rejected by the reviewers and the author.

### Judge provider

#### Alternative Q: Groq as primary judge

*   **Pros**: large models, no cluster GPU time.
*   **Cons**: the free-tier limits (assumed, not checked) allow about one per-paper pass a day. Model IDs are retired.
*   **Reason for Rejection**: Rejected by author after the review: Groq is the third choice.

#### Alternative R: A paid API judge, or qwen as judge

*   **Reason for Rejection**: Rejected by author: free budget only, and the judge is never the generating model or its
    family.

#### Alternative S: A narrower or wider family rule

*   **Pros**: "not in the judged run" leaves Block D free; "not the generating model" needs no table.
*   **Cons**: the first may need a second calibrated judge in Block D. The second lets a llama judge grade a llama
    candidate.
*   **Reason for Rejection**: Rejected by author: qwen, llama, gemma and mistral are barred for the whole phase.

#### Alternative T: Owner labels, or report-only faithfulness, if no judge passes

*   **Pros**: owner labels keep faithfulness exact; report-only costs nothing.
*   **Cons**: owner labels cost 1 to 2 hours per Block C experiment; report-only makes Block C's faithfulness goal
    uncheckable.
*   **Reason for Rejection**: Rejected by author: the Claude CLI is the last fallback.

#### Alternative U: One judge call per paper

*   **Pros**: about 5 times fewer tokens.
*   **Cons**: verdicts on one paper may influence each other.
*   **Reason for Rejection**: Rejected by author: the cluster judge is free, so time is the only cost. Re-decided only
    for Groq or the Claude CLI.

### Search judge

#### Alternative V: Calibrate the search judge in Block A against the Phase 2a gold labels

*   **Cons**: circular, because the same model and prompt made the gold. It would make zero calls in Block A.
*   **Reason for Rejection**: Rejected by author: moved to Block B.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Privacy and data flow.** The cluster judge keeps everything on the university cluster. Paper chunks go to Groq
    or Anthropic only if the judge order reaches them. All papers are public open-access papers. No owner labels or
    full text are committed, only counts.
*   **Cost.**
    *   Owner time: 1 to 2 hours of labeling, more if top-up items are needed.
    *   Cluster GPU time: 2 baseline runs (about 4 to 5 minutes each), 1 top-k 2 run, and judge passes. Each pass is
        about 30 calls of about 9 to 11k tokens: one calibration pass per tried judge, one repeat pass, and the
        baseline pass.
    *   No money.
*   **Determinism.** Judges run at temperature 0, and verdicts are cached by key. Re-scoring never calls a model. The
    repeat pass measures what caching hides.
*   **Rollback.** The default model is a setting. Setting `*_MODEL=qwen2.5-coder:7b` with `MIN_CONTEXT_LENGTH=0`
    restores the old behaviour, which is useful only for `truncation_check`.

--------------------------------------------------------------------------------

### Additional Resources

*   [Block A concepts brief](../reviews/2b_block_a_concepts_brief.md)
*   `eval/reports/2a_baseline.md`: error analysis, cluster run
*   `docs/designs/eval.md`: harness, latency formula, the superseded G10 rule
*   `docs/plan_v2.md` sections 7, 8, 10, 11

### Future Improvements

These go to `docs/backlog.md`:

*   An owner spot-check of model-labelled search papers (Block B).
*   An `ollama ps` check that a Block D candidate runs fully on the GPU.
*   A token-count latency proxy that is less noisy than wall-clock time on a shared GPU.
*   A test that `eval/reference.json` names the run of the last `keep` row in `experiments_2b.md`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

Commits follow the order below. Each commit ticks its plan box and updates `docs/STATUS.md` (Definition of Done).

### Target Files to Create/Modify

#### Step 1: design and doc amendments

1.  **`docs/designs/phase2b.md`** (Create). This document, as the final design. Blocks B to D later add their own
    sections below "Block A".
2.  **`docs/plan_v2.md`** (Modify):
    *   §5.1 (line 85): judges run on the cluster's Ollama; Groq and the Claude CLI are fallbacks.
    *   §7 (lines 165 to 167): remove `judge` from the `get_llm` roles and say judges are eval-only (S3). Name the
        derived 16k default.
    *   §8 (line 188): replace "never the model that generated the output" with the family rule.
    *   §10 Block A: tick "Brainstorm and design section". Reword the #41 item to "Decision rule (S1) and
        `eval-compare`, settles #41". Add "Latency budget and noise from 3 cluster runs".
    *   §11: the margin (S2), and the Block C check by the harness formula with one retry.
    *   §12 (lines 338 and 342): pod restart → `make ollama-models`; Groq is the third-choice judge.
3.  **`docs/architecture.md`** (Modify):
    *   the per-call guard in "LLM access";
    *   `src/llm/ollama.py`;
    *   the eval-only judge, as the one client built outside `get_llm`;
    *   the eval import rule: other `eval/` modules may import `src/llm/settings.py` and `src/llm/ollama.py`, a
        plain HTTP helper that is not an LLM client.
4.  **`docs/designs/eval.md`** (Modify):
    *   the status line (line 4) names the superseded parts;
    *   "Model-selection rule for Phase 2b (G10)" gets a superseded note linking to S1;
    *   the NFR "Claude only for one-time labeling" (lines 859 to 862) gets the last-fallback exception.
5.  **`docs/decisions.md`** (Modify). One row each:
    *   the run-start check and the raising guard;
    *   the `eval/reference.json` pointer;
    *   the top-k 2 calibration run;
    *   the hard-negative minimum;
    *   the barred families and the two cluster judges;
    *   the Claude CLI as last fallback;
    *   one call per value;
    *   the old hard-errors gate replaced;
    *   the Block C latency check by the harness formula.
6.  **`docs/experiments_2b.md`** (Modify). Replace the paraphrased rule in the header with a link to S1, and say the
    reference is `eval/reference.json`.
7.  **`AGENTS.md`** (Modify). In "Phase 2b rules", replace the paraphrase with a link to S1. Name the default model
    and `make ollama-models` in "Setup & running".
8.  **`docs/STATUS.md`** (Modify). The next step is A1.

#### Step 2: A1, context length fix

9.  **`src/llm/settings.py`** (Modify). The three role defaults become `qwen2.5-coder:7b-ctx16k`. Add
    `min_context_length: int = 16384` and `truncation_margin_tokens: int = 256`.
10. **`src/llm/ollama.py`** (Create):
    *   `native_root`, and `configured_context_length` (moved, same signatures);
    *   `OllamaContextError`;
    *   `check_context_lengths(models, base_url, minimum) -> dict[str, int]`, with the three messages and an
        `OLLAMA_CONTEXT_LENGTH` hint in the third;
    *   `ollama_version(base_url) -> str` from `/api/version`;
    *   a per-process cache of checked `num_ctx` values, read by the guard.
11. **`src/llm/client.py`** (Modify):
    *   `PromptTruncatedError`;
    *   a pure `check_prompt_fits(role, model, prompt_tokens, num_ctx, margin)`;
    *   on the `local` profile, `create` is replaced by a function that calls `create_with_completion`, applies the
        check and returns the parsed model;
    *   `create_with_completion` stays unwrapped; the fake LLM is untouched.
12. **`src/api/main.py`** (Modify). `run_graph_in_background` calls `check_context_lengths` (through
    `asyncio.to_thread`) for the three role models before `start_run`, unless the profile is `test`. A failure goes
    to the existing `except` path, which finishes the run `failed` with the message.
13. **`eval/harness/ollama_check.py`** (Modify). Drop the moved functions and import them from `src/llm/ollama.py`.
14. **`eval/harness/run.py`** (Modify). After `precheck_models`, call `check_context_lengths` for every role model.
    Record `context_lengths` and `ollama_version`. Keep filling `context_length` with the extraction model's value.
15. **`eval/harness/records.py`** (Modify). `RunProvenance` gains `context_lengths: dict[str, int] | None = None` and
    `ollama_version: str | None = None`.
16. **`eval/harness/scoring.py`** (Modify). `provenance.model_dump(exclude_unset=True)`, so an old run re-scores to
    the same file.
17. **`eval/ollama/models.txt`** (Create). One line: `qwen2.5-coder:7b-ctx16k eval/ollama/Modelfile qwen2.5-coder:7b
    dae161e27b0e`.
18. **`eval/harness/ollama_models.py`** (Create). `python -m eval.harness.ollama_models --where cluster|local`,
    following the A1 steps. `--where cluster` runs commands through `kubectl exec -n mas-project
    deploy/ollama-deployment`; `--where local` runs the local `ollama` CLI. Subprocess calls go through one function,
    so tests can replace it.
19. **`Makefile`** (Modify). `ollama-models: python -m eval.harness.ollama_models --where $(WHERE)`.
20. **`.env.example`**, **`README.md`**, **`deploy/NOTES.md`**, **`eval/README.md`** (Modify):
    *   the default tag;
    *   `MIN_CONTEXT_LENGTH` and `TRUNCATION_MARGIN_TOKENS`;
    *   `make ollama-models` replaces the hand-run `kubectl exec` and `kubectl cp` steps in `eval/README.md`;
    *   local setup creates the derived model;
    *   the `OLLAMA_CONTEXT_LENGTH` false-failure note.
21. **Tests** (Modify):
    *   `tests/unit/test_settings.py:15-17`, `tests/unit/test_run_status.py:87-89` and
        `tests/integration/test_restart.py:107`: the new default.
    *   `tests/unit/eval/test_ollama_check.py`: imports.
    *   `tests/unit/eval/test_run_dry.py`: the check runs in the precheck; the new provenance fields.
22. **Tests** (Create or extend):
    *   `tests/unit/test_ollama_context.py`: large enough, unset, too low, 404, unreachable, version read.
    *   `tests/unit/test_llm_client.py`: the guard raises at `num_ctx − margin`, passes below it, returns the parsed
        model, and leaves `create_with_completion` unwrapped; the `test` profile still returns the fake.
    *   `tests/unit/test_run_status.py`: a failed check finishes the run `failed` with the message, and on the
        `test` profile no HTTP call is made (`requests` patched to fail).
    *   `tests/unit/eval/test_ollama_models.py`: digest mismatch refuses; an existing model is skipped; a missing
        model is created; the cluster command form.
    *   `tests/unit/eval/test_scoring.py`: re-scoring a fixture with old-style provenance gives the same JSON.
23. **`docs/experiments_2b.md`** (Modify). Row "#38: derived 16k model as default; fix, no metric".
24. **`docs/backlog.md`** (Modify). #38 → Done.

#### Step 3: A2, decision rule code

25. **`eval/harness/compare.py`** (Create):
    *   `compare(base_dir, cand_dir, gold_dir, target, judge) -> Comparison`, a dataclass with per-metric wins,
        losses, net, a worse flag, each gate, the verdict and warnings;
    *   `render(Comparison) -> str`, the Markdown block;
    *   `main`, with `BASE` read from `eval/reference.json` when not given.

    It reuses `retrieval_hit`, `field_found` and the screening lookups from `scoring.py`. It reads faithfulness and
    correctness from judgments when both runs have them for the judge in `eval/judge.json`, and otherwise marks those
    rows "not judged". If the target is one of them and they are not judged, it refuses.
26. **`eval/reference.json`** (Create). `{"reference_run": "20261127T160606-phase1-e7f7169"}`.
27. **`Makefile`** (Modify). `eval-compare: python -m eval.harness.compare --cand $(CAND) --target $(TARGET)
    $(if $(BASE),--base $(BASE))`.
28. **`tests/unit/eval/test_compare.py`** (Create). Each metric's wins and losses on fixture runs:
    *   the include gate fails on one newly missed include, even when every other metric gains;
    *   a model `uncertain` counts as "not include" and "not exclude";
    *   gold `uncertain` papers are left out;
    *   net exactly 2 keeps and net 1 does not;
    *   losses − wins exactly 2 on a guard rejects, and 1 does not;
    *   comparing a run with itself gives `no change`;
    *   different `gold_version` or an incomplete run is refused;
    *   a digest difference warns;
    *   `search_precision` is unpaired;
    *   a judged target without judgments is refused.
29. **`docs/backlog.md`** (Modify). #41 → Done (S1).

#### Step 4: A3, latency and noise

30. **`eval/harness/noise.py`** (Create). `python -m eval.harness.noise <run_id> <run_id> <run_id>` prints the
    screening and extraction-status flips across the runs, and the budget (S2). Reused by the A3 report only.
31. **`tests/unit/eval/test_noise.py`** (Create). Flips counted on fixtures; budget = 1.2 × max.
32. **`eval/reference.json`** (Modify). Add `latency_budget_s` and `latency_runs`.
33. **`eval/results/<two new run IDs>.json`** (Create, written by `make eval-run`).

#### Step 5: A4, judge

34. **`eval/ollama/Modelfile.gpt-oss-20b`**, **`eval/ollama/Modelfile.phi4-14b`** (Create). `FROM <base>`,
    `PARAMETER num_ctx 16384`. Two lines in `eval/ollama/models.txt` with the pinned base digests.
35. **`src/pipeline/ingestion/retrieval.py`** (Modify). `retrieve_field_chunks(..., top_k: int = RETRIEVAL_TOP_K)`.
36. **`eval/harness/adapters/phase1.py`** (Modify). The adapter takes `retrieval_top_k`. `Phase1K2Adapter` (name
    `phase1-k2`, top-k 2) is used for calibration only.
37. **`eval/harness/adapters/__init__.py`** (Modify). Register `phase1-k2`.
38. **`eval/harness/families.py`** (Create). `FAMILIES` maps a tag prefix to a family (`qwen`, `llama`, `gemma`,
    `mistral`, `gpt-oss`, `phi`, `anthropic`, and DeepSeek-R1 distills by base). `BARRED = {qwen, llama, gemma,
    mistral}`. `family(tag)` raises on an unknown tag.
39. **`eval/harness/judge_prompts.py`** (Create). The faithfulness and correctness system prompts and schemas,
    `PROMPT_VERSION`, and `prompt_sha()`.
40. **`eval/harness/judge_clients.py`** (Create). `OllamaJudge`, which uses the OpenAI SDK with Instructor JSON mode on
    `OLLAMA_BASE_URL`, at temperature 0, and returns a validated verdict. One `Judge` protocol, so Groq and Claude CLI
    clients can be added if they are reached.
41. **`eval/harness/judge.py`** (Create):
    *   `judge_run(run_dir, judge)` builds per-value inputs (context rebuilt from `retrieval.json`), checks the family
        rule against the provenance, skips cached keys, calls the judge, applies the quote check, and writes
        `judgments/<judge_id>/faithfulness.json` and `correctness.json`;
    *   `--repeat` writes to `repeat/`;
    *   `--calibration` runs on the calibration set, refuses while any label is missing, records the prompt SHA, tries
        the judges in order, and writes `eval/judge.json`.
42. **`eval/harness/records.py`** (Modify). `FaithfulnessVerdict`, `CorrectnessVerdict`, `Judgment` (key, input
    summary, verdict, flags), `CalibrationItem`.
43. **`eval/harness/calibration.py`** (Create):
    *   `build(data_root, k2_run, base_run, seed)` makes the A4 item mix, writes the context files and `labels.csv`,
        and keeps the item kinds in a separate `key.json` that the labeling sheet does not show;
    *   `agreement(labels, verdicts) -> CalibrationResult`, with the 2×2 table, recall by kind, the three pass checks
        (scaled thresholds) and the repeat difference;
    *   `top_up(...)` adds perturbation items.
44. **`eval/harness/scoring.py`** (Modify). If `eval/judge.json` exists and the run has judgments for that judge, add a
    `faithfulness` section (faithful/judged, pooled and per field) and a `correctness` section marked
    `"calibrated": false`.
45. **`eval/judge.json`** (Create, written by `--calibration`).
46. **`Makefile`** (Modify). `eval-judge: python -m eval.harness.judge $(RUN)` and `eval-calibrate`.
47. **Tests** (Create):
    *   `tests/unit/eval/test_families.py`: barred, unknown, distills.
    *   `tests/unit/eval/test_judge.py`:
        *   the rebuilt context equals the chunks in `phase1`'s `extraction_messages` for a fixture paper;
        *   the faithfulness input has no gold quote, and the correctness input has no chunks;
        *   a quote not in the context counts as unfaithful;
        *   cached keys are skipped and `--repeat` ignores them;
        *   a family clash is refused;
        *   `not_found` values are not judged.
    *   `tests/unit/eval/test_calibration.py`:
        *   the item mix and counts;
        *   seeded shuffling and opaque IDs;
        *   kinds hidden from `labels.csv`;
        *   refusal while unlabelled;
        *   the pass arithmetic at 26/30, 25/30, 7/8, 6/8, 4/5 and 3/5, and scaled for 34 items;
        *   top-up when hard unfaithful values are fewer than 5.
    *   `tests/unit/eval/test_phase1_adapter.py`: top-k 2 is passed through; the default stays 5.
    *   `tests/unit/eval/test_scoring.py`: the judgment sections, and no change without `eval/judge.json`.

#### Step 6: A5 and block close

48. **`eval/results/20261127T160606-phase1-e7f7169.json`** (Modify, by `make eval-score`). It gains the faithfulness
    and correctness sections.
49. **`eval/reports/2b_block_a.md`** (Create). The latency budget and noise, the calibration result (2×2 table, recall
    by kind, repeat difference, judge tried and kept), and the baseline faithfulness and correctness.
50. **`docs/findings.md`** (Modify). The baseline faithfulness finding, with evidence.
51. **`docs/backlog.md`** (Modify). The Future Improvements items, at the next free numbers.
52. **`docs/reviews/2b_block_a_drift_check.md`** (Create) and **`docs/notes/phase2b_explanations.md`** (Create, Block
    A section).
53. **`docs/plan_v2.md`**, **`docs/STATUS.md`** (Modify). Tick the boxes and move on to Block B.

### Verification Plan

*   **Unit tests:** `make test`. All new tests above pass. The golden transcript
    (`tests/e2e/test_golden_transcript.py`) is unchanged, because the `test` profile's fake LLM is not wrapped.
*   **Static analysis & linting:** `ruff check src tests eval`, `ruff format --check src tests eval`.
*   **Integration:** `make integration` (`test_restart.py` with the new default).
*   **On the cluster**, in order:
    1.  `make ollama-models WHERE=cluster` twice; the second run changes nothing.
    2.  `python -m eval.harness.truncation_check` reports no truncation.
    3.  A `make eval-run` with `EXTRACTION_MODEL=qwen2.5-coder:7b` stops with the `num_ctx` message.
    4.  Two `make eval-run`.
    5.  `make eval-compare CAND=<baseline> TARGET=extraction_found` gives `no change`.
    6.  The `phase1-k2` run, then calibration, then `--repeat`, then judging the baseline, then `make eval-score`.
*   **Block A done when:**
    *   the goals G1 to G6 are met;
    *   or the design records why one is not; for example, if no judge passes, the reason, the 2×2 tables and the
        owner-label numbers go into this section.

--------------------------------------------------------------------------------

*Drafted with EGM*
