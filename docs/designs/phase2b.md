# Phase 2b — Shared rules and Block A (Setup and judges)

*   **Owner and author:** Mohamed Elsayed ("the owner" below)
*   **Status:** Implemented; Block A closed 2026-11-29 (G5 met with caveats, see [the report](../../eval/reports/2b_block_a.md))
*   **Date:** 2026-11-28
*   **Predecessor:** [Block A concepts brief](../reviews/2b_block_a_concepts_brief.md); owner decisions in
    [decisions.md](../decisions.md) (2026-11-28 rows)
*   **Review:** [consolidated review report](../reviews/2b_block_a_consolidated_review_report.md); this revision
    applies its action items A1 to A30

--------------------------------------------------------------------------------

## Overview

Phase 2b improves the pipeline in four blocks, A to D ([plan section 10](../plan_v2.md#phase-2b--pipeline--v04)):

*   **Block A, Setup and judges** (this design): no experiment; it builds what every later experiment depends on.
*   **Block B, Paper selection:** screening and search.
*   **Block C, Paper reading:** chunking, retrieval and extraction.
*   **Block D, Models and close:** the model per role, chosen by numbers.

Each block runs experiments on the university cluster's Ollama and keeps a change only if it passes the decision rule
([S1](#s1-decision-rule)). Block A builds:

1.  **A pipeline that stops with an error instead of running on a truncated prompt** ([#38](../backlog.md)). Ollama
    keeps only the last ~2,050 tokens of a longer prompt unless the model sets a larger `num_ctx` (measured on the
    laptop, `eval/reports/2a_baseline.md`). The derived model `qwen2.5-coder:7b-ctx16k` becomes the default, and the
    pipeline checks the context size before it runs.
2.  **One written decision rule** that says, for every metric, what counts as a win and a loss, and when a change is
    kept. It replaces the paired model-selection rule in [eval.md](eval.md) and settles [#41](../backlog.md).
3.  **A latency budget** measured from three cluster baseline runs.
4.  **A faithfulness judge** that scores whether each extracted value is supported by the text the model was given,
    checked against the owner's hand labels before its numbers are used, and an uncalibrated **correctness judge**
    that scores whether a value matches the gold quote.
5.  **The baseline's faithfulness and correctness numbers**, so Block C has something to beat.

The Technical Plan has two parts: [Part 1, Shared rules](#part-1--shared-rules-all-blocks) (S1 to S3), which Blocks B
to D link to rather than copy, and [Part 2, Block A](#part-2--block-a) (A1 to A5).

## The Problem

Phase 2a measured the baseline but left four gaps that would let a Phase 2b experiment be kept or rejected for the
wrong reason.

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
can ever improve it (#41). A rule that pools includes and excludes would let a change trade lost includes for gained
excludes, which is the wrong trade for a literature review.

**Faithfulness is not measured at all.** The Phase 2a error analysis found that for 20 of the 25 values the baseline
reported as `found`, the gold passage was not in the model's context. Those values may be guessed. No metric shows
this today, so a Block C change that makes the model guess less, or guess more, would go unseen.

**The latency budget has no margin.** The cluster figure of 145.4 s comes from one run on a shared GPU, so normal
timing noise could fail a change that meets every other criterion.

## Goals

Each goal is checked at the end of Block A.

*   **G1. No silent truncation** ([A1](#a1-context-length-fix-backlog-38)). The pipeline default is
    `qwen2.5-coder:7b-ctx16k`. A run against a model whose `num_ctx` is unset or below `min_context_length` stops
    before its first LLM call, with a message that names the model and the make target that fixes it. Every
    local-profile LLM call raises `PromptTruncatedError` when one attempt's prompt plus output fills the context.
    Unit tests cover: context large enough, unset, too low, model not found (404), Ollama unreachable, the `test`
    profile making no HTTP call, and the guard (raises at the limit, not below it, not on summed retry counts). On the
    cluster, `truncation_check` reports no truncation, and an oversized probe prompt trips the guard twice.
*   **G2. One-command recovery after a pod restart** (A1). A make target re-creates the derived models, refuses to
    proceed if a base model's digest is not the pinned one, and does nothing harmful if a model already exists.
*   **G3. One tested decision rule** ([S1](#s1-decision-rule), [A2](#a2-decision-rule-code)). A committed table gives
    each metric its unit, its population, what counts as a win and a loss, and its kind. A comparison tool reads two
    runs and prints the wins, losses, gates and the verdict (`keep`, `reject` or `no change`). Fixture tests cover each
    metric and gate, a net of exactly 2 (keep) and of 1 (not kept), and comparing a run with itself (`no change`).
    This settles #41.
*   **G4. A recorded latency budget** ([S2](#s2-latency-budget), [A3](#a3-latency-budget-and-noise)). The slowest of
    three cluster baseline runs, times 1.2, with the fixed search component stated. The same three runs report the
    noise between identical runs, and the noise tripwire in A3 is checked.
*   **G5. A calibrated faithfulness judge** ([S3](#s3-judge-contract), [A4](#a4-judge-build-selection-and-calibration)).
    The selected judge passes the S3 calibration gate on about 30 owner-labelled items, including at least 8
    unfaithful and at least 5 hard unfaithful values. No item pairs a baseline value with its own baseline context;
    synthetic items may reuse a baseline value with another context or with a changed number. The full 2×2 table and
    the number of judges and prompts tried are reported.
*   **G6. Baseline numbers** ([A5](#a5-baseline-numbers)). Faithfulness (calibrated) and correctness (reported
    without calibration, marked as such) for the cluster reference run `20261127T160606-phase1-e7f7169`.

## Non-Goals

*   **Changing the shared cluster Ollama deployment**, including a server-wide `OLLAMA_CONTEXT_LENGTH`. The deployment
    is shared and not ours to change.
*   **Treating #38 as an experiment.** The baseline already ran at 16k, so no metric should move. It gets a "fix, no
    metric" row in `experiments_2b.md`, not a measured comparison.
*   **The search judge and live search re-runs.** Every baseline top-10 paper already has a gold label, so a search
    judge would make zero calls in Block A. It moves to Block B, where the first search experiment needs it.
    `search_precision` is implemented there too.
*   **Per-call charges.** The Claude CLI, already used for gold labeling, runs on the owner's existing subscription. It
    is the faithfulness judge only as the last fallback, and never the correctness judge.
*   **A string-overlap faithfulness checker.** It fails on paraphrased values.
*   **Judging or guarding contexts over 16k.** No Block A or B prompt comes near it. Block C's full-paper experiment
    brings its own derived model and settles how such contexts are judged.
*   **Evidence pointers (chunk, page) per extracted field.** That is a Block C candidate.
*   **Derived `num_ctx` models for Block D candidate models.** Block D creates its own.
*   **Any improvement to screening, search, retrieval or extraction.** Those are Blocks B to D.

## Decisions and Open Questions

The owner settled Q1 to Q6 while drafting (2026-11-28). The smaller choices made while drafting and in the review are
written in the sections they belong to, and recorded in [decisions.md](../decisions.md).

| # | Question | Decision | Where |
| --- | --- | --- | --- |
| Q1 | Second calibration source | A run of the 6 extraction-gold papers that keeps the top 2 retrieved chunks per field instead of 5 (`phase1-k2`); fewer chunks leave the model more to guess | [A4](#a4-judge-build-selection-and-calibration) |
| Q2 | Where the `num_ctx` check runs; per-call guard | At pipeline run start and in the eval precheck. A per-call guard in `get_llm` raises on a truncated prompt | [A1](#a1-context-length-fix-backlog-38) |
| Q3 | Judge-family rule | No judge from qwen or a family Block D may test (llama, gemma, mistral) | [S3](#s3-judge-contract) |
| Q4 | No judge passes | The Claude CLI is the last fallback, for faithfulness only | [S3](#s3-judge-contract) |
| Q5 | Where the last accepted state is recorded | A committed pointer file, `eval/reference.json` | [S1](#s1-decision-rule) |
| Q6 | Mix of unfaithful values | At least 5 hard unfaithful values; the judge must catch at least 4 of them | [S3](#s3-judge-contract) |
| Q7 | **Moot (2026-11-29).** Groq and Claude CLI call unit; gpt-oss was selected, so those judges were not built | Faithfulness is judged one value per call. If the judge falls back to Groq or the Claude CLI, the owner re-decides this, because per-value calls cost about 5 times more tokens than per-paper calls | [S3](#s3-judge-contract) |

## Critical User Journeys (CUJs)

### CUJ 1: Recover after a cluster pod restart

*   **Given**: the cluster's Ollama pod restarted, so every pulled and derived model is gone; the port-forward is open
    ([deploy/NOTES.md](../../deploy/NOTES.md)).
*   **When**: the owner runs `make ollama-models WHERE=cluster`.
*   **Then**: each base model in `eval/ollama/models.txt` is pulled and its digest checked against the pinned one. Each
    derived 16k model is created. A second run of the command changes nothing and prints "nothing to do". If a base
    digest differs, the command stops and names both digests, and nothing is created. Because a model's identity is
    its base digest plus its Modelfile ([S3](#s3-judge-contract)), cached judge verdicts and `eval/judge.json` stay
    valid.

### CUJ 2: A run on a model without enough context

*   **Given**: `EXTRACTION_MODEL=qwen2.5-coder:7b` (no `num_ctx`) is set by mistake.
*   **When**: the owner starts a review in the UI, or runs `make eval-run`.
*   **Then**: no LLM call is made. The UI run ends `failed` with "Pipeline failed: Ollama model 'qwen2.5-coder:7b'
    sets no num_ctx; it needs at least 16384. Run make ollama-models WHERE=<local|cluster>. A server-wide
    OLLAMA_CONTEXT_LENGTH is not visible to this check." The eval stops with the same message, without the prefix.

### CUJ 3: A prompt longer than the context (a configuration error)

*   **Given**: a misconfigured experiment, for example a Block C full-paper run of about 40k tokens on the 16k model.
*   **When**: an extraction call returns.
*   **Then**: the guard sees that this attempt's `prompt_tokens + completion_tokens` is at least 16128 (16384 − 256)
    and raises `PromptTruncatedError`, naming the role, model, token count and `num_ctx`. The eval records that
    paper's extraction as an error, and the run stays `complete`. `eval-compare` shows the failed-calls gate failing.
    The experiment row records the run as invalid ("prompt longer than the context"), not as a rejected change; the
    experiment needs a derived model with a larger `num_ctx`.

### CUJ 4: Decide an experiment

*   **Given**: an `experiments_2b.md` row names the change and its target metric, and the candidate run is complete and
    judged.
*   **When**: the owner runs `make eval-compare CAND=<run_id> TARGET=extraction_found`.
*   **Then**: the tool compares the candidate with the run in `eval/reference.json` and prints wins, losses, worse flags,
    gates and the verdict as a Markdown block. If the verdict is `keep`, the same commit adds the block to the row,
    adds the output of `make eval-compare CAND=<run_id> TARGET=extraction_found BASE=20261127T160606-phase1-e7f7169`
    for information, and moves the pointer to the candidate.

### CUJ 5: Calibrate the faithfulness judge

*   **Given**: the `phase1-k2` run is saved and the calibration set is built.
*   **When**: the owner labels every item in `labels.csv`, then runs `make eval-calibrate JUDGE=gpt-oss-20b-ctx16k`.
*   **Then**: that one judge is scored against the labels. The attempt is recorded in
    `eval/calibration/gpt-oss-20b-ctx16k/`. On a pass the judge is written to `eval/judge.json` with its prompt SHA and
    2×2 table. On a fail the owner may make one prompt revision (one per judge and set) or move to the next judge
    in the S3 order. A run started before every item is labelled is refused.

## Technical Plan (Architecture)

### How the pieces fit

```text
Block A builds:
  A1  make ollama-models   -> derived 16k models on the cluster (qwen + judges)
      src/llm/ollama.py    -> num_ctx check at run start and in the eval precheck; the prompt guard
  A2  eval/harness/compare.py, eval/reference.json
  A4  eval/harness/judge.py, calibration.py, eval/judge.json

Every Phase 2b experiment then runs:
  make eval-run    -> <data>/outputs/<run_id>/  (provenance, screening, retrieval, extraction, timings)
  make eval-judge  -> <data>/outputs/<run_id>/judgments/<judge_id>/*.json  (eval-only client, cached)
  make eval-score  -> eval/results/<run_id>.json  (reads judgments; never calls a model)
  make eval-compare CAND=<run_id> TARGET=<metric>  (BASE defaults to eval/reference.json)
                   -> wins, losses, gates, verdict -> the experiments_2b.md row
```

`<data>` is the local clone of the private data repository (`EVAL_DATA_DIR`, see [eval/README.md](../../eval/README.md)).
The pipeline's `local` profile is the one every real run uses, cluster runs included; the `test` profile uses the fake
LLM and makes no network call ([plan section 7](../plan_v2.md#7-llm-layer)).

### Part 1 — Shared rules (all blocks)

#### S1. Decision rule

Every Phase 2b experiment is one change, run on the cluster, and compared with the **reference run**. The reference run
is the last accepted state. Its run ID is in the committed file `eval/reference.json`, which starts as the cluster
baseline `20261127T160606-phase1-e7f7169`. When an experiment is kept, its run becomes the reference, and the same
commit updates `eval/reference.json` and adds the experiment's row to `experiments_2b.md`. The row also carries a
comparison against the frozen baseline, for information, so losses that add up over several kept changes stay
visible. The phase end (Block D) is reported against the frozen baseline.

Before an experiment runs, its `experiments_2b.md` row names its **target metric**. The **guards** are every row of
the table below whose kind is "Target or guard", except the target. `correctness` and the gates are not guards.

| Metric | Unit and population | Win | Loss | Kind |
| --- | --- | --- | --- | --- |
| `screening_include` | Paper; gold includes in the screening set (22) | Cand `include`, ref not `include` | Ref `include`, cand not `include` | Target or guard |
| `screening_exclude` | Paper; gold excludes in the screening set (36) | Cand `exclude`, ref not `exclude` | Ref `exclude`, cand not `exclude` | Target or guard |
| `search_precision` | Relevant top-10 slot, pooled over 3 topics (30); not paired | Cand count − ref count, when positive | Ref count − cand count, when positive | Target or guard, from Block B |
| `retrieval_recall` | Gold `found` field (29) | Gold quote in cand's top 5, not in ref's | The reverse | Target or guard |
| `extraction_found` | Gold `found` field (29) | Cand `found`, ref `not_found` | The reverse | Target or guard |
| `faithfulness` | (Paper, field) that **both** runs report `found` | Cand faithful, ref unfaithful | The reverse | Target or guard |
| `correctness` | (Paper, field) gold `found` and reported `found` by both | Cand correct, ref not | The reverse | Report only (uncalibrated) |
| Include gate | Gold includes | — | Any gold include that ref includes and cand does not | Gate: 0 allowed |
| Failed-calls gate | `screening_1` `failed` records plus extraction errors | — | Cand count > ref count | Gate |
| Latency gate | The candidate run's latency estimate (the harness formula, stored as `latency_budget_s` in its results file) | — | Above the budget in S2 | Gate |

**Verdict.** A metric is **worse** when losses − wins ≥ 2.

*   **`reject`**: any gate fails, or any guard is worse.
*   **`keep`**: not rejected, and on the target metric wins − losses ≥ 2.
*   **`no change`**: everything else, for example a target net of +1. Only `keep` moves the pointer.

A guard that is not measured for both runs (`faithfulness` without judgments for the current judge;
`search_precision` before Block B) is printed as "not measured" and skipped. A target that is not measured is refused.

Notes on the table:

*   Screening reads `screening_1.json`. The harness screens every paper twice to measure noise within a run; the
    scores use pass 1.
*   Gold `uncertain` papers (2) are left out of both screening metrics. A model `uncertain` counts as "not include" and
    "not exclude". If Block B sends `uncertain` papers downstream (#37), it revisits this with a `decisions.md` row.
*   The include gate is the hard version of the `screening_include` loss: any single newly missed gold include fails
    the experiment, whatever else improves. This settles #41: pooled counts can no longer trade a lost include for
    gained excludes.
*   The old "hard errors" gate in `eval.md` is replaced. The include half is the include gate; the exclude half (gold
    exclude, model include) is a loss on `screening_exclude`.
*   A call that fails on the infrastructure (connection error, timeout) already makes the run `incomplete`, and the
    comparison tool refuses incomplete runs, so a dropped port-forward is re-run, never counted as a failed call.
*   The threshold is fixed at 2 by the owner, for every metric. It replaces both the flip-based threshold in `eval.md`
    (N = flips + 1) and the link between the faithfulness gate and the judge's repeat-run difference: one threshold
    for all metrics is simpler to apply, and the repeat difference is reported (S3), with Block C deciding its use
    (next note).
*   **Handed to Block C.** Before its first extraction or retrieval experiment, Block C settles, each with a
    `decisions.md` row: (a) whether dropping an unfaithful guess (ref `found` and unfaithful, cand `not_found`) still
    counts as an `extraction_found` loss; (b) how the judge's measured disagreement affects a faithfulness win; (c)
    the recall depth if an experiment changes top-k. Until then the rows apply as written.

The rule replaces `docs/designs/eval.md`, "Model-selection rule for Phase 2b (G10)", which is marked superseded. The
macOS memory gate is dropped, because all Phase 2b runs are on the cluster.

**Comparison tool.** `make eval-compare CAND=<run_id> TARGET=<metric> [BASE=<run_id>]` reads the two outputs folders
(and their judgments, if present), computes every row of the table, and prints a Markdown block: wins, losses, net and
the worse flag per metric; each gate; the verdict. The block is pasted into the experiment's row. It refuses when the
two runs have different `gold_version` values, or when either run is `incomplete`. It prints one warning line when a
role model's identity or the Ollama version differs between the runs (S3, "Model identity").

#### S2. Latency budget

The budget is computed once, in Block A, and stored in `eval/reference.json` as `latency_budget_s`:

```text
latency_budget_s = 1.2 × max(latency estimate of the 3 cluster baseline runs)
```

*   The 3 runs are the existing baseline `20261127T160606-phase1-e7f7169` and two new runs made after A1, with the
    same model identities, back to back after one warm-up call.
*   A run's latency estimate is the existing harness formula ([eval.md](eval.md), "Latency budget"), stored as
    `latency_budget_s` in its results file: search time + 25 × screening time per paper + 10 × retrieval-plus-extraction
    time per paper. The 25 and 10 are the papers a `new_topic` run with `target_included` = 10 screens and extracts.
*   The search part (27.9 s) is the mean `duration_s` of the frozen laptop search snapshots. It is the same constant in
    every run until Block B re-runs search live; then Block B states how it changes the budget.
*   Taking the slowest run and also adding 20% counts the margin twice. The owner chose this to absorb the shared GPU's
    timing noise.
*   **One retry.** If the latency gate fails, the candidate is run once more and the gate is checked on that second
    run; the other metrics come from the first run. The same applies to the Block C latency check ("one run within
    the latency budget", [plan section 11](../plan_v2.md#11-constraints)), which uses this formula on an eval run, not
    the wall-clock time of a `new_topic` run.

#### S3. Judge contract

The judges are **eval-only**. They live under `eval/harness/`, build their own clients, and are never reached through
`get_llm` or the pipeline. `judge` is not a `get_llm` role.

**Separate step.** `make eval-judge RUN=<run_id>` reads a run's saved outputs and writes verdicts to
`<data>/outputs/<run_id>/judgments/<judge_id>/`. `score()` only reads those files, so re-scoring still makes no model
call and gives the same file for the same inputs.

**Faithfulness** (calibrated). One call per value that the run reports `found`. The call gets:

*   the field name and the value;
*   every chunk the extraction model saw for that paper, rebuilt from `retrieval.json` in the order
    `render_user_prompt` uses (by field, then rank), each chunk in its own delimited block.

For the 6 extraction-gold papers at the current chunk settings no extraction prompt is truncated (the largest is
8,860 tokens), and the prompt guard (A1) fails any call where that would not hold, so judged values always come from
prompts the model saw in full. An adapter that changes what the extraction model sees (Block C) also writes the
context it sent, and the judge reads that instead of rebuilding it.

The judge returns `verdict` (`supported`, `partial` or `unsupported`), `support_quote` (spans copied word for word
from the chunks) and a one-sentence `reason`. `partial` and `unsupported` count as unfaithful. A `supported` verdict whose
quote is not in the chunks also counts as unfaithful and is flagged `quote_not_in_context`. The quote is split at
ellipses and at sentence ends; each span must be in one chunk or run from one chunk into another, with whitespace and
line-break hyphenation ignored (`quote_in_chunks`, `eval/harness/judge.py`; owner decision 2026-11-29). Gold quotes keep
the stricter `quote_on_page`. The title and the research question are not given to the judge, so they cannot
count as support. `not_found` values are not judged.

**Correctness** (report only, uncalibrated). One call per (paper, field) that is gold `found` and reported `found`. The
call gets the field name, the value and the gold quote. It does not get the chunks, and the faithfulness call does not
get the gold quote, so neither verdict leaks into the other. It returns `correct` (`yes`, `partial`, `no`); `partial`
counts as not correct. The correctness judge is the selected cluster or Groq judge. It is never a Claude model,
because Claude pre-filled the extraction gold; if the Claude CLI becomes the faithfulness judge, correctness is judged
by the best cluster judge tried and marked so.

**Which judge.** Tried in this order, one per calibration run. The first that passes the calibration gate is the
**selected judge**.

| Order | Judge | Where | Identity |
| --- | --- | --- | --- |
| 1 | `gpt-oss:20b-ctx16k` (judge ID `gpt-oss-20b-ctx16k`) | Cluster Ollama | Base digest and Modelfile |
| 2 | `phi4:14b-ctx16k` (judge ID `phi4-14b-ctx16k`) | Cluster Ollama | Base digest and Modelfile |
| 3 | A Groq model from an allowed family | Groq free tier | Model ID; limits checked live and recorded first |
| 4 | `claude-opus-5-5` through the Claude CLI, faithfulness only | Owner's subscription | `run_claude`'s check that the CLI answered with the pinned model |

The base tags are checked against the Ollama library before pulling. Each judge's prompt is frozen (its SHA recorded)
before it sees the owner labels. A judge may have one prompt revision per set, whatever the first attempt's failures (owner
decision 2026-11-29; it was: only after format failures), and no third. The revision is scored on the same labels (or on
a fresh set, if the owner builds one), and the report states how many judges and prompts were tried. Block A builds only the
cluster judge client. The Groq and Claude CLI clients are built only if the order reaches them, after the owner
re-decides the call unit (Q7). If all four fail, G5 and G6 are not met, and Block B starts without a calibrated
faithfulness number (see the [Verification Plan](#verification-plan)).

**Family rule.** No judge may come from a barred family: qwen (the current generating model) and llama, gemma and
mistral (the families Block D may test). DeepSeek-R1 distills have qwen or llama base weights, so `deepseek-r1` is
barred too. `eval/harness/families.py` holds the barred tag prefixes and the allowed judge prefixes (`gpt-oss`,
`phi`). The judge step refuses when the judge's tag matches a barred prefix, is not an allowed judge, or shares a
prefix with any role model in the run's provenance. Block D may not test a family outside these without a new judge
and a new calibration.

**Model identity.** A cluster model's identity is its pinned base digest plus the SHA-256 of its Modelfile, both read
from `eval/ollama/models.txt`; a model not listed there is identified by its Ollama digest. Re-creating a derived
model after a pod restart gives it a new Ollama digest but the same identity. Identity is what the verdict cache key,
`eval/judge.json`, run provenance and the `eval-compare` warning use. The Ollama digest and the Ollama version are
recorded for information; a changed Ollama version also triggers the `eval-compare` warning.

**Cache and storage.** Each verdict is stored with its key: SHA-256 of the judge ID, the judge's identity, the prompt
SHA and the canonical JSON of the call's input. A re-run of the judge step skips values whose key is already stored.
`--repeat` ignores stored verdicts and writes to `judgments/<judge_id>/repeat/`, to measure the judge's repeat-run
difference. The selected judge (ID, model, identity, prompt SHA, calibration result) is committed in
`eval/judge.json`. A changed judge means re-calibrating on the stored owner labels and re-judging the reference run.

**Calibration gate** (A4). On the owner-labelled calibration set of n items, with u unfaithful and h hard unfaithful
values by the owner's labels, the judge passes when:

*   it agrees with the owner on at least ⌈26n/30⌉ items (26 of 30);
*   it catches at least ⌈7u/8⌉ unfaithful values (7 of 8);
*   it catches at least ⌈4h/5⌉ hard unfaithful values (4 of 5). Hard means a natural, leave-one-out or perturbed item.
    Swaps between papers are easy and do not count as hard.

The full 2×2 table, recall by kind and the repeat-run difference are reported.

### Part 2 — Block A

#### A1. Context length fix (backlog #38)

**Default model.** The default for `search_model`, `screening_model` and `extraction_model` becomes
`qwen2.5-coder:7b-ctx16k`. A new setting `min_context_length` (default 16384) is the smallest `num_ctx` a role model
may have, and `truncation_margin_tokens` (default 256) is the guard's margin.

**Context check.** A new module `src/llm/ollama.py` holds the plain HTTP helpers for Ollama's native API, moved from
`eval/harness/ollama_check.py` because `src` may not import `eval`. Eval modules may import it. Its
`check_context_lengths(models, base_url, minimum)` first checks that every model is on the server, then reads each
model's `num_ctx` from `/api/show`, and raises one of these:

*   `Ollama is not reachable at <root>`
*   `Ollama model '<tag>' is not pulled (ollama pull <tag>, or make ollama-models WHERE=<local|cluster> for a derived model)`
*   `Ollama model '<tag>' sets no num_ctx; it needs at least <minimum>. Run make ollama-models WHERE=<local|cluster>. A server-wide OLLAMA_CONTEXT_LENGTH is not visible to this check.`
*   `Ollama model '<tag>' has num_ctx <n>, below <minimum>. Run make ollama-models WHERE=<local|cluster>.`

The last sentence of the third message is there because `/api/show` cannot see a server-wide
`OLLAMA_CONTEXT_LENGTH`; the shared cluster deployment sets none, and the README documents the case.

**Where the check runs.** It runs before any LLM call, and is skipped on the `test` profile.

*   At pipeline run start, in the API's background run, before the graph. On failure the run ends `failed` with the
    message, which the UI shows when it polls. The API itself starts even when Ollama is not reachable.
*   In the eval, for every role model, before the one-token precheck. On failure the eval stops.

**Prompt guard.** Every local-profile LLM call raises `PromptTruncatedError` (role, model, tokens, `num_ctx`) when one
attempt's `prompt_tokens + completion_tokens ≥ num_ctx − truncation_margin_tokens`, or when its `prompt_tokens` are
below the characters of its messages divided by 6 (`MAX_CHARS_PER_TOKEN`). Ollama reports the prompt count after
truncating, but not always near `num_ctx`: 2,050 for a 2,048 context on the laptop, `num_ctx / 2 + 2` on the cluster's
0.40.14 ([findings F12](findings.md)). The first check catches the laptop's count and a long answer that would
overflow; the second catches any count, because the characters are known. The checks read each attempt's own counts,
because Instructor adds the counts of its retries together. `num_ctx` comes from the run-start check. When a model's
`num_ctx` is unset and `min_context_length` is 0, the guard is off for that model and logs one warning. Call sites do
not change.

**Provenance.** `RunProvenance` gains `context_lengths` (per model), `model_identities` (per model, S3) and
`ollama_version` (from `/api/version`). All are optional, so old provenance files still load, and re-scoring an old
run gives the same results file as before.

**Re-creating the models.** `make ollama-models WHERE=cluster|local` creates every derived model listed in the
committed `eval/ollama/models.txt`. For each model it:

1.  pulls the base tag;
2.  refuses, naming both digests, if the base digest does not start with the pinned value;
3.  skips the model if it already exists with the Modelfile's `num_ctx`;
4.  otherwise creates it from the Modelfile.

The qwen line pins base digest `dae161e27b0e`; A4 adds the judge lines. The shared deployment is not changed.

**Not an experiment.** The fix gets a "fix, no metric" row in `experiments_2b.md`. The baseline already ran on the
derived model, so it is not re-run for the fix.

#### A2. Decision rule code

`eval/harness/compare.py` implements S1 exactly, reusing the per-paper and per-field functions and the results of
`eval/harness/scoring.py` rather than recomputing them. `eval/reference.json` is created holding `reference_run`; A3
adds `latency_budget_s`.

#### A3. Latency budget and noise

Two more `make eval-run` runs on the cluster, after A1, back to back after a warm-up call, scored with
`make eval-score`. The budget (S2) is computed from the three results files and written to `eval/reference.json`,
with the three run IDs. The noise is read with `make eval-compare` on the three pairs of runs: for each metric, the
largest wins + losses between two identical runs.

**Noise tripwire.** If any pair shows a gold-include flip (the include gate fails), or wins + losses ≥ 2 on any metric,
Block A does not close until a `decisions.md` row sets the response. Otherwise the noise is reported only.

#### A4. Judge build, selection and calibration

1.  **Pull the judges.** The GPU is a 40 GB slice of an A100, in the shared namespace `mas-project`. Before each pull,
    read free GPU memory in the pod (`nvidia-smi`, or `ollama ps` if `nvidia-smi` is not in the image). Pull only if
    the judge's size plus its 16k KV cache fits in the free memory; if it does not fit after one more try the next
    day, move to the next judge and record why. Then add the judges' lines to `eval/ollama/models.txt` and record the
    memory each takes. `OLLAMA_MAX_LOADED_MODELS=1` means a judge evicts qwen. Judges never run during a timed run,
    and the eval's one-token precheck reloads qwen before timing starts.
2.  **Natural calibration run.** A calibration-only adapter, `phase1-k2`, runs the 6 extraction-gold papers keeping
    only the first 2 retrieved chunks of each field query instead of 5. The pipeline is unchanged. The run is not an
    experiment and is not compared.
3.  **Build the calibration set.** Exactly 30 items, under `<data>/labeling/calibration_v1/`:
    *   16 natural: a seeded sample of the `found` values of the `phase1-k2` run, with that run's chunks;
    *   up to 6 leave-one-out: `found` values of the baseline run and of the `phase1-k2` run whose gold quote is in a
        retrieved chunk, with the chunks that hold the quote removed; the rest are kept for top-up;
    *   4 swaps: a baseline value of one paper with another paper's chunks, same field;
    *   number perturbations to reach 30: a baseline `found` value that contains a number, with the number changed,
        and the paper's own chunks.

    Items are shuffled with a fixed seed and get opaque IDs, so the owner cannot tell their kind or source.
4.  **Owner labels, blind.** For each item: `supported`, `partial` or `unsupported`, an `uninformative` flag (a generic
    value such as "empirical study", which counts as faithful), and an optional note. About 2 to 4 minutes per item,
    1 to 2 hours in total. The truth is always the owner's label, whatever the item's kind. If the labelled set has
    fewer than 8 unfaithful or fewer than 5 hard unfaithful values, more items are built and labelled until it does:
    the remaining leave-one-out items first, then number perturbations. Each top-up item costs about 3 minutes.
5.  **Changes after the first calibration (2026-11-29).** Both cluster judges failed on `calibration_v1`; the owner
    then fixed the quote check, adjudicated three labels, added a labelling guideline and an atomic-claim step to the
    judge prompt (v2), and asked for `calibration_v2`, a fresh set the prompt was not written against. The decisions,
    the reasons and the numbers are in [decisions.md](../decisions.md) (2026-11-29 rows) and
    `eval/reports/2b_block_a.md`. Attempts are recorded per set: `eval/calibration/<set>/<judge_id>/<prompt_sha>.json`.
    **Outcome:** gpt-oss with prompt v2 passed on `calibration_v1` after the owner's review of the 7 disagreements (i11
    relabelled, spliced quotes accepted): 27/30 agree, 14/16 caught, 10/12 hard, repeat difference 0. `calibration_v1` is
    both the development and the test set; `calibration_v2` is built and unused. `eval/judge.json` names the judge.
    Groq and the Claude CLI were not built; Q7 stays as recorded.
6.  **Calibrate one judge at a time** (S3 order and revision rule). Each run refuses until every item is labelled. The
    selected judge then runs once more on the calibration set with `--repeat`, for the repeat-run difference.

#### A5. Baseline numbers

The selected judge judges the reference run `20261127T160606-phase1-e7f7169`, after its outputs folder is checked to be
synced to the data repository. Re-scoring writes faithfulness (calibrated) and correctness (marked uncalibrated) into
`eval/results/20261127T160606-phase1-e7f7169.json`. The Block A report `eval/reports/2b_block_a.md` gives these
numbers, the calibration result, the judges tried, the latency budget and the noise.

## Alternatives Considered

The owner rejected every alternative below on 2026-11-28 ([decisions.md](../decisions.md), 2026-11-28 rows; the
brief's [Alternatives Weighed](../reviews/2b_block_a_concepts_brief.md)), after the
[review](../reviews/2b_block_a_consolidated_review_report.md) where noted. Each reason names the deciding trade-off.

### Context length (#38)

#### Alternative A: Server-wide `OLLAMA_CONTEXT_LENGTH=16384` on the cluster

*   **Pros**: no derived model, no make target, nothing lost on a pod restart beyond the base model.
*   **Cons**: changes a shared deployment; invisible to `/api/show`.
*   **Reason for Rejection**: the deployment is shared with other users, and a setting the check cannot read would make
    the run-start check report a false failure.

#### Alternative B: Per-request `num_ctx` through `/v1` or the native `/api/chat`

*   **Pros**: the context size is set in code, not in a model.
*   **Cons**: the OpenAI-compatible endpoint takes no `num_ctx`. Passing it in `extra_body` is unproven. The native API
    bypasses Instructor's OpenAI path in `src/llm/client.py`.
*   **Reason for Rejection**: it is either unproven or a second client path, while a derived model gives the same
    context with no client change.

#### Alternative C: #38 as a measured experiment

*   **Pros**: a number for the fix.
*   **Cons**: the baseline already ran at 16k, so the number would be "no change".
*   **Reason for Rejection**: a cluster run would only confirm a known "no change"; a unit test checks the fix for free.

#### Alternative D: Check at API startup, or at all three sites

*   **Pros**: a misconfigured model is seen before anyone uses the UI.
*   **Cons**: under docker compose the backend crash-loops when the port-forward is not up yet. A pod restart during a
    session is still not caught.
*   **Reason for Rejection**: a startup check crash-loops the backend and still misses a restart mid-session; a check
    at run start catches both cases.

#### Alternative E: No per-call guard, or a guard that only records

*   **Pros**: no change to `get_llm`; or runs always finish.
*   **Cons**: with no guard, a prompt over 16k is truncated silently. With a recording guard, a truncated value is
    scored as if it were real unless someone reads the flag.
*   **Reason for Rejection**: both let a value from a truncated prompt reach the scores; a raising guard makes it a
    counted failure.

#### Alternative W: A 32k default `num_ctx`

*   **Pros**: headroom for longer Block C prompts.
*   **Cons**: about twice the KV-cache memory on a shared GPU slice, for prompts that today stay under 9k tokens.
*   **Reason for Rejection** (review): the memory cost buys nothing before Block C, which creates its own derived model
    when it needs one.

### Decision rule

#### Alternative F: Pooled include and exclude counts (#41 as drafted)

*   **Pros**: one screening number.
*   **Cons**: gaining 5 excludes and losing 3 includes nets +2 and "improves".
*   **Reason for Rejection**: it lets a change trade lost includes for gained excludes, which a literature review must
    not do.

#### Alternative G: Every experiment against the frozen baseline

*   **Pros**: one fixed reference; losses that add up over several kept changes are visible.
*   **Cons**: earlier kept changes mix into later comparisons, so a later experiment's wins and losses are not its own.
*   **Reason for Rejection**: a comparison against the last accepted state measures one change at a time; the frozen
    baseline comparison is kept for information in each kept row and at the phase end.

#### Alternative H: Reference read from `experiments_2b.md`, or always given by hand

*   **Pros**: no extra file.
*   **Cons**: parsing a Markdown table breaks when its format changes; a hand-given base differs between people.
*   **Reason for Rejection**: both make the base of a comparison depend on formatting or on who runs it; a one-line
    pointer file does not.

#### Alternative I: Threshold from measured noise (N = flips + 1)

*   **Pros**: follows the cluster's real noise.
*   **Cons**: the threshold moves with every noise measurement.
*   **Reason for Rejection**: a moving threshold makes past verdicts impossible to reproduce; the noise tripwire (A3)
    catches the case where 2 is too low.

#### Alternative J: One ordered outcome per field

*   **Pros**: status, faithfulness and correctness in one metric, ranking a made-up value below abstaining.
*   **Cons**: the ranking of the outcomes is itself a judgement call, and the metric is harder to read.
*   **Reason for Rejection**: separate metrics are easier to read and each has one meaning; how abstaining from a
    guess is counted is handed to Block C (S1).

### Faithfulness calibration

#### Alternative L: Label the 30 baseline values

*   **Pros**: no extra run, realistic values.
*   **Cons**: the judge would be calibrated on the same (value, context) pairs it is reported on.
*   **Reason for Rejection**: calibrating and reporting on the same pairs would overstate the judge's agreement on the
    baseline numbers.

#### Alternative M: A truncated-context run (2,050 tokens or `num_ctx 2048`)

*   **Pros**: many unfaithful values.
*   **Cons**: truncation removes the instructions, which gives broken output rather than subtle unfaithfulness. "What
    the model saw" would then need the tokenizer.
*   **Reason for Rejection** (brief review): its negatives are broken output, not the subtle guesses the judge must
    catch.

#### Alternative N: Another extraction model, or the same config on other papers

*   **Pros**: realistic values. Other papers keep the judged config exactly.
*   **Cons**: another model makes different errors and bars its family as judge. Other papers need page text that the
    data folder does not have.
*   **Reason for Rejection**: another model bars a judge family, and other papers need new page text; a top-k 2 run of
    the same papers needs neither.

#### Alternative O: Any mix of negatives, or no swaps at all

*   **Pros**: any mix is simplest; no swaps means every negative is realistic.
*   **Cons**: any mix lets easy swaps carry the 7/8. With no swaps, the 8 may not be reachable.
*   **Reason for Rejection**: any mix lets easy swaps pass a weak judge, and no swaps may leave too few negatives; a
    minimum of 5 hard ones avoids both.

### Judge provider

#### Alternative Q: Groq as primary judge

*   **Pros**: large models, no cluster GPU time.
*   **Cons**: the free-tier limits (assumed, not checked) allow about one per-paper pass a day. Model IDs are retired.
*   **Reason for Rejection** (brief review): its limits and retired model IDs make repeated judging unreliable, while
    the cluster judges are free and pinned.

#### Alternative R1: A paid API judge

*   **Pros**: strong models with high limits.
*   **Cons**: costs money.
*   **Reason for Rejection**: the budget is free only ([plan section 11](../plan_v2.md#11-constraints)).

#### Alternative R2: qwen as judge

*   **Pros**: already pulled; no extra GPU memory.
*   **Cons**: it would grade its own outputs.
*   **Reason for Rejection**: a judge from the generating family shares its blind spots, so it would miss the errors it
    makes itself.

#### Alternative S: A narrower or wider family rule

*   **Pros**: "not in the judged run" leaves Block D free; "not the generating model" needs no table.
*   **Cons**: the first may need a second calibrated judge in Block D. The second lets a llama judge grade a llama
    candidate.
*   **Reason for Rejection**: barring the four families for the whole phase keeps one calibrated judge valid through
    Block D.

#### Alternative T: Owner labels, or report-only faithfulness, if no judge passes

*   **Pros**: owner labels keep faithfulness exact; report-only costs nothing.
*   **Cons**: owner labels cost 1 to 2 hours per Block C experiment; report-only makes Block C's faithfulness goal
    uncheckable.
*   **Reason for Rejection**: hand labels cost too much per experiment and report-only leaves the goal unchecked; the
    Claude CLI fallback costs neither.

#### Alternative U: One judge call per paper

*   **Pros**: about 5 times fewer tokens.
*   **Cons**: verdicts on one paper may influence each other.
*   **Reason for Rejection**: on the free cluster judge, time is the only cost, and independent verdicts are worth it;
    re-decided only for Groq or the Claude CLI (Q7).

## Risks and Mitigations

| Risk | Effect | Mitigation | Where |
| --- | --- | --- | --- |
| The cluster's unpinned `ollama:latest` reports token counts differently | The guard misses a truncated prompt | Cluster probe with an oversized prompt; `ollama_version` recorded; `eval-compare` warns on a version change | A1, S3, verification |
| Guard false positive: a call that fit uses the last 256 tokens | One paper's extraction recorded as an error | Accepted: visible in the failed-calls gate; prompts are under 9k tokens on a 16k model | A1 |
| Other users evict qwen or load the GPU during a timed run | A change that meets every other criterion fails the latency gate | Budget from the slowest of 3 runs × 1.2; one retry on the latency gate | S2 |
| Cluster noise above the threshold of 2 | A change kept or rejected by chance | Noise tripwire before Block A closes | A3 |
| Pod restart | Derived models lost | `make ollama-models`; identity survives re-creation | A1, S3 |
| Port-forward or kubeconfig drops mid-run | Calls fail | Infrastructure errors make the run `incomplete`; it is re-run | S1 |
| No judge passes | No calibrated faithfulness | Four judges in order; if all fail, recorded and Block B starts without it | S3 |
| Groq limits unchecked | The Groq fallback stalls | Limits checked live before Groq is used | S3 |
| Paper chunks leave the cluster | Data goes to Groq or Anthropic | Only if the fallback is reached; open-access papers only | NFRs |

## Non-Functional Requirements

*   **Privacy and data flow.** The cluster judge keeps paper chunks and extracted values on the university cluster.
    Paper chunks go to Groq or Anthropic only if the judge order reaches them. All papers are public open-access
    papers. Paper text enters the judge prompt only in delimited chunk blocks. No owner labels or full text are
    committed, only counts.
*   **Cost.**
    *   Owner time: 1 to 2 hours of labeling, more if top-up items are needed.
    *   Cluster GPU time: 2 baseline runs (about 4 to 5 minutes each), 1 top-k 2 run, and judge passes. Each pass is
        about 30 calls of about 9 to 11k tokens: one calibration pass per attempt, one repeat pass, and the baseline
        pass.
    *   No per-call charges. The Claude CLI fallback, if reached, uses the owner's existing subscription, and its usage
        is read from `modelUsage` and `total_cost_usd`.
*   **Determinism.** Judges run at temperature 0, and verdicts are cached by key. Re-scoring never calls a model. The
    repeat pass measures what caching hides.
*   **Debug switch.** `*_MODEL=qwen2.5-coder:7b` with `MIN_CONTEXT_LENGTH=0` turns the check and the guard off, for
    `truncation_check`-style measurements only. It is not a rollback for real runs.

--------------------------------------------------------------------------------

## Additional Resources

*   [Block A concepts brief](../reviews/2b_block_a_concepts_brief.md)
*   [Consolidated review report](../reviews/2b_block_a_consolidated_review_report.md)
*   [eval/reports/2a_baseline.md](../../eval/reports/2a_baseline.md): error analysis, cluster run
*   [eval.md](eval.md): harness, gold set, latency formula, the superseded G10 rule
*   [plan_v2.md](../plan_v2.md) sections 7, 8, 10, 11

## Future Improvements

These go to `docs/backlog.md`:

*   An owner spot-check of model-labelled search papers (Block B).
*   An `ollama ps` check that a Block D candidate runs fully on the GPU.
*   A token-count latency proxy that is less noisy than wall-clock time on a shared GPU.
*   Timing the reference and the candidate back to back in one session and gating on their ratio (review IC-M7).
*   A test that `eval/reference.json` names the run of the last `keep` row in `experiments_2b.md`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

One commit per step below (more if a step needs them). Each commit ticks its plan box and updates `docs/STATUS.md`,
as the Definition of Done in `AGENTS.md` requires. Line numbers are hints; the named bullet or section is the target.

### Target Files to Create/Modify

#### Step 1: doc amendments

Already done in `docs/plan_v2.md` before this step: section 5.1 (judges on the cluster's Ollama), section 7's judge
sentence, section 12's Groq row, and the Block A design box.

1.  **`docs/plan_v2.md`** (Modify):
    *   Section 7, the roles bullet (line 165): remove `judge` from the `get_llm` roles, add "judges are eval-only
        (`phase2b.md` S3)", and name `qwen2.5-coder:7b-ctx16k` as the default.
    *   Section 8 (line 188): replace "never the model that generated the output" with the family rule (S3).
    *   Section 10, Phase 2b "Rules", first bullet (line 244): replace "kept only if its metric improves…" with "kept
        under the decision rule in `docs/designs/phase2b.md` S1".
    *   Section 10, Block A: reword the #41 item to "Decision rule (S1) and `eval-compare`, settles #41". Add "Latency
        budget and noise from 3 cluster runs".
    *   Section 10, Block D (line 285 and the exit): replace "the paired model-selection rule in
        `docs/designs/eval.md`" and "under the model-selection rule" with "under the decision rule (`phase2b.md` S1)".
    *   Section 11, latency budget: add the 1.2 × slowest-of-3 rule and the one retry (S2); replace "one `new_topic`
        run" with the harness-formula check on an eval run.
    *   Section 12, pod-restart row (line 338): mitigation becomes `make ollama-models WHERE=cluster`. Shared-GPU row:
        the margin is set in `phase2b.md` S2.
2.  **`docs/architecture.md`** (Modify):
    *   "LLM access": add the prompt guard and `get_llm(role, guard=...)`.
    *   Layout: add `src/llm/ollama.py`, `eval/ollama/`, `eval/reference.json`, `eval/judge.json` and
        `eval/calibration/`.
    *   Configuration: replace the default model with `qwen2.5-coder:7b-ctx16k`; add `MIN_CONTEXT_LENGTH` (16384) and
        `TRUNCATION_MARGIN_TOKENS` (256).
    *   Add the eval-only judge as the one client built outside `get_llm`.
    *   Eval import rule: other `eval/` modules may import `src/llm/settings.py` and `src/llm/ollama.py`, a plain HTTP
        helper that is not an LLM client.
3.  **`docs/designs/eval.md`** (Modify):
    *   Status line (line 4): name the superseded parts (G10, the model-selection rule, the hard-errors gate).
    *   Goal G10 (line 147) and the section "Model-selection rule for Phase 2b (G10)" (line 624): add "Superseded by
        `phase2b.md` S1".
    *   NFR "Claude only for one-time labeling" (lines 859 to 862): add "except as the last-fallback faithfulness judge
        (`phase2b.md` S3)".
4.  **`docs/decisions.md`** (Modify). Add one row each for the drafting decisions: the run-start check and the raising
    guard; the `eval/reference.json` pointer; the top-k 2 calibration run; the hard-negative minimum; the barred
    families and the two cluster judges; the Claude CLI as last fallback; one call per value; the old hard-errors gate
    replaced; the Block C latency check by the harness formula.
5.  **`docs/experiments_2b.md`** (Modify). Replace the paraphrased rule in the header with a link to S1, and say the
    reference is `eval/reference.json`.
6.  **`AGENTS.md`** (Modify). In "Phase 2b rules", replace "A change is kept only if its metric improves…" with a link
    to S1. In "Setup & running", name the default model and add `make ollama-models WHERE=local`. In "Evaluation
    harness", add `make ollama-models`, `make eval-compare`, `make eval-judge` and `make eval-calibrate`.
7.  **`docs/STATUS.md`** (Modify). The next step is A1.

#### Step 2: A1, context length fix

8.  **`src/llm/settings.py`** (Modify). Change the three role defaults to `qwen2.5-coder:7b-ctx16k`. Add
    `min_context_length: int = 16384` and `truncation_margin_tokens: int = 256`.
9.  **`src/llm/ollama.py`** (Create). Move from `eval/harness/ollama_check.py`, unchanged: `REQUEST_TIMEOUT_S`,
    `OPENAI_SUFFIX`, `LATEST_TAG`, `NUM_CTX_PARAMETER`, `OLLAMA_DEFAULT`, `OllamaCheckError`, `native_root`,
    `check_models`, `configured_context_length` and `_error_detail`. Change the not-pulled message to the A1 wording.
    Add:
    *   `class OllamaContextError(OllamaCheckError)`, for the two `num_ctx` messages;
    *   `check_context_lengths(models, base_url, minimum) -> dict[str, int | Literal["ollama_default"]]`: calls
        `check_models`, then `configured_context_length` per model, raises with the A1 messages when the value is
        unset or below `minimum` (unless `minimum` is 0), and writes every result into the module cache, replacing
        older entries;
    *   `context_length_for(model, base_url) -> int | None`: the cached value; on a miss it runs
        `check_context_lengths([model], base_url, get_settings().min_context_length)`; `None` means the guard is off
        for that model;
    *   `ollama_version(base_url) -> str`, from `/api/version`;
    *   `class PromptTruncatedError(RuntimeError)`, and two pure checks:
        `check_prompt_fits(role, model, prompt_tokens, completion_tokens, num_ctx, margin) -> None` and
        `check_prompt_not_cut(role, model, prompt_tokens, prompt_chars) -> None`;
    *   `install_prompt_guard(client: AsyncOpenAI, role: str, base_url: str, margin: int) -> None`: replaces
        `client.chat.completions.create` with an async wrapper that awaits the original call, gets `num_ctx` from
        `await asyncio.to_thread(context_length_for, kwargs["model"], base_url)`, and runs both checks on that
        response's own `usage` and the call's messages before returning it. It sits under Instructor, so it sees each attempt's counts
        before Instructor adds them up.
10. **`src/llm/client.py`** (Modify). Change the signature to `get_llm(role, *, guard: bool = True)`. On the `local`
    profile with `guard`, call `install_prompt_guard(client, role, settings.ollama_base_url,
    settings.truncation_margin_tokens)` on the `AsyncOpenAI` client (after `maybe_wrap_openai`, before
    `instructor.from_openai`). Replace the `partial` with an async `create(**kwargs)` that calls Instructor's `create`
    with `max_retries=INSTRUCTOR_MAX_RETRIES`. When that raises `InstructorRetryException` whose `__cause__` is a
    `PromptTruncatedError`, it re-raises the cause, so callers see `PromptTruncatedError`. Instructor wraps errors from
    the raw call and does not retry them. The `test` profile's fake LLM is untouched.
11. **`eval/harness/adapters/phase1.py`** (Modify). Add `PromptTruncatedError` to `EXTRACTION_ERRORS`. Change
    `reported_prompt_tokens` to `get_llm("extraction", guard=False)`, so `truncation_check` still measures truncation.
12. **`src/api/main.py`** (Modify). In `run_graph_in_background`, before `start_run`, unless the profile is `test`:
    `await asyncio.to_thread(check_context_lengths, models, settings.ollama_base_url, settings.min_context_length)`.
    `models` is the sorted set of the three role models. A failure goes to the existing `except`, which finishes the
    run `failed` with "Pipeline failed: <message>".
13. **`eval/harness/ollama_check.py`** (Modify). Keep `LOAD_TIMEOUT_S`, `PROBE_PROMPT`, `precheck_models`,
    `_answer_one_token`, `INFRASTRUCTURE_ERROR_MARKERS` and `is_infrastructure_error`. Import the moved names from
    `src/llm/ollama.py`.
14. **`eval/harness/run.py`** (Modify). Call `check_context_lengths(models, …, settings.min_context_length)` before
    `precheck_models`, and drop the separate `configured_context_length` call. Record `context_lengths`,
    `model_identities` (from `ollama_models.identity`) and `ollama_version`. Keep filling `context_length` with the
    extraction model's value.
15. **`eval/harness/records.py`** (Modify). `RunProvenance` gains `context_lengths: dict[str, int | str] | None = None`,
    `model_identities: dict[str, str] | None = None` and `ollama_version: str | None = None`. New runs keep writing
    provenance through `RunProvenance`, so the dump round trip stays byte-identical.
16. **`eval/harness/scoring.py`** (Modify). Use `provenance.model_dump(exclude_unset=True)`, so an old run re-scores
    to the same file.
17. **`eval/ollama/models.txt`** (Create). Whitespace-separated, `#` comments allowed, paths relative to the repo
    root, columns `derived_tag modelfile base_tag pinned_base_digest`:

    ```text
    qwen2.5-coder:7b-ctx16k eval/ollama/Modelfile qwen2.5-coder:7b dae161e27b0e
    ```

18. **`eval/harness/ollama_models.py`** (Create). `python -m eval.harness.ollama_models --where cluster|local`:
    *   `load_models_file(path) -> list[ModelLine]`;
    *   `identity(tag, digests) -> str`: `<pinned base digest>+<first 12 hex of the Modelfile's SHA-256>` for a listed
        tag, otherwise the tag's Ollama digest;
    *   `run(cmd: list[str], stdin: str | None = None) -> str`, the one subprocess function, replaced in tests.
        `--where cluster` prefixes `kubectl exec -i -n mas-project deploy/ollama-deployment --`; `--where local` runs
        the local `ollama` CLI;
    *   per line: `ollama pull <base>`; the base digest comes from the ID column of `ollama list`, and a mismatch with
        the pin's prefix exits 1 naming both. The expected `num_ctx` is parsed from the Modelfile and compared with
        `ollama show <derived> --parameters`. A missing model is created with
        `sh -c 'cat > /tmp/<derived>.Modelfile && ollama create <derived> -f /tmp/<derived>.Modelfile'`, with the
        Modelfile on stdin. Prints "nothing to do" when every model is skipped. Exit 0 on success.
19. **`Makefile`** (Modify). Add `ollama-models: python -m eval.harness.ollama_models --where $(WHERE)` and add it to
    `.PHONY`.
20. **`.env.example`**, **`README.md`**, **`deploy/NOTES.md`**, **`eval/README.md`** (Modify). Replace the default
    tag. Add `MIN_CONTEXT_LENGTH` and `TRUNCATION_MARGIN_TOKENS` with one-line descriptions. In `eval/README.md`,
    replace the hand-run `kubectl exec` and `kubectl cp` steps with `make ollama-models WHERE=cluster`. Make local
    setup run `make ollama-models WHERE=local`. Add the `OLLAMA_CONTEXT_LENGTH` false-failure note.
21. **Tests** (Modify) that assert the old default or patch moved names:
    *   `tests/unit/test_settings.py:15-17`: rename `test_v1_models_are_the_defaults`, assert the new default and the
        two new settings;
    *   `tests/unit/test_run_status.py:87-89`, `tests/integration/test_restart.py:107`: the new default;
    *   `tests/unit/eval/test_run_dry.py:140-144, 162, 184`: the new default. The fixtures at lines 83 and 333 patch
        `run_module.check_context_lengths` and `run_module.ollama_version` instead of `configured_context_length`;
    *   `tests/unit/eval/test_phase1_adapter.py:117-119`: the new default; `:100-105`: the registry now lists
        `phase1` and `phase1-k2` (Step 5);
    *   `tests/unit/eval/test_truncation_check.py:104, 131`: the new default;
    *   `tests/unit/test_llm_client.py:47-63`: the stub patches the raw `AsyncOpenAI` create and returns a completion
        with `usage`, and asserts `max_retries` is still 2;
    *   `tests/unit/eval/test_ollama_check.py`: imports from `src/llm/ollama.py`; `OllamaCheckError` still expected
        at line 241.
22. **Tests** (Create or extend):
    *   `tests/unit/test_ollama_context.py`: large enough; unset; too low; not pulled; unreachable; `minimum` 0 turns
        it off; the cache is replaced by a later check; version read.
    *   `tests/unit/test_llm_client.py`: the guard raises `PromptTruncatedError` at `num_ctx − margin` (prompt plus
        output), passes below it, raises when the reported count is far below the characters sent (8,194 for 107,800 characters),
        returns the parsed model; one validation retry at 9,000 prompt tokens per attempt
        does not raise; `guard=False` installs nothing; the `test` profile still returns the fake.
    *   `tests/unit/eval/test_phase1_adapter.py`: a raw call that trips the guard becomes
        `ExtractionOutput(error="PromptTruncatedError: …")`, and `is_infrastructure_error` is false for it.
    *   `tests/unit/test_run_status.py`: with `PROFILE=local` and `src.api.main.check_context_lengths` patched to
        raise, the run ends `failed` with "Pipeline failed: <message>"; on the `test` profile no HTTP call is made
        (`requests` patched to fail).
    *   `tests/unit/eval/test_ollama_models.py`: digest mismatch exits 1; an existing model is skipped and "nothing to
        do" printed; a missing model is created; the cluster command form; `identity` for a listed and an unlisted
        tag.
    *   `tests/unit/eval/test_scoring.py`: re-scoring a fixture with old-style provenance gives the same JSON.
23. **`docs/experiments_2b.md`** (Modify). Add the row "#38: derived 16k model as default; fix, no metric".
24. **`docs/backlog.md`** (Modify). Set #38 to Done.

#### Step 3: A2, decision rule code

25. **`eval/harness/scoring.py`** (Modify). Rename `_load_screening_run` and `_model_decision` to public
    `load_screening_run` and `model_decision`, for `compare.py`.
26. **`eval/harness/compare.py`** (Create). Its docstring says it compares two eval runs, unlike
    `eval/gold_build/compare.py`.
    *   `compare(base_dir: Path, cand_dir: Path, gold_dir: Path, target: str, judge_id: str | None) -> Comparison`.
        `Comparison` has `metrics: dict[str, MetricResult]` (wins, losses, net, worse, measured), `gates:
        dict[str, GateResult]` (passed, detail), `verdict: Literal["keep", "reject", "no change"]` and
        `warnings: list[str]`.
    *   Wins and losses come from `retrieval_hit`, `field_found`, `load_screening_run` and `model_decision`. The gates
        read `score()` for both runs: `failures["screening_1"] + failures["extraction"]` and `latency_budget_s`.
    *   The budget is read from `eval/reference.json`; when it is not set yet, the gate prints "no budget" and passes.
    *   `target` must be one of the six guard-capable metrics. `search_precision` is printed "not measured until
        Block B" and refused as a target. `faithfulness` and `correctness` are read from
        `judgments/<judge_id>/` when both runs have them; otherwise they are "not measured".
    *   The warning compares `model_identities[models[role]]` per role (computed from `models.txt` for runs that lack
        it, marked "assumed") and `ollama_version`.
    *   `render(Comparison) -> str`, the Markdown block; `main`, with `--base` defaulting to `reference_run`. Run IDs
        are resolved with `outputs_dir(data_dir(), run_id)`. `compare` also takes the keyword-only `reference_file`
        and `search_size` (for tests), and `main` reads the judge ID from `eval/judge.json` when it exists. The
        judgment files are read through a small private model; Step 5 may switch it to `records.Judgment`.
27. **`eval/reference.json`** (Create). `{"reference_run": "20261127T160606-phase1-e7f7169"}`.
28. **`Makefile`** (Modify). Add the following, and add `eval-compare` to `.PHONY`:

    ```make
    eval-compare:
    	python -m eval.harness.compare --cand $(CAND) --target $(TARGET) $(if $(BASE),--base $(BASE))
    ```

29. **`tests/unit/eval/test_compare.py`** (Create). Fixture tests: each metric's wins and losses, plus:
    *   the include gate fails on one newly missed include, even when every other metric gains;
    *   the failed-calls gate rejects when cand > ref and passes when equal;
    *   the latency gate rejects above the budget, and passes with "no budget";
    *   a model `uncertain` counts as "not include" and "not exclude"; gold `uncertain` papers are left out;
    *   net exactly 2 keeps and net 1 gives `no change`;
    *   losses − wins exactly 2 on a guard rejects, and 1 does not;
    *   a `correctness` loss of 2 alone does not reject;
    *   `faithfulness` counts only fields both runs report `found`;
    *   comparing a run with itself gives `no change`;
    *   different `gold_version` or an incomplete run is refused;
    *   an identity or Ollama-version difference warns;
    *   a target that is not measured is refused; a guard that is not measured is skipped;
    *   `--base` defaults to `eval/reference.json`.
30. **`docs/backlog.md`** (Modify). Set #41 to Done (S1).

#### Step 4: A3, latency and noise

31. **Two cluster runs.** After one warm-up call, run `make eval-run` twice back to back and `make eval-score` on
    each; this creates `eval/results/<run_id>.json` for both. Check that their `model_identities` match the
    baseline's.
32. **`eval/reference.json`** (Modify). Add `latency_budget_s` (1.2 × the largest of the three results files'
    `latency_budget_s`) and `latency_runs` (the three run IDs).
33. **Noise.** Run `make eval-compare` on the three pairs (`TARGET=extraction_found`). Record each metric's largest
    wins + losses in the A3 report, and check the tripwire (A3).

#### Step 5: A4, judge

34. **`eval/ollama/Modelfile.gpt-oss-20b`**, **`eval/ollama/Modelfile.phi4-14b`** (Create). `FROM gpt-oss:20b` and
    `FROM phi4:14b`, each with `PARAMETER num_ctx 16384`. Add two lines to `eval/ollama/models.txt` for
    `gpt-oss:20b-ctx16k` and `phi4:14b-ctx16k` with their pinned base digests, after the memory check (A4.1).
35. **`eval/harness/adapters/phase1.py`** (Modify). Add a class attribute `retrieval_top_k = RETRIEVAL_TOP_K` and have
    `provenance()` report it. Add `class Phase1K2Adapter(Phase1Adapter)` with `name = "phase1-k2"` and
    `retrieval_top_k = 2`, whose `retrieve` keeps only the chunks with `rank <= 2`. `src/` is not changed.
36. **`eval/harness/adapters/__init__.py`** (Modify). Register `phase1-k2`. The run is
    `make eval-run ADAPTER=phase1-k2`; its results file is committed, marked as calibration-only in the A4 report.
37. **`eval/harness/families.py`** (Create). `BARRED_PREFIXES = ("qwen", "llama", "gemma", "mistral", "deepseek-r1")`,
    `JUDGE_PREFIXES = ("gpt-oss", "phi")`, and `check_judge_family(judge_tag, run_models) -> None`, which raises on a
    barred or non-judge tag, or on a prefix shared with a run model. Only `provenance.models.values()` is checked, not
    the embedding model.
38. **`eval/harness/judge_prompts.py`** (Create). `PROMPT_VERSION = "v1"`, `prompt_sha()` (SHA-256 over both system
    prompts and both schemas' JSON schemas; this is the SHA `eval/judge.json` records), and:
    *   `FaithfulnessVerdict(verdict: Literal["supported", "partial", "unsupported"], support_quote: str,
        reason: str)`. The system prompt states: judge only from the chunks given; the title and research question
        are not given; `supported` needs a verbatim quote from the chunks; `partial` means part of the value is
        supported; a generic value is `supported` only if the chunks are consistent with it; answer in JSON only.
    *   `CorrectnessVerdict(correct: Literal["yes", "partial", "no"], reason: str)`. The system prompt states: compare
        the value with the gold quote only; `yes` means the same meaning, `partial` an incomplete or partly wrong
        value, `no` otherwise; answer in JSON only.
39. **`eval/harness/judge_clients.py`** (Create). `OllamaJudge(tag, base_url)`: an `AsyncOpenAI` client on
    `OLLAMA_BASE_URL` with `install_prompt_guard(client, "judge", …)`, Instructor JSON mode, temperature 0 and
    `max_retries=1`. Before judging, it runs `check_context_lengths([tag], …)`. Its `judge(system, user, schema)`
    returns the verdict, or `None` on a format failure.
40. **`eval/harness/records.py`** (Modify). Add:
    *   `Judgment(key, paper_key, field, value, verdict: FaithfulnessVerdict | CorrectnessVerdict | None,
        flags: list[Literal["quote_not_in_context", "format_failure"]])`;
    *   `CalibrationItem(item_id, field, value, chunks: list[str])`;
    *   `CalibrationResult(n, agree, unfaithful, caught, hard, hard_caught, table: dict[str, int],
        recall_by_kind: dict[str, float], format_failures, passed, repeat_diff: int | None)`.
41. **`eval/harness/judge.py`** (Create):
    *   `rebuild_context(retrieval: list[RetrievedChunk]) -> list[str]`: the chunk texts in `SCORED_FIELDS` order,
        each field's chunks sorted by `rank`. Repeats across fields are kept, as in the prompt. It does not import the
        adapter. It lives in `eval/harness/text.py` and `judge.py` imports it, so that `judge.py` and
        `calibration.py` do not import each other.
    *   `judge_run(run_dir, gold_dir, judge, judge_id, *, repeat=False)`: checks the family rule, builds the
        faithfulness and correctness inputs, skips stored keys (unless `repeat`), calls the judge, and applies the
        quote check (`quote_in_chunks`: spans copied word for word, each in one chunk or running into another; amended
        2026-11-29). It writes
        `judgments/<judge_id>[/repeat]/faithfulness.json` and `correctness.json`, each a JSON object of key →
        `Judgment`.
    *   The key is the SHA-256 of canonical JSON, `json.dumps(obj, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False)`, of `{judge_id, identity, prompt_sha, input}`.
    *   `--calibration --judge <judge_id> --set <set> [--repeat]` (amended 2026-11-29: `--set` is required): refuses while
        any label is empty. If `eval/calibration/<set>/<judge_id>/` already holds two prompt SHAs, a new SHA is refused
        (the revision rule: one revised prompt per judge and set). It writes the verdicts to
        `<data>/labeling/<set>/judgments/<judge_id>/<prompt_sha>.json` and the counts to
        `eval/calibration/<set>/<judge_id>/<prompt_sha>.json`, and on a pass writes `eval/judge.json`. `--repeat` adds
        `repeat_diff` to `eval/judge.json`. `--rescore <prompt_sha>` scores stored verdicts again with no model call.
42. **`eval/harness/calibration.py`** (Create). Amended 2026-11-29: a set is a `SetSpec` (name, seed, mix; v1 seed
    20261128, v2 seed 20261129) and the roles of the source runs are a `Roles` record; `build(data_root, gold_dir, spec,
    roles)` takes `--natural-run`, `--leave-one-out-run`, `--swap-run` and `--perturbation-run`, and every command takes
    `--set`. The `<data>/labeling/<set>/` layout is
    `items/<item_id>.json` (a `CalibrationItem`), `labels.csv` (header `item_id,label,uninformative,note`) and
    `key.json` (`{item_id: {kind, source_run, paper_key, field}}`, not shown to the owner), `meta.json` (seed, the two
    run IDs, the prompt SHA at build time) and `items.html` (the page the owner reads while labelling; written by
    `build` and `top_up`). `python -m eval.harness.calibration build|top-up N|status --set <set>` runs them. CSV and seeds reuse
    `eval/gold_build/files.py` and the pattern of `blind_sample.py`.
    *   `build(data_root, gold_dir, spec, roles)`: the A4 mix. Leave-one-out removes the chunks that hold the start or the end
        of the gold quote, in rank order, until `quote_on_page(quote, joined_runs(rest))` is false. A swap pairs each paper with the next in seeded order.
        A perturbation changes the first number in the value: an integer n becomes n + 1, and a decimal gains 1 in
        its first decimal place.
    *   `top_up(data_root, gold_dir, n) -> list[str]`: n more items, leftover leave-one-out first, then
        perturbations.
    *   `agreement(labels, verdicts, key) -> CalibrationResult`: the owner's faithful means `supported`, or
        `uninformative`; the judge's means `supported` with the quote in the context. The thresholds are S3's ceiling
        formulas.
43. **`eval/harness/scoring.py`** (Modify). Add `score(..., judge_file: Path = JUDGE_FILE)`. If the file exists and the
    run has judgments for that judge, add `"faithfulness": {"judge_id", "pooled": ratio, "fields": {name: ratio},
    "quote_not_in_context": int, "format_failures": int}` and `"correctness": {"judge_id", "pooled", "fields", "format_failures", "calibrated": false}`.
44. **`eval/judge.json`** (Create, written by `--calibration`). Keys: `judge_id`, `model`, `identity`,
    `ollama_version`, `prompt_version`, `prompt_sha`, `calibration` (a `CalibrationResult` plus `attempts`, the number
    of judge and prompt attempts tried).
45. **`Makefile`** (Modify). Add `eval-judge: python -m eval.harness.judge $(RUN) $(if $(REPEAT),--repeat)` and
    `eval-calibrate: python -m eval.harness.judge --calibration --judge $(JUDGE) $(if $(REPEAT),--repeat)`, and add
    both to `.PHONY`.
46. **Tests** (Create):
    *   `tests/unit/eval/test_families.py`: barred prefixes, including `deepseek-r1`; a non-judge tag; a prefix shared
        with a run model; the embedding model is ignored.
    *   `tests/unit/eval/test_judge.py`:
        *   `rebuild_context` equals the chunks in `phase1.extraction_messages` for a fixture paper;
        *   the faithfulness input has no gold quote, and the correctness input has no chunks;
        *   a quote not in the context counts as unfaithful;
        *   stored keys are skipped and `--repeat` ignores them;
        *   a family clash is refused;
        *   `not_found` values are not judged;
        *   the revision rule allows one revised prompt per judge and set and refuses a third.
    *   `tests/unit/eval/test_calibration.py`:
        *   the item mix and counts;
        *   seeded shuffling and opaque IDs;
        *   kinds hidden from `labels.csv`;
        *   refusal while unlabelled;
        *   the pass arithmetic at 26/30, 25/30, 7/8, 6/8, 4/5 and 3/5, and at 34 items (30 needed);
        *   top-up when unfaithful values are fewer than 8, and when hard unfaithful values are fewer than 5;
        *   the perturbation rule.
    *   `tests/unit/eval/test_phase1_adapter.py`: `phase1-k2` keeps rank ≤ 2 and reports `retrieval_top_k` 2; `phase1`
        still reports 5.
    *   `tests/unit/eval/test_scoring.py`: the judgment sections, and no change when the judge file is absent (a
        `tmp_path` file).

#### Step 6: A5 and block close

47. **`eval/results/20261127T160606-phase1-e7f7169.json`** (Modify, by `make eval-score`). It gains the faithfulness
    and correctness sections.
48. **`eval/reports/2b_block_a.md`** (Create). The latency budget and noise; the calibration result (2×2 table, recall
    by kind, repeat difference, judges and prompts tried, judge selected); the baseline faithfulness and correctness.
49. **`docs/findings.md`** (Modify). The baseline faithfulness count (faithful/judged, pooled and per field), linked
    to `eval/results/20261127T160606-phase1-e7f7169.json`.
50. **`docs/backlog.md`** (Modify). Add the Future Improvements items, at the next free numbers.
51. **`docs/reviews/2b_block_a_drift_check.md`** (Create; the EGM check that the code matches this design) and
    **`docs/notes/phase2b_explanations.md`** (Create; the Block A section, explaining what was built for the owner).
52. **`docs/plan_v2.md`**, **`docs/STATUS.md`** (Modify). Tick the Block A boxes and set the next step in
    `docs/STATUS.md` to the Block B brainstorm.

### Verification Plan

*   **Unit tests:** `make test`. All new tests above pass. The golden transcript
    (`tests/e2e/test_golden_transcript.py`) is unchanged, because on the `test` profile the fake LLM is not wrapped
    and the context check is skipped.
*   **Static analysis & linting:** `ruff check src tests eval`, `ruff format --check src tests eval`.
*   **Integration:** `make integration` (`test_restart.py` with the new default).
*   **On the cluster**, in order:
    1.  `make ollama-models WHERE=cluster` twice; the second run prints "nothing to do".
    2.  `python -m eval.harness.truncation_check` reports no truncation.
    3.  Guard probe: send one extraction call of about 20k tokens to `qwen2.5-coder:7b-ctx16k` twice in a row (the
        second hits Ollama's prompt cache); both raise `PromptTruncatedError`. Record `ollama_version`.
    4.  A `make eval-run` with `EXTRACTION_MODEL=qwen2.5-coder:7b` stops with the `num_ctx` message.
    5.  Step 4's two runs, scores, budget and noise.
    6.  `make eval-compare CAND=20261127T160606-phase1-e7f7169 TARGET=extraction_found` (the reference compared with
        itself) gives `no change`.
    7.  Judges: for each judge in order, the memory check, then `make ollama-models WHERE=cluster`.
    8.  `make eval-run ADAPTER=phase1-k2`, then `python -m eval.harness.calibration build`, then the owner labels
        (with top-up if needed).
    9.  `make eval-calibrate JUDGE=<judge_id>` per judge until one passes, then `make eval-calibrate JUDGE=<judge_id>
        REPEAT=1`.
    10. `make eval-judge RUN=20261127T160606-phase1-e7f7169`, then `make eval-score RUN=20261127T160606-phase1-e7f7169`.
*   **Block A is done** when G1 to G6 are met, or when `eval/reports/2b_block_a.md` and A4 record which goal was not
    met and why. If no judge passes, the report gives each tried judge's 2×2 table and recall by kind and states that
    baseline faithfulness is not reported.

--------------------------------------------------------------------------------

*Drafted with EGM*
