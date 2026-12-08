# Phase 2b — Shared rules, Block A (Setup and judges), Block C (Paper reading), and Block B (Paper selection)

*   **Owner and author:** Mohamed Elsayed ("the owner" below)
*   **Status:** Block A closed 2026-11-29 ([report](../../eval/reports/2b_block_a.md));
    Block C closed 2026-12-04 ([report](../../eval/reports/2b_block_c.md));
    **Part 4 (Block B — Paper selection)** reviewed 2026-12-05 ([consolidated review](../reviews/2b_block_b_consolidated_review_report.md); ready for Step B1)
*   **Date:** 2026-11-28 (Part 3 Addendum: 2026-12-02; Part 4: 2026-12-05)
*   **Predecessor:** [Block A concepts brief](../reviews/2b_block_a_concepts_brief.md); owner decisions in
    [decisions.md](../decisions.md) (2026-11-28 rows)
*   **Review:** [consolidated review report](../reviews/2b_block_a_consolidated_review_report.md); this revision
    applies its action items A1 to A30

--------------------------------------------------------------------------------

## Overview

Phase 2b improves the pipeline in four blocks, A to D ([plan section 10](../plan_v2.md#phase-2b--pipeline--v04)):

*   **Block A, Setup and judges** (this design): no experiment; it builds what every later experiment depends on.
*   **Block B, Paper selection:** screening and search.
*   **Block C, Paper reading:** chunking, retrieval and extraction ([Part 3](#part-3--block-c-paper-reading)).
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
to D link to rather than copy, and [Part 2, Block A](#part-2--block-a) (A1 to A5). Block C's design is
[Part 3](#part-3--block-c-paper-reading), at the end of this file.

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
the table below whose kind is "Target or guard", except the target. The gates are not guards; `correctness` is a guard
only in Block C (amendment g).

| Metric | Unit and population | Win | Loss | Kind |
| --- | --- | --- | --- | --- |
| `screening_include` | Paper; gold includes in the screening set (22) | Cand `include`, ref not `include` | Ref `include`, cand not `include` | Target or guard |
| `screening_exclude` | Paper; gold excludes in the screening set (36) | Cand `exclude`, ref not `exclude` | Ref `exclude`, cand not `exclude` | Target or guard |
| `search_precision` | Relevant top-10 slot, pooled over 3 topics (30); not paired | Cand count − ref count, when positive | Ref count − cand count, when positive | Target or guard, from Block B |
| `retrieval_recall` | Gold `found` field (29) | Gold quote in cand's top 5, not in ref's | The reverse | Report only from Block C (amendment a); target or guard before |
| `prompt_recall` (from Block C) | Gold `found` field (29) | Gold quote anywhere in cand's prompt (`context.json`), not in ref's | The reverse | Target or guard |
| `extraction_found` | Gold `found` field (29) | Cand `found`, ref `not_found` | The reverse | Target or guard |
| `faithfulness` | (Paper, field) that **both** runs report `found` | Cand faithful, ref unfaithful | The reverse | Target or guard |
| `correctness` | (Paper, field) gold `found` and reported `found` by both | Cand `yes` or `partial`, ref `no` | The reverse | Guard in Block C, target for Block C extraction experiments (`CX-M+FB`; amendment i, extended 2026-12-02); report only before (uncalibrated) |
| `complete` (from 2026-12-02) | (Paper, field) gold `found` and reported `found` by both | Cand `yes`, ref not `yes` | The reverse | Report only as guard; target for Block C synthesis experiments (`CX-P3`, conditional `CX-PF`; amendment i, 2026-12-02) |
| Include gate | Gold includes | — | Any gold include that ref keeps (`include`/`uncertain`) and cand marks `exclude`/`failed` (from Block B) | Gate: 0 `exclude`/`failed` (no cap on `uncertain` since 2026-12-08) |
| Failed-calls gate | `screening_1` `failed` records plus extraction errors | — | Cand count > ref count | Gate |
| Latency gate | The candidate run's latency estimate (the harness formula, stored as `latency_budget_s` in its results file) | — | Above the budget in S2 | Report only in Blocks C and B (decisions 2026-12-01, 2026-12-05); gate in Block D |

**Verdict.** A metric is **worse** when losses − wins ≥ 2.

*   **`reject`**: any gate fails, or any guard is worse.
*   **`keep`**: not rejected, and on the target metric wins − losses ≥ 2.
*   **`no change`**: everything else, for example a target net of +1. Only `keep` moves the pointer.

A guard that is not measured for both runs (`faithfulness` without judgments for the current judge;
`search_precision` before Block B) is printed as "not measured" and skipped. A target that is not measured is refused.

Notes on the table:

*   Screening reads `screening_1.json`. The harness screens every paper twice to measure noise within a run; the
    scores use pass 1.
*   Gold `uncertain` papers (2) are left out of both screening metrics. A model `uncertain` counts as "not exclude";
    from Block B (decisions 2026-12-05), `#37` sends `uncertain` papers downstream, so model `uncertain` on a gold
    `include` is non-loss on `screening_include` and capped by the Include gate (`<= 3` `uncertain`, `0`
    `exclude`/`failed`).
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
*   **Block C amendments (2026-11-30).** Settled in [Part 3, C2](#c2-prompt_recall-and-the-s1-amendments-scaffolding),
    each with a `decisions.md` row: (a) `prompt_recall` is a target or guard, `retrieval_recall` report only; (b) a
    reference value judged unfaithful that the candidate drops to `not_found` is not an `extraction_found` loss; (c)
    with target `faithfulness`, a keep needs net ≥ 2 + the judge's repeat difference; (d) a keep needs target wins
    from at least 2 papers; (e) the latency report uses the reference's screening time when screening is unchanged, and
    latency is report-only in Block C with no reject rule (owner decision 2026-12-01); (f)
    a new verdict `accept fix` (no gate fails, no guard worse, no target needed); (g) correctness is a guard in every
    Block C comparison where it is not the target, and the owner reviews the flipped fields when it decides a verdict;
    (h) `keep_threshold` in `eval/reference.json` (default 2) is the keep bar for a target an LLM judges (`correctness` or
    `complete`), `prompt_recall` keeps 2, guards stay at 2; (i) `correctness` (`CX-M+FB`) and `complete` (`CX-P3`,
    conditional `CX-PF`) may serve as the target for Block C's redesigned extraction experiments, with all other metrics
    as guards and owner review of flipped fields per amendment g (extended 2026-12-02). Recall depth stays 5 whatever
    top-k a setting uses. Amendments g and h were revised after the design review (2026-11-30).
*   **Block B amendments (2026-12-05).** Settled in [Part 4, B1](#b1-s1-amendments--eval-scaffolding) and
    `docs/decisions.md`: Include gate rejects `ref not in {"exclude", "failed"} and cand in {"exclude", "failed"}` (`0`
    allowed) (the `> 3` `uncertain` cap was removed 2026-12-08, post hoc; `uncertain` on gold `include` is non-loss on `screening_include`;
    `uncertain` on gold `exclude` is not a win); `search_precision` is enabled (unpaired, `MIN_WIN_PAPERS` skipped,
    `not measured` when candidate lacks live `search.json`); `correctness` stays a guard for any Block B experiment
    that touches ingestion, PDF download, document processing or extraction code (and in `FIX=1` runs), and is
    report-only only for search and screening changes (`target in {"screening_include", "screening_exclude",
    "search_precision"}`); latency stays report-only.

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
*   **Report-only in Block C (owner decision 2026-12-01).** In Block C latency is report-only, with no reject rule;
    `eval-compare` prints the estimate against the 174.48 s budget for information only. Latency optimisation and the
    budget check (`CG6`, "one run within the latency budget", [plan section 11](../plan_v2.md#11-constraints)) move to
    Block D.
*   **One retry (when gated, from Block D).** If the latency gate fails, the candidate is run once more and the gate is
    checked on that second run; the other metrics come from the first run. The budget check uses this formula on an eval
    run, not the wall-clock time of a `new_topic` run.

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

**Correctness** (uncalibrated; guard in Block C, amendment g). One call per (paper, field) that is gold `found` and
reported `found`. Under prompt `v3` (owner decisions 2026-12-01), the call gets the field name, field description,
extracted value, `gold_value`, and `gold_quote` (as context). It does not get the chunks, and the faithfulness call
does not get the gold value or gold quote, so neither verdict leaks into the other. It returns `correct` (`yes` =
Correct, `partial` = Partially correct, `no` = Incorrect). `yes` and `partial` count as `correctness` (primary metric
in scoring and `eval-compare`); `yes` alone is reported beside it as `complete` (`correctness.complete` in results JSON
and report-only in `eval-compare`). Correctness uses its own prompt SHA (`correctness_prompt_sha`) so correctness
prompt updates do not invalidate faithfulness calibration or cached faithfulness verdicts. The correctness judge is the
selected cluster or Groq judge. It is never a Claude model, because Claude pre-filled the extraction gold; if the
Claude CLI becomes the faithfulness judge, correctness is judged by the best cluster judge tried and marked so.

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

## Part 3 — Block C (Paper reading)

*   **Status:** Reviewed 2026-11-30 ([consolidated review report](../reviews/2b_block_c_consolidated_review_report.md));
    the owner's ten review decisions and the agent's fixes are applied; Stage 9 re-run
    ([report](../reviews/2b_block_c_implementation_readiness_rerun_report.md))
*   **Date:** 2026-11-30
*   **Predecessor:** [Block C concepts brief](../reviews/2b_block_c_concepts_brief.md); owner decisions of 2026-11-29
    and 2026-11-30 in [decisions.md](../decisions.md)
*   **Draft:** [design draft](../reviews/2b_block_c_design_draft.md)

A "decision N" below is item N of the brief's
[Key Decisions list](../reviews/2b_block_c_concepts_brief.md#key-decisions--staging-for-next-steps); each item also
has a dated row in `decisions.md`. Block C changes the shared rules only through the S1 amendments a to i
([C2](#c2-prompt_recall-and-the-s1-amendments-scaffolding)).

### Overview

Block C works on paper reading: how a paper's text is cut into chunks, which chunks reach the extraction prompt, and
what the extraction model returns for each field ([plan, Block C](../plan_v2.md#block-c--paper-reading)). The Phase 2a
and Block A measurements show that the answer is usually not in the prompt: the gold quote is in the extraction prompt
for 10 of 29 gold fields. When it is there, 5 of 9 judged values are correct; when it is not, 2 of 16 are.

The block first builds the measurement (a record of what the model was shown, and a metric read from it), then fixes
the output format so every value cites its evidence, then runs three diagnostics that never move the reference
(oracle, full paper, placebo), and only then runs the 4 to 5 single-change experiments the diagnostics choose. It ends
with a check on unseen papers and one Claude Sonnet confirmation.

### The Problem

**The passage that holds the answer does not reach the model.** Retrieval embeds each 1,200-character chunk with
MiniLM, asks one keyword-list query per field, and keeps the 5 closest chunks. For 21 of the 23 fields whose gold quote
is not in the field's own top 5, the gold chunk ranks below 10th; on the 59-page paper it ranks 35th to 152nd of 168.
11 of the 23 misses are quotes on pages 1 and 2, the abstract and introduction. 182 of the 406 chunks are longer than
MiniLM's 256-token input, so their ends are never embedded, but only 1 gold quote starts in such an end.

**Even with the passage present, extraction is often wrong.** 4 of the 9 judged values whose gold passage was in the
prompt do not match the gold. The prompt also limits context: its limitations-only rule tells the model to use "only
the limitations-related chunks" for limitations (`src/llm/prompts/extraction.py`).

**The output cannot be checked.** The model returns one string per field, with no status and no pointer to the text it
used. Retrieval returns chunk texts only (`search_chunks`), so the page of a value can only be guessed by text lookup.
The plan requires that every `found` value has an evidence chunk.

**The current metrics cannot measure the changes this block needs.** Recall@5 counts a quote only if it is in the
field's own top 5. The model, however, sees the chunks of all five fields. So the per-field count is 6/29, but the
prompt holds 10/29. Pinning pages or sending the whole paper raises "in the prompt" because more text is sent, so it
has to be read with correctness and latency. Nothing records the context that was sent; the judge rebuilds it from
`retrieval.json`, which cannot describe pinned pages or a whole paper. A context change changes every value, even at
temperature 0, and the noise of such a change has never been measured.

**The margins are small.** The latency budget (174.48 s) leaves about 2.9 s per paper for any added retrieval or
extraction work. There are 29 gold fields on 6 papers, and the 59-page paper holds 5 of them, so a net gain of 2 can
come from one paper.

### Goals

Each goal is checked at the end of Block C. Metric names refer to the S1 table as amended by this block.

*   **CG1. The measurement reproduces the reference.** Every eval run writes, per paper, the context the extraction
    model was sent (`context.json`). On the reference run `20261127T160606-phase1-e7f7169`, `prompt_recall` is 10/29,
    re-scoring changes no other number, `make eval-judge` makes no new call, and a retrieval-only run of the default
    settings gives the reference's blocks on all 6 papers.
*   **CG2. The diagnostics are measured and read by a rule written before they run.** The oracle, full-paper/model and
    placebo diagnostics are scored and judged; each reading rule is a `decisions.md` row before its run; the results
    choose the experiment queue (7B `CD2` superseded by `D-D` and the 2026-12-02 redesign).
*   **CG3. More answers reach the prompt, and more are right and complete.** The final reference has `prompt_recall`
    above 10/29, reached by kept experiments, and beats `CF` under correctness judge `v3` (`> 16/29` correct and
    `> 3/29` complete, reporting against `≥ 22/29` correct and `≥ 10/29` complete as a reference bar; owner review of
    flipped fields, amendment g; updated 2026-12-02).
*   **CG4. Faithfulness above the baseline.** In the final reference, the calibrated judge (`gpt-oss:20b-ctx32k` once
    promoted) rates a higher share of reported `found` values faithful than the re-judged frozen baseline (`20/25` under
    `ctx16k`), and `faithfulness` is not worse than the frozen baseline under S1.
*   **CG5. Every `found` value has evidence** (definition in [C5](#c5-evidence-recording-guarded-fix-cf)). Met when
    the final configuration enforces evidence (CX7 kept); otherwise the evidence share is reported and the block
    report says why.
*   **CG6. Moved to Block D (owner decision 2026-12-01).** Latency is report-only in Block C, with no reject rule;
    latency optimisation and the 174.48 s budget check move to Block D.
*   **CG7. The result holds with a second judge, and is reported outside the gold set.** Claude Sonnet gives the same
    faithful or unfaithful verdict as the selected judge on at least 80% of the final reference's `found` values. The
    faithfulness of the final configuration on 5 unseen papers is reported (no bar).

If a goal is not met, the block's report says why, and the block closes on that record (plan rule).

### Non-Goals

*   **High-latency retrieval steps:** a cross-encoder reranker, contextual retrieval and HyDE (backlog #52 to #54). They
    cost more than the 2.9 s per paper of headroom.
*   **Embedders other than the current MiniLM and the CX5 candidate `bge-small-en-v1.5`:** a 768-dimension model needs
    a vector-column migration (Block D) and more CPU time than the headroom.
*   **Re-chunking:** token chunking, overlap and section-aware retrieval (backlog #32). Only 1 of 29 gold quotes starts
    in a cut chunk end; overlap breaks the join of neighbouring chunks in scoring and in the judge; the PDF text has no
    headings. Token chunking returns only under the oracle's rule (CD1).
*   **The shared `extractions` table and its store node:** they move to Block B with the `screenings` table (owner
    decision 2026-11-30). Evidence stays in the run outputs and the pipeline state.
*   **Parallel extraction:** moves to Block D's end-to-end run (owner decision 2026-11-30).
*   **The generation-model benchmark** (Block D), and new derived models other than the 32k extraction and judge models.
*   **A `pages` table** (backlog #28): page text is rebuilt from the chunks, which together cover each page with no
    overlap.
*   **More extraction gold, and calibrating the correctness judge** (backlog #49; the owner reviews flipped fields
    instead, amendment g).
*   **Screening, search and ingestion changes** (Block B), and **changing the shared cluster Ollama deployment**.

### Critical User Journeys (CUJs)

#### CUJ 1: Run a Block C experiment

*   **Given**: the reference run in `eval/reference.json` has `context.json` and judgments; the experiment's row in
    `docs/experiments_2b.md` names its target metric and its one changed setting; the setting passed the offline screen
    (retrieval candidates only).
*   **When**: the owner runs `make eval-run` with the setting changed (`.env` or the environment), then
    `make eval-judge RUN=<id>` and `make eval-compare CAND=<id> TARGET=<metric>`.
*   **Then**: the comparison prints wins and losses per metric, the papers the target wins come from, the gates and a
    verdict (`keep`, `reject`, `no change`). The run's provenance records every context setting. If correctness
    decides the verdict, the owner reviews the flipped fields before the row is written.

#### CUJ 2: Accept the evidence fix

*   **Given**: the owner has written the evidence prompt (v2).
*   **When**: the owner runs `make eval-run`, `make eval-judge RUN=<id>` and `make eval-compare CAND=<id> FIX=1`.
*   **Then**: the verdict is `accept fix` when no gate fails and no guard is worse; no target is needed. The run becomes
    the reference. On a rejection the owner revises the prompt once and runs it again.

#### CUJ 3: Read a diagnostic

*   **Given**: the reading rule for the diagnostic is in `docs/decisions.md`.
*   **When**: the oracle, full-paper or placebo run is scored and judged.
*   **Then**: its `experiments_2b.md` row says "diagnostic, not compared" and applies the reading rule: it names the
    experiments it adds to or removes from the queue, or (placebo) the `keep_threshold` it writes. The reference run
    does not move.

### Technical Plan (Architecture)

#### How the pieces fit

```text
 [src] chunks ──► context builder ──► blocks ──► render ──► extraction LLM ──► answers per field
       (repository:   (settings: pin,     (id, section,   (prompt v1,          (status, value,
        list_chunks,   dedup, queries,     rank, page,     v2, v2-full)          block id, quote)
        rank_chunks)   hybrid, embedder,   ordinal, text)                        + evidence check (C5)
                       full paper)
                                │                                                     │
 [eval] adapter (phase1, oracle, placebo) ──► run.py writes retrieval.json, context.json, extraction.json
                                │
        scoring: prompt_recall, evidence share   judge: reads context.json   compare: S1 as amended (C2)
```

The context builder is the one place that decides what the extraction model reads. It replaces
`retrieve_field_chunks` and the chunk rendering in `src/llm/prompts/extraction.py`; the old code is deleted, not kept
beside it. Every candidate experiment and the full-paper diagnostic are builder settings; the oracle and the placebo
are eval-only adapters that edit the builder's blocks and render them with the same function.

#### C1. Context blocks and `context.json` (scaffolding)

**Blocks.** `build_context(repository, paper_id)` (`src/pipeline/retrieval/context.py`; settings through
`get_settings()`) returns a `BuiltContext`: the paper's ordered blocks, the per-field ranking and the mode. A block is
one chunk as it appears in the prompt: `block_id` (`B1`, `B2`, … in prompt order), `section` (`method`, `dataset`,
`task`, `main_findings`, `limitations`, `front` for pinned pages, `full` for a whole paper), `rank` (within its field
section, else none), `page`, `ordinal` and `text`. The block type is a `TypedDict` in `src/llm/prompts/extraction.py`,
so the pipeline can import it, `src/llm` imports nothing from `src/pipeline`, and blocks stay plain JSON in the state.

**The v1 layout** is the five field sections in prompt order (method, dataset, task, findings, limitations). For
each field the builder takes `rank_chunks(limit=5)` (cosine distance, ties broken by ordinal, as `search_chunks` does
today) and drops a chunk whose text equals one already chosen for that field, as `retrieve_field_chunks` does; a
block's `rank` is counted after that drop, as today. So a section can hold fewer than 5 blocks, and a chunk can appear
in several sections. Rendering the v1 layout gives the v1
user prompt byte for byte.

**Repository.** Two methods replace `search_chunks`, in both repositories: `list_chunks(paper_id)` returns every chunk
(page, ordinal, text) in reading order, and `rank_chunks(paper_id, query_embedding, limit)` returns the closest chunks
with page and ordinal. No caller looks up a page by text any more.

**State.** `document_processing_node` puts the paper's blocks, as dicts, in `context_blocks` on the paper (in both
places `retrieved_chunks_by_field` sits today: the paper entry and its `paper` dict), in place of
`retrieved_chunks_by_field`. `extraction_node` renders from them.

**`context.json`.** Every eval run writes `<outputs>/<run>/context.json`: per paper, the mode (`fields` or `full`), the
extraction prompt version, the blocks, the prompt characters and the prompt tokens. Prompt tokens are counted in the
harness, after the timed calls, from the rendered messages with the Qwen tokenizer
(`Qwen/Qwen2.5-Coder-7B-Instruct`, loaded once per run), so live, retrieval-only and backfilled runs are counted the
same way and the LLM call is unchanged. `retrieval.json` keeps its meaning: per field, the ranked chunks after the
in-field text drop and before cross-field dedup or pinning (`BuiltContext.ranking`), which recall@5 needs. The judge,
`prompt_recall`, the calibration builder and the evidence check read `context.json`; `rebuild_context` is deleted. The
reference and the calibration sources `phase1-k2` and `phase1-k3` get `context.json` once, through a backfill command
that applies the v1 layout to their `retrieval.json` (each keeps its own top-k); it is deleted at block end (C9).
Runs without `context.json` (the two latency runs, the laptop baseline) still load and score, without the `context`
section.

**Retrieval-only runs.** `make eval-run RETRIEVAL_ONLY=1` skips the model checks, search, screening and extraction. It
runs the builder on the 6 gold papers and writes provenance (status `retrieval_only`, empty `ollama_digests`, no
context length), `retrieval.json` and `context.json`, and no `timings.json`. It needs no Ollama.
`python -m eval.harness.context_tools compare <run> [--base <run>]` prints, against the
reference, the `prompt_recall` wins, losses and win papers, the prompt tokens per paper, and the number of papers whose
blocks equal the reference's. `eval-compare` refuses retrieval-only runs; they never become the reference.

**Provenance.** `RunProvenance` gains `context_settings` (every builder setting and its value). The adapter keeps its
name `phase1`; its behaviour now also depends on these settings, which the provenance records.

**Exit check (CG1).** All four checks of CG1 pass. The retrieval-only run is the live proof that the new builder and
`rank_chunks` reproduce v1.

#### C2. `prompt_recall` and the S1 amendments (scaffolding)

**`prompt_recall`.** Unit: a gold `found` field (29). A field is a hit when its gold quote is in the paper's prompt:

1.  de-duplicate the blocks by (page, ordinal);
2.  join consecutive ordinals of one page into one text (as `joined_runs` does now);
3.  `quote_on_page` (whitespace-normalized) must find the quote in one joined text.

Win and loss are paired per field, as for `retrieval_recall`. Per-field top-5 recall stays at 6/29. Finding F6
([findings.md](../findings.md)) counts "passage in context for 5 of 25" `found` values per field; the same count under
`prompt_recall` is 9 of 25. Scoring reports prompt tokens per paper beside it.

**S1 amendments**, each a dated note in S1 and a `decisions.md` row, implemented in `eval/harness/compare.py`:

| # | Amendment | Source |
| --- | --- | --- |
| a | `prompt_recall` is a "target or guard" metric; `retrieval_recall` becomes report only | decisions.md 2026-11-29 |
| b | A reference `found` value judged unfaithful that the candidate reports `not_found` is not an `extraction_found` loss | decisions.md 2026-11-29 |
| c | With target `faithfulness`, a keep needs net ≥ 2 + the selected judge's repeat difference from `eval/judge.json` (0 today). No Block C comparison targets faithfulness; CX7's offline rule (C6) uses the same bar | decisions.md 2026-11-29 |
| d | A keep needs its target wins from at least 2 papers; the comparison prints the papers | decisions.md 2026-11-30 |
| e | The latency report uses the reference run's screening time when both runs have the same screening model and prompt version; latency is report-only in Block C with no reject rule (moves to Block D) | decisions.md 2026-11-30, 2026-12-01 |
| f | `FIX=1`: no target is given, every "target or guard" metric is a guard, and the verdict is `accept fix` when no gate fails and no guard is worse | decisions.md 2026-11-30 |
| g | Correctness is a guard in every Block C comparison where it is not the target. When correctness decides a verdict (as the target, or as the guard that is worse), the owner reviews the flipped fields; the owner's reading counts, and the row says so | decisions.md 2026-11-30 (review) |
| h | `keep_threshold` in `eval/reference.json` (default 2) is the keep bar for a target an LLM judges (correctness, CX6); `prompt_recall` keeps 2; a guard is worse at 2 | decisions.md 2026-11-30 (review) |
| i | Correctness may be the target of one comparison, CX6; faithfulness and the other metrics are guards | decisions.md 2026-11-30 |

`Reference` in `compare.py` gains `keep_threshold` (default 2). Recall depth stays 5 whatever top-k a setting uses.

#### C3. Diagnostics (never move the reference)

Each diagnostic gets a reading rule in `docs/decisions.md` before it runs, a row in `experiments_2b.md` marked
"diagnostic, not compared", and judgments. All three run after the evidence fix (C5), in the v2 format, so they are
read against the reference the experiments use. Correct counts are absolute counts of the 29 gold fields judged
correct, with the paired S1 net beside them.

**CD1. Oracle** (adapter `oracle`, eval-only; it loads the extraction gold when it is created). The v1 blocks, except
that for each gold field whose quote is not in that field's own section (`prompt_recall`'s test on that section's
blocks), the section's rank-5 block is replaced by the chunk that holds the gold quote. A quote across two consecutive
chunks of one page replaces it with both (the section then has 6 blocks); a section with fewer than 5 blocks gets the
chunk added. A quote across a page break is not swapped and is counted as a boundary miss. Nothing else changes.
Reading rule:
*   oracle correct count minus reference correct count is the largest gain better retrieval can give at this prompt;
*   if it is below +2, the retrieval candidates (CX2 to CX5) drop to at most two, which the owner picks;
*   fields still wrong with the gold chunk in their own section are extraction errors; the block report lists them;
*   if 2 or more oracle misses are boundary misses, token chunking with overlap (backlog #32) returns as a candidate.

**CD2. Full paper where it fits** (adapter `phase1` with `CONTEXT_FULL_PAPER=true` and
`EXTRACTION_MODEL=qwen2.5-coder:7b-ctx32k`). Needs:
1.  the 32k extraction model and the judge `gpt-oss:20b-ctx32k`, each loaded only after a free-GPU-memory check (the
    check and its threshold are in `eval/README.md`);
2.  the 32k judge calibrated on `calibration_v1` under the S3 gate (30 calls), recorded without being selected.

The builder sends a paper whole when it fits: one `full` section with every chunk in reading order, under the
full-paper template `v2-full`, which is the v2 template with one section and without the limitations-only rule. A
paper fits when its chunk characters / 3 is at most `full_paper_max_tokens` (default 28,000, leaving room for the
template and the answer in 32,768); otherwise it gets the v1 blocks and the v2 template (mode `fields`). The prompt
guard stays as a backstop; if it trips, the call counts as an extraction error. The 32k judge judges this run and
re-judges the reference, so the two are read with one judge. Reading rule:
*   on the papers sent whole, compare correct counts, faithfulness and `extraction_found` with the reference;
*   if correctness gains at least 2 there, from at least 2 papers,
    CX6 ("full paper when it fits") enters the queue, last among the candidates (latency is reported for information, decision 2026-12-01);
*   report the share of the screening-set gold includes whose full-paper prompt would fit (their page text frozen
    first, no LLM call), which shows how often production would fall back to retrieval;
*   if the character estimate leaves out a paper whose real token count fits, the divisor is corrected once, with a
    `decisions.md` row, before CX6.

**CD3. Placebo** (adapter `placebo`, eval-only). The builder's blocks with the order inside each field section
reversed; block ids are renumbered in prompt order, as the renderer always does. It runs after CD2, before the first
experiment. Movement = |wins − losses| of correctness against the reference; the flips (wins plus losses) of
correctness, faithfulness and `extraction_found` are reported beside it.
*   If movement ≥ 2, `keep_threshold` in `eval/reference.json` becomes movement + 1 (amendment h: it applies to CX6's
    correctness target only).
*   If any guard's |wins − losses| is 2 or more, a `decisions.md` row sets the response before the first experiment
    (tripwire, as in A3).

#### C4. Candidate experiments and how the final set is chosen

Each candidate is one builder setting, off by default. After CD1 to CD3, their reading rules choose the queue (4 to 5,
fewer if the rules drop more; recorded in `docs/experiments_2b.md` with the reasons). Each retrieval candidate is then
screened when it is built: a retrieval-only run against the current reference; a candidate whose `prompt_recall` net is
below 2, or whose wins come from one paper, is not run on the cluster, its code is deleted and its row says "screened
out".

| ID | Setting | Change | Target | Who writes it |
| --- | --- | --- | --- | --- |
| CX1 | `CONTEXT_PIN_PAGES=2` | Every chunk of pages 1 and 2 goes into one `front` section ("Front-matter chunks (pages 1–2):", separator `--- FRONT CHUNK ---`, each block keeping its `[Bn p.k]` label), once, placed before the field sections; field sections take their top 5 from the other chunks. The limitations-only rule also allows the front section; the field template becomes `v3` | `prompt_recall` | agent |
| CX2 | `CONTEXT_DEDUP=true` | A chunk appears only in the first field section that ranks it; later sections fill to 5 from their next-ranked chunks | `prompt_recall` | agent |
| CX3 | `FIELD_QUERY_STYLE=questions` | Field queries are questions, one per field, in `src/pipeline/retrieval/queries.py`; committed before the screen, field-generic (no topic or paper wording) | `prompt_recall` | **owner** (the questions) |
| CX4 | `RETRIEVAL_MODE=hybrid` | Per field, BM25 (`rank_bm25.BM25Okapi`, default parameters; lower-case `\w+` tokens, no stop words) over all the paper's chunks with the field's query text, and the vector ranking over all chunks, fused by reciprocal rank fusion with k = 60, ties by ordinal; then top 5 | `prompt_recall` | agent |
| CX5 | `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5` | 384 dimensions, 512-token input. The query prefix follows from the model name (bge: "Represent this sentence for searching relevant passages: "; MiniLM: none), so this is one setting. The eval embeds every chunk on every run; re-embedding the library goes with Block D's migration item. If rejected, only the prefix logic is deleted | `prompt_recall` | agent |
| CX6 | `CONTEXT_FULL_PAPER=true` with `EXTRACTION_MODEL=qwen2.5-coder:7b-ctx32k` | Only if CD2 qualifies it: full paper when it fits, the field layout otherwise. One candidate with two settings (owner, decision 9). Before it runs, the 32k judge becomes the selected judge (C3, owner decision 2026-11-30) | correctness (amendment i); faithfulness a guard | agent |
| CX7 | `EVIDENCE_ENFORCEMENT=true` | C6 (offline) | C6's rule | agent |

The order is CX1 to CX6 in table order (only the chosen ones), then CX7. A kept setting becomes the default in
`src/llm/settings.py` in the same commit that moves the reference.

#### C5. Evidence recording (guarded fix CF)

**Output.** The extraction output becomes, for each scored field, an answer with `status` (`found` or `not_found`),
`value`, `block_id` (the block the value comes from) and `quote` (words copied from that block); `block_id` and `quote`
are `null` for `not_found`. `paper_type`, `relevance_to_research_question` and `confidence` stay plain values. The
schema does not validate `block_id`, because a re-ask would change the run. The prompt renders each block with its id
and page (`[B17 p.2]`). **The owner writes the v2 prompt** (`SYSTEM_PROMPT` and the field template in
`src/llm/prompts/extraction.py`); the agent writes the schema first, then the rendering of ids, the UI display and the
tests. `v1_status` (reading "not specified" out of free text) is deleted: the status comes from the model.

**Evidence.** A `found` value has evidence when its `block_id` names a sent block and its quote is found in that
block: the quote is split at ellipses only, and each span must be in the cited block or run from it into the next
sent block (the block with the next ordinal on the same page), with whitespace and line-break hyphens ignored. A
missing or unknown id, or a quote not in the cited block, means no evidence. Unlike the judge's `quote_in_chunks`, the
quote is not split at sentence ends: evidence is one passage. One matcher does this,
`has_evidence(blocks, block_id, quote) -> Evidence | None` in `src/pipeline/extraction/evidence.py` (`Evidence` holds
`block_id`, `quote`, page and ordinal). The extraction node stores, beside `rag_extraction`, an `evidence` entry per
scored field (`Evidence` as a dict, or `null`); the UI shows the page and Block B's table will read it. The adapter
copies it into each `FieldRecord` (`evidence`, optional, absent in v1 runs), and scoring reports the share of `found`
values with evidence (CG5; "not measured" for a v1 run).

**Accepting it.** CF is one cluster run, judged, compared with `FIX=1`. `accept fix` moves the reference. If it is
rejected, the owner revises the prompt once and it runs again. If the second run is rejected too, Step 3's code is
reverted except the unused matcher, the diagnostics and experiments run in the v1 format (CD2's full template is then
`v1-full`: v1 with one section and without the limitations-only rule), CX7 is dropped, CG5 is not met and the block
report says why.

#### C6. Evidence enforcement (CX7, offline)

Enforcement turns a `found` value without evidence into `not_found` (the value is kept in the raw output). It needs no
cluster run, because it only removes values: `python -m eval.harness.enforce <run>` writes a derived run
`<run>-enforced` from the current reference's saved outputs (the same files; `extraction.json` filtered; the judgments
filtered to the surviving values, whose verdicts are unchanged; `context_settings["evidence_enforcement"]` set to
true) and prints, per paper, the dropped values the reference's judgments rate unfaithful and faithful.

**Kept** when dropped-unfaithful − dropped-faithful ≥ 2 + the judge's repeat difference (amendment c), from at least 2
papers, and `make eval-compare CAND=<run>-enforced FIX=1` gives `accept fix` (under amendment b a dropped unfaithful
value is not an `extraction_found` loss; a dropped faithful one is). On a keep, `evidence_enforcement` defaults to on
in `src`, the extraction node applies the same matcher (the model's answer stays in `rag_extraction_raw`), and the
derived run becomes the reference.

#### C7. Unseen papers and the Sonnet confirmation (block end)

**Unseen papers (CG7).** 5 gold includes that are not extraction-gold papers and whose PDF downloads and has text,
picked in paper-key order: 2 from t1, 2 from t2, 1 from t3. CD2's step freezes their page text and writes the pick to
`unseen.json` in the gold folder (paper key, topic, `pdf_sha256`). `make eval-run PAPERS=unseen` skips search and
screening, checks each page text against that file's hash, and retrieves and extracts these papers with the final
configuration and each paper's topic (status `unseen`). `make eval-judge` judges faithfulness only (correctness needs
gold). Scoring of an unseen run needs no screening or timings and gives found share, faithful share and prompt tokens
per paper.

**Sonnet confirmation (CG7).** After owner approval (the chunks leave the machine), `claude-sonnet-5-5` through the
Claude CLI judges faithfulness on the frozen baseline and the final reference, one call per paper returning a verdict
per `found` value. The agent writes its prompt; it is kept outside the selected judge's `prompt_sha()`. A value Sonnet
leaves out counts as a disagreement. Confirmed when Sonnet's verdict class (faithful or not) matches the selected
judge's on at least 80% of the final reference's `found` values. Verdicts are stored under
`judgments/claude-sonnet-5-5/`; they never feed S1.

#### C8. Loop 2 check

Loop 2 is the plan's targeted re-retrieval for a field the system did not find (different phrasing, more chunks, at
most 2 iterations; [plan section 5.3](../plan_v2.md#53-pipeline-loops)). It is not built unless, after the
last experiment, 3 or more gold fields are `not_found` while their gold quote is in the prompt (decisions.md
2026-11-29). If triggered, it gets its own design addendum.

#### C9. Block end clean-up

The settings and code of rejected or screened-out candidates are deleted, with their tests; their rows in
`experiments_2b.md` keep the record. The backfill command and the oracle and placebo adapters are deleted; their
outputs stay in the data folder. Kept settings become plain code paths if they are always on.

### Risks and Mitigations

| Risk | Effect | Mitigation | Where |
| --- | --- | --- | --- |
| The 32k judge fails its calibration, or the shared GPU never has the free memory for the 32k models | CD2 has no faithfulness reading; CX6 cannot be guarded | CD2 is read on correctness (judged by the selected 16k judge with `--correctness-only`; correctness needs no chunks) and `extraction_found` only, CX6 is dropped, and the row records it | C3 |
| `calibration_v1` holds only short contexts | A pass does not show the 32k judge handles 23k-token contexts | Stated as a caveat on every full-paper faithfulness number; the Sonnet confirmation (C7) is the second check | C3, C7 |
| The scaffolding does not reproduce 10/29 or the reference's blocks | Every later number is suspect | Stop and fix before any cluster run | C1 |
| The owner writes the CX3 questions and the evidence prompt while knowing the gold | Gold leaks into the prompts scored on the same 6 papers | Both are field-generic; the CX3 questions are committed before their screen; the oracle runs after the evidence prompt, so its error list cannot shape it | C4, C5 |
| The placebo moves a guard by 2 or more | Harmless changes would be rejected | Tripwire row before the first experiment | C3 |
| A kept CX6 makes production load a 32k model | Model swaps and more memory on every real run, hidden by the eval's warm-up | The pipeline's start check (A1) still checks `num_ctx`; Block D's end-to-end run measures memory and swap time | NFR |

### Alternatives Considered

Each rejection below is an owner decision; the rows are in `decisions.md` (2026-11-29 and 2026-11-30). Reranker,
contextual retrieval, HyDE, 768-dimension embedders and re-chunking are in the Non-Goals with their reasons.

#### Alternative 1: Each change as an eval adapter, ported to `src` when kept

*   **Pros**: less code before a change is kept; `src` untouched until then.
*   **Cons**: the eval would measure adapter code, not the pipeline; a port can differ in behaviour or latency.

#### Alternative 2: Oracle and placebo as `src` settings too

*   **Pros**: one code path for every run.
*   **Cons**: the oracle needs gold data and the placebo has no use in production, so both would be settings the
    pipeline never uses. (Full paper is a setting, because it is also CX6.)

#### Alternative 3: Evidence recording as "fix, no metric"

*   **Pros**: no new verdict.
*   **Cons**: the output change changes every value, so a fix with no measurement could hide a loss that every later
    experiment is measured against.

#### Alternative 4: Evidence enforcement as a cluster run with an owner-written enforcement prompt

*   **Pros**: tests whether the model itself cites better when told its values will be checked.
*   **Cons**: S1 `faithfulness` counts only values both runs report `found`, so dropping values adds no win; any win
    would come from the new wording, a second change. The wording is a separate prompt experiment (backlog).

#### Alternative 5: Calibrate the correctness judge now (backlog #49)

*   **Pros**: correctness, which decides several verdicts, would be a calibrated number.
*   **Cons**: about 20 more owner labels before any experiment; reviewing only the flipped fields when correctness
    decides a verdict costs fewer labels and covers the same decisions.

#### Alternative 6: Token-budget context builder (one budget T)

*   **Pros**: one parameter; full paper is T = infinity.
*   **Cons**: changing T changes pinning, dedup and neighbours at once, which breaks one change per experiment
    (backlog #55).

#### Alternative 7: Full paper at 16k first

*   **Pros**: no new model or memory check.
*   **Cons**: covers 3 of 6 papers; 32k covers 5.

#### Alternative 8: Keep `search_chunks` and look pages up by text

*   **Pros**: no repository change.
*   **Cons**: two chunks with the same text get the first one's page; pinning, BM25 and evidence need positions.

--------------------------------------------------------------------------------

### Non-Functional Requirements

*   **Latency.** Report-only in Block C with no reject rule (budget 174.48 s printed for information; S2, amendment e,
    decision 2026-12-01; latency optimisation and CG6 move to Block D). Pinned pages add prompt tokens (CX1); BM25 and
    bge add harness CPU time (CX4, CX5: time bge on the 406 chunks before its run); the 32k model evicts the 16k model
    on the cluster (`OLLAMA_MAX_LOADED_MODELS=1`), so a full-paper run warms up its model before timing.
*   **GPU memory.** The 32k extraction and judge models load only after a free-memory check on the shared 40 GB slice
    (gpt-oss at 16k used 14.5 GB).
*   **Privacy.** Only the Sonnet confirmation sends text off the machine, after the owner approves it.
*   **Rollout.** A candidate's setting defaults off until a keep; the pipeline's default stays the reference.

--------------------------------------------------------------------------------

### Detailed Implementation Plan

Steps run in this order. Each step ends with `make test` and ruff clean, and each run ends with its
`experiments_2b.md` row and a `docs/STATUS.md` update. **[owner]** marks the parts the owner writes by hand: the agent
names the file and line, the owner edits, the agent reviews and adds the tests. The owner writes two parts: the CF
evidence prompt (Step 3) and the CX3 questions (Step 8). There is no code tour; the agent explains in a few lines only
at the learning points named in Steps 2b, 3, 4, 5 and 8 (owner decision 2026-11-30). The golden transcript
(`tests/fixtures/golden_run.json`) is regenerated, as a reviewed step, in any step that changes the fake run. Each
step lists the tests it creates and what they check; "the tests of each changed module" means the existing test file
of every module the step modifies. `eval/README.md` and `docs/architecture.md` get an entry for each new command and
file in the step that adds it.

#### Step 1: Design and doc amendments

Done in `8440325`; the review commit that applies the owner's ten review decisions completes it.

#### Steps 2a and 2b: Scaffolding (C1, C2)

2a (`src`) and 2b (`eval`) are reviewed separately and land as one commit, because the adapter uses the code 2a
replaces.

**2a, in `src`:**

*   First, capture two fixtures from the v1 code, from the eval fixture run
    `tests/fixtures/eval/runs/complete/retrieval.json`: `tests/fixtures/v1_extraction_prompt.txt` (the v1 user prompt
    of its first paper, title "T", research question "RQ") and `tests/fixtures/v1_context.json` (the v1 per-field chunk
    lists of each of its papers).
*   `src/pipeline/retrieval/__init__.py`, `context.py` (Create): `build_context` and `BuiltContext` (v1 layout only;
    C1's drop and tie rules), `RETRIEVAL_TOP_K`.
*   `src/pipeline/retrieval/queries.py` (Create): the five keyword queries. `src/pipeline/retrieval/embedding.py`
    (Create): `embed_texts`, moved. Both come from `src/pipeline/ingestion/retrieval.py` (Delete).
*   `src/pipeline/ingestion/node.py` (Modify): embed through `embedding.py`; `context_blocks` in both places, in place
    of `retrieved_chunks_by_field`.
*   `src/llm/prompts/extraction.py` (Modify): the block `TypedDict`; `build_messages(research_question, title, blocks,
    mode)`, used by the node and the adapter; output identical to v1.
*   `src/pipeline/extraction/node.py` (Modify): read `context_blocks`; messages from `build_messages`.
*   `src/db/repository.py`, `src/db/memory_repository.py`, `src/db/records.py` (Modify): `StoredChunk`,
    `list_chunks`, `rank_chunks`; `search_chunks` deleted.
*   Tests: `tests/unit/test_context_builder.py` (Create: layout, order, duplicates across fields kept, text drop within
    a field and rank after it, tie by ordinal, render equal to `v1_extraction_prompt.txt`); the tests of each changed
    module, with `tests/e2e/test_fake_pipeline.py` and `tests/integration/test_duplicate_doi.py`; golden transcript
    regenerated: the retrieval key and its contents change, nothing else.

**2b, in `eval`:**

*   `eval/harness/adapters/__init__.py`, `phase1.py` (Modify): `retrieve(paper_key, pages) -> Retrieval` (blocks,
    ranking, mode, from `BuiltContext`); `extract(paper, blocks, topic)`; `messages(paper, blocks, topic)` through
    `build_messages`; `phase1-k2` and `phase1-k3` keep blocks of rank ≤ k; the adapter converts the `src` block dicts
    to the harness `ContextBlock`.
*   `eval/harness/records.py` (Modify): `ContextBlock`, `PaperContext`, `Retrieval`; `RunProvenance.context_settings`
    (optional); `context_length` optional; status `retrieval_only`.
*   `eval/harness/tokens.py` (Create): `tokenizer_prompt_tokens` and the tokenizer id, moved from
    `truncation_check.py`; the tokenizer is loaded once per process.
*   `eval/harness/run.py` (Modify): after the timed calls, build `PaperContext` (blocks, mode and version from
    `retrieve`, tokens from `messages`, prompt characters); write `context.json`; `--retrieval-only` (no model check,
    search, screening or extraction; no `timings.json`; no scoring).
*   `eval/harness/context.py` (Create; imports only `records` and `text`): load `context.json`, `prompt_hit`.
    `eval/harness/context_tools.py` (Create; uses the adapter): the backfill and the `compare` command (C1).
*   `eval/harness/text.py` (Modify): delete `rebuild_context`.
*   `eval/harness/scoring.py` (Modify): the `context` section (`prompt_recall`, prompt tokens per paper), omitted for
    runs without `context.json`.
*   `eval/harness/judge.py`, `eval/harness/calibration.py` (Modify): chunks from `context.json`; the calibration builder
    works on blocks and orders them by block id.
*   `eval/harness/truncation_check.py` (Modify): `retrieve` and `messages` with blocks; the counter from `tokens.py`.
*   `eval/harness/compare.py` (Modify): amendments a to i as in C2 (the table is the specification); `--target` is not
    required when `--fix` is set.
*   `eval/reference.json` (Modify): `keep_threshold: 2`. `Makefile` (Modify): `FIX`, `RETRIEVAL_ONLY`; `--target` only
    when `TARGET` is set.
*   Tests: `tests/unit/eval/test_context.py` (Create: `prompt_hit`; backfill of the fixture run equal to
    `v1_context.json`); `test_compare.py` (Modify: one test per amendment); the tests of each changed module, with
    `test_truncation_check.py` and `test_run_dry.py` (output files, retrieval-only); the token counter stubbed. Fixture
    `tests/fixtures/eval/runs/complete/context.json` (Create).
*   **Exit:** backfill the reference, `phase1-k2` and `phase1-k3`; CG1's four checks pass; experiments row `CS`
    (scaffolding), "fix, no metric".
*   **Learning point:** what the extraction model sees: the blocks, their order, and how `context.json`,
    `prompt_recall` and the judge read the same record.

#### Step 3: Evidence fix (CF)

*   `src/pipeline/extraction/schemas.py` (Modify, first): the per-field answer (`status`, `value`, `block_id`, `quote`;
    `block_id` and `quote` `null` for `not_found`).
*   **[owner]** `src/llm/prompts/extraction.py`: `SYSTEM_PROMPT` and the field template `v2` (ask for a block id and a
    quote per field; the JSON example matches the schema). Agent: the `[B17 p.2]` rendering.
*   `src/pipeline/extraction/evidence.py` (Create): `has_evidence` (C5).
*   `src/pipeline/extraction/node.py` (Modify): the `evidence` entry per field beside `rag_extraction` (C5).
*   `eval/harness/adapters/phase1.py`, `eval/harness/records.py` (Modify): status from the model; `FieldRecord` gains
    optional `block_id`, `quote` and `evidence`; `v1_status` deleted.
*   `eval/harness/scoring.py` (Modify): the evidence share (CG5), "not measured" for v1 runs.
*   `src/ui/app.py` (Modify): show each field's value and page.
*   Tests: schema; id rendering; `has_evidence` (verbatim, ellipsis, line-break hyphen, whitespace, span into the next
    sent block, unknown id, missing quote); the node's `evidence` entry; `tests/fakes.py` (the canned answer cites
    `B1`); `test_prompts.py`, `tests/integration/test_restart.py` (version `v2`); the `v1_status` tests deleted; golden
    transcript regenerated.
*   Run, judge, `eval-compare FIX=1`, row `CF`. On a second rejection, follow C5.
*   **Learning point:** evidence and `not_found`: what a cited block and quote prove, and what the model's own status
    replaces.
*   **Learning point:** deciding a change: how the first `eval-compare` block is read (wins, losses, guards, gates,
    verdict).

#### Step 4: Oracle (CD1)

*   `docs/decisions.md`: reading rule row first.
*   `eval/harness/adapters/oracle.py` (Create): C3's swap rules. `eval/harness/adapters/__init__.py` (Modify): register
    it.
*   Tests: `tests/unit/eval/test_oracle_adapter.py` (Create: swap only when missing; a two-chunk quote gives 6 blocks;
    a section with fewer than 5 blocks gets the chunk added; a page-crossing quote is not swapped; nothing else
    changes); `test_phase1_adapter.py` (Modify: the adapter list).
*   Cluster run, judge, row `CD1`.
*   **Learning point:** chunk size, and faithfulness against correctness, from the oracle result.

#### Step 5: Full paper where it fits (CD2)

*   `eval/ollama/Modelfile.qwen-ctx32k`, `eval/ollama/Modelfile.gpt-oss-20b-ctx32k` (Create);
    `eval/ollama/models.txt` (Modify): the two 32k models with pinned base digests.
*   `eval/README.md` (Modify): the free-GPU-memory check (`nvidia-smi --query-gpu=memory.free` in the pod) and the
    free memory each model needs.
*   `src/llm/settings.py` (Modify): `context_full_paper` (off), `full_paper_max_tokens` (28,000).
*   `src/pipeline/retrieval/context.py` (Modify): full mode and the fit estimate (C3).
*   `src/llm/prompts/extraction.py` (Modify): the full-paper template `v2-full` (agent; derived from the owner's v2).
    Each paper's `context.json` entry records `v2` or `v2-full` by its mode; the provenance records both, under
    `prompt_versions["extraction"]` and `prompt_versions["extraction_full"]`.
*   `eval/harness/judge_clients.py` (Modify): `gpt-oss-20b-ctx32k` in `CLUSTER_JUDGES`; `gpt-oss:20b-ctx32k` in
    `REASONING_EFFORT` (`low`).
*   `eval/harness/judge.py` (Modify): `--no-select` on calibration (records the attempt, leaves `eval/judge.json`
    unchanged). `--judge <id>` when judging a run: it needs a passed attempt record for that judge and the current
    prompt (`eval/calibration/calibration_v1/<id>/<sha>.json`) and checks the identity against it. `--correctness-only`
    (the fallback in the risk table).
*   `eval/harness/scoring.py`, `eval/harness/compare.py` (Modify): read a given judge's verdicts in place of the
    selected judge's; `ONLY_MODE=full` limits the extraction metrics to papers whose candidate mode is `full`
    (screening metrics and gates unchanged).
*   `eval/harness/run.py` (Modify): one warm-up call of the extraction model after screening and before the first timed
    retrieval, so a model swap is not timed.
*   `Makefile` (Modify): `JUDGE` on `eval-judge`, `eval-score` and `eval-compare`; `NO_SELECT` on `eval-calibrate`;
    `ONLY_MODE` on `eval-compare`.
*   `eval/gold_build/includes_text.py` (Create): freeze the page text of every screening-set gold include whose PDF
    downloads (`freeze_paper`; no LLM); print the share that fits, re-applying the `chars / 3 ≤ full_paper_max_tokens`
    rule from settings; write `unseen.json` (C7).
*   Tests: fit estimate and mode; template; `--no-select` leaves `judge.json` unchanged; `--judge` refuses a judge
    without a passed record and reads `judgments/<id>/`; `--correctness-only`; the warm-up call; `ONLY_MODE`; the
    `unseen.json` pick rule.
*   Reading rule row. Calibrate the 32k judge with `NO_SELECT=1`. Cluster run. Judge the run, and re-judge the
    reference, with `JUDGE=gpt-oss-20b-ctx32k`. Compare with `JUDGE=gpt-oss-20b-ctx32k ONLY_MODE=full`. Row `CD2`.
*   **Learning point:** full paper against retrieval (RAG), from the full-paper result.

#### Step 6: Placebo (CD3)

*   Reading rule row. `eval/harness/adapters/placebo.py` (Create) and its test; register it (`__init__.py`,
    `test_phase1_adapter.py`).
*   Run, judge, and `eval-compare CAND=<id> FIX=1` for the wins and losses (its verdict is not used). Row `CD3`.
*   If movement ≥ 2, set `keep_threshold` in `eval/reference.json` to movement + 1. If any guard's |wins − losses| is 2
    or more, add the tripwire row to `docs/decisions.md` before the first experiment.

#### Step 7: Choose the queue

*   `docs/experiments_2b.md`: the candidates the reading rules choose, with the reasons (the owner picks if CD1 limits
    the retrieval candidates to two); `docs/STATUS.md`.

#### Step 8: Candidates CX1 to CX6 (only the chosen ones), in order

For each chosen candidate:

1.  Add its setting to `src/llm/settings.py` (default off), its code, and unit tests.
2.  For CX1 to CX5, make a retrieval-only run and run `python -m eval.harness.context_tools compare` against the
    current reference. If the screen rejects the candidate (C4), delete its code and write its row; go to the next.
3.  Otherwise, make a cluster run, judge it, run `eval-compare`, and write the row.
4.  On `keep`, flip the default and update `eval/reference.json` in the same commit.

*   CX1: `src/pipeline/retrieval/context.py` (the `front` section first, excluded from the field sections);
    `src/llm/prompts/extraction.py` (the limitations-only rule allows the front section; field template `v3`).
*   CX2: `context.py` (a chunk stays only in the first section that ranks it; each section is refilled to 5 blocks).
*   CX3: **[owner]** `src/pipeline/retrieval/queries.py`, the `FIELD_QUESTIONS` mapping (five questions, committed
    before the screen). Agent: the setting and a test that each scored field has one question.
*   CX4: `src/pipeline/retrieval/lexical.py` (Create: tokenization, BM25, RRF as in C4); `requirements.txt`
    (`rank_bm25`, pinned).
*   CX5: `src/pipeline/retrieval/embedding.py` (Modify: `embed_queries` with the prefix from the model name); no other
    code change. Time bge on the 406 chunks first.
*   **Learning point** (CX5): embeddings: what the 256- and 512-token limits and the query prefix do.
*   CX6: only if CD2 qualified it. First make the 32k judge the selected judge: `make eval-calibrate
    JUDGE=gpt-oss-20b-ctx32k SET=calibration_v1` (cached verdicts, no new call; it writes `eval/judge.json`), then the
    same with `REPEAT=1` (30 calls; it records the repeat difference that amendment c and C6 use), then `make
    eval-judge` on the current reference and on the frozen baseline. Then make the CX6 run and compare it with
    `TARGET=correctness`.

#### Step 9: Evidence enforcement (CX7, offline)

*   `src/llm/settings.py` (Modify): `evidence_enforcement` (off). `src/pipeline/extraction/node.py` (Modify): when on,
    a `found` answer without evidence becomes `not_found`; the model's answer stays in `rag_extraction_raw`.
*   `eval/harness/enforce.py` (Create): the derived run and the per-paper dropped counts (C6).
*   Tests: the node's drop and raw copy; the derived run's files and filtered judgments; the counts.
*   `python -m eval.harness.enforce <reference>`; `eval-compare CAND=<reference>-enforced FIX=1`; row `CX7`. On a keep,
    flip the default and point `eval/reference.json` at the derived run in the same commit.

#### Step 10: Block end

*   Loop 2 trigger check (C8) in the report.
*   Unseen papers: `eval/harness/run.py` (`--papers unseen`, status `unseen`), `eval/harness/records.py` (the status),
    `eval/harness/judge.py` (correctness only for gold papers in the run), `eval/harness/scoring.py` (an unseen run
    needs no screening or timings), `Makefile` (`PAPERS`); tests; run and judge.
*   Sonnet: `eval/harness/confirm.py` (Create: prompt, response schema, agreement; reuses
    `eval/gold_build/claude_cli.py`), `Makefile` (`eval-confirm RUN=<id>`); tests with a stubbed CLI; after owner
    approval, run on the frozen baseline and the final reference.
*   Clean-up (C9): also unregister the oracle and placebo adapters (`__init__.py`, `test_phase1_adapter.py`).
*   `eval/reports/2b_block_c.md` (Create), `docs/findings.md`, `docs/notes/phase2b_explanations.md`, drift check in
    `docs/reviews/`, `docs/STATUS.md`, plan checkboxes.

### Verification Plan

*   **Unit tests:** `make test`; the tests listed per step.
*   **Lint:** `ruff check src tests eval`, `ruff format --check src tests eval`.
*   **Integration:** `make integration` for `list_chunks` and `rank_chunks`.
*   **Scaffolding exit (CG1):** `prompt_recall` = 10/29 on the reference; re-score diff limited to the new section;
    0 judge calls on the reference; a retrieval-only run gives the reference's blocks on 6/6 papers.
*   **Cluster:** each run has status `complete` (no infrastructure error); each compared run has its `eval-compare`
    block in its row; latency is reported against 174.48 s for information (CG6 moved to Block D, decision 2026-12-01).
*   **Block goals:** CG2 to CG5 and CG7 checked in `eval/reports/2b_block_c.md` (CG6 moved to Block D).

### Open Questions

None. The owner answered the review's ten decisions on 2026-11-30; they are recorded in `docs/decisions.md`.

--------------------------------------------------------------------------------

## Part 3 Addendum — Block C Extraction Redesign (2026-12-02)

*   **Status:** Reviewed 2026-12-02 ([consolidated review report](../reviews/2b_block_c_redesign_consolidated_review_report.md)); all 6 owner review decisions and agent fixes (`B1`–`B8`, `M1`–`M10`, `N1`–`N7`) applied
*   **Predecessors:** [Redesign concepts brief](../reviews/2b_block_c_redesign_concepts_brief.md), owner decisions `1a`–`7a` and review decisions `R1`–`R6` (2026-12-02) in [decisions.md](../decisions.md), diagnostics `CF`–`D-D` in [experiments_2b.md](../experiments_2b.md), offline check (`eval/gold_build/check_sections_tokens.py`)

This addendum amends Part 3 after `CD1` and `D-A`–`D-D` showed that `qwen2.5-coder:7b` hits a synthesis ceiling (`2–3/29` complete even with oracle chunks) while `qwen3.6:27b` full-paper thinking (`D-D`) reaches `15/15` correct and `7/15` complete on the 3 full papers shared with `D-C` (`15/19` correct across all 4 fitting papers) at `125.9 s/paper` (~95% thinking decode, only +3 s from full-paper prefill) and loses `5/10` fields on the 2 oversized fallback papers.

**Unchanged from Part 3:** [S1–S3](#part-1--shared-rules-all-blocks) (with S1 amendment i extended above), completed Steps 1–4 (`CS`, `CF`, `CD1`), offline evidence enforcement (`C6` / `CX7`), unseen-paper and Sonnet checks (`C7`), Loop 2 trigger (`C8`), and block-end clean-up (`C9`).
**Replaced:** original Steps 5–8 (`CD2` on 7B, `CD3` on 7B, `CX1–CX6` cluster queue on 7B, and the 2026-11-30 cut of section-aware PDF parsing).

### CR1. Section-Aware Ingestion (`CHUNKER_VERSION="v2"`, Migration `0003`)

*   **PDF parser (`src/pipeline/ingestion/pdf.py`):** add `StructuredLine` / `StructuredPage` and `extract_structured_pages(pdf_path)` using PyMuPDF `doc.get_toc()` + `page.get_text("dict")`. Pinned thresholds: body font size = mode weighted by char count; exact normalized ToC match (or stripped leading section-number match) on the target page; font heading when `max_size >= body_size + 0.8` (`len <= 100`, `<= 12` words, no trailing `.` / `,`); bold canonical-heading match when `bold >= 60%`, `max_size >= body_size - 0.1`, `<= 8` words; filter numeric/citation-year lines and page-1 title/affiliation blocks before `Abstract`. Track `seen_references` once `References`/`Bibliography` appears: subsequent headings default to `appendix` except `limitations` / `threats to validity` / `ethics` / `broader impact` / `conclusion` (kept as `limitations`/`body`).
*   **Chunker (`src/pipeline/ingestion/chunking.py`):** bump `CHUNKER_VERSION = "v2"`. `PageChunk` gains optional `section_title: str | None = None` and `section_role: SectionRole | None = None` (`front_matter | body | limitations | references | acknowledgements | appendix`). `chunk_structured_pages(structured_pages)` builds each page's canonical text once with `"\n"` line terminators preserved on every slice (so `"".join(page_chunks) == page_text` and `joined_runs` / `quote_on_page` / `has_evidence` hold identically without `squash`), slicing at `CHUNK_SIZE = 1200` and splitting mid-page only on a **`section_role` change** (keeping the heading line as line 1 of the new chunk so consecutive same-role headings never create tiny stub chunks). Keep `chunk_pages(pages)` as fixed-window 1,200-char slicing with optional text-heuristic metadata tagging only.
*   **Production ingestion & storage (`src/pipeline/ingestion/node.py`, `src/db/models.py`, `records.py`, `repository.py`, `memory_repository.py`, `src/db/migrations/versions/0003_chunk_sections.py`):**
    *   Migration `0003` (`revision = "0003"`, `down_revision = "0002"`, shifting Block B's tables to `0004`): add two nullable `sa.Text()` columns `section_title` and `section_role` to `chunks` (no `CheckConstraint`, reversible `downgrade()`).
    *   `NewChunk` and `StoredChunk` default `section_title = None`, `section_role = None`. Update `chunk_pdf` (`ingestion/node.py`) to call `extract_structured_pages(path)` → `chunk_structured_pages(...)` → `NewChunk(..., section_title, section_role)` (preserving `RuntimeError` / blank-PDF handling). Never discard `references` or `appendix` chunks at ingest.
    *   Update `replace_chunks`, `list_chunks`, and `rank_chunks(..., exclude_roles: Sequence[str] = ())` in both repositories; in `PostgresRepository.rank_chunks`, filter with `or_(Chunk.section_role.is_(None), Chunk.section_role.notin_(exclude_roles))` so `NULL`-role chunks are never dropped in SQL.
*   **Eval alignment (`eval/harness/adapters/__init__.py`, `phase1.py`, `oracle.py`, `full_paper.py`, `run.py`, `truncation_check.py`, `eval/gold_build/includes_text.py`):**
    *   Add `*, pdf_path: Path | None = None` to `Adapter.retrieve` and all subclass overrides (`_TopKAdapter`, `OracleAdapter`, `FullPaperThinkAdapter`) plus `test_oracle_adapter.py` monkeypatches. Add `verified_pdf(data_root, paper)` in `run.py` (raises `ValueError` on SHA-256 mismatch, returns `None` if absent) and forward it in `run.py` (`_retrieve_gold_papers`, `_extract_gold_papers`, and `--papers unseen`) and `truncation_check.py`.
    *   **S1 isolation gate (B3):** `Phase1Adapter.retrieve` runs `extract_structured_pages(pdf_path)` + `chunk_structured_pages` only when `context_full_body` or `retrieval_exclude_references` is active (else `chunk_pages(pages)`), keeping `CS`/`CF` `RETRIEVAL_ONLY=1` block reproduction 6/6 identical until `CX-M+FB` is kept.
    *   **Screening-set fit & unseen PDFs (`python -m eval.gold_build.includes_text`, standalone):** downloads/freezes screening-set gold includes using CR1+CR2's 3-tier builder, saves PDFs to `EVAL_DATA_DIR/pdfs/<paper_key>.pdf` alongside `pages/`, reports the real-world Tier 1/2/3 split, and writes `unseen.json` with `pdf_sha256` so Step R5 `--papers unseen` tests PyMuPDF `v2` parsing.
    *   Refactor `eval/gold_build/check_sections_tokens.py` onto `src`'s parser/chunker/tier builder (`27_500` / `3.2`), verifying `29/29` quotes strictly via `prompt_hit` (no `squash`) and exiting non-zero if any gold paper hits Tier 3.

### CR2. Subtractive 3-Tier 32k Context Builder & Pipeline Plumbing

*   **Settings (`src/llm/settings.py`):** add `context_full_body: bool = False`, `full_body_max_tokens: int = 27_500`, `full_body_chars_per_token: float = 3.2`, `retrieval_exclude_references: bool = False`, `extraction_prompt_version: Literal["v2", "v3"] = "v2"`, `extraction_reasoning_effort: Literal["none", "low", "medium", "high"] | None = None`, `extraction_thinking: bool | None = None` (passes `extra_body={"think": False}` if Ollama ignores `reasoning_effort="none"` on boolean-thinking models like `qwen3.6`), and `extraction_max_tokens: int | None = Field(default=None, gt=0)`. All default off/`None` until kept; `context_settings()` emits only non-default active keys (returning `{}` at defaults so provenance tests stay green). When `context_full_body` is true, run-start `check_context_lengths` requires `num_ctx >= 32768` for `extraction_model`.
*   **3-tier subtractive selection (`src/pipeline/retrieval/context.py`):** when `context_full_body` is true, read all chunks via `repository.list_chunks(paper_id)`:
    1.  **Tier 1 (`no_refs`):** drop `references` and `acknowledgements` (retaining `appendix` / post-references sections, e.g., `W4405090304` p.10 `Experimental Setup`). Use if `chars / full_body_chars_per_token <= full_body_max_tokens` (leaving room for ~1.5–2k prompt overhead + response/judge tokens within `32,512`).
    2.  **Tier 2 (`body_only`):** also drop `appendix`, always retaining `limitations` (`W4414975314`: `42.8k → 10.0k`). Use if `chars / full_body_chars_per_token <= full_body_max_tokens`.
    3.  **Tier 3 (`fields` fallback):** if Tier 2 still exceeds budget, fall back to `fields` retrieval (CR5).
    `BuiltContext` carries `mode` (`"full"` for Tiers 1–2, `"fields"` for Tier 3) and `tier: Literal["no_refs", "body_only", "fields"]`, propagated to optional `tier` on `Retrieval` and `PaperContext` (`eval/harness/records.py`) so `context.json` records it. `PromptTruncatedError` (`A1`) remains the backstop.
*   **Rendering (`src/llm/prompts/extraction.py`):** add `NotRequired[str | None]` fields `section_title` and `section_role` to `ContextBlock` TypedDict (optional on `eval/harness/records.py:ContextBlock`). `format_block` renders `[Bn p.k | <section_title>]` **only in `full` mode** when `block.get("section_title")` is non-empty (eliminating `fields`-mode judge asymmetry and preserving `[Bn p.k]` in `fields` mode). Promote `FULL_USER_PROMPT_TEMPLATE` (`v2-full`) into `src/llm/prompts/extraction.py`, updating its block-header description to `[block_id page | section]` while stating `block_id` stays strictly `"Bn"`. Emit `prompt_versions["extraction_full"]` in `Phase1Adapter.provenance()` only when `context_full_body` is true.
*   **Graph plumbing (`src/pipeline/ingestion/node.py`, `src/pipeline/extraction/node.py`):** `document_processing_node` stores `context_mode = built.mode` beside `context_blocks` on both paper dicts; `extraction_node` reads `mode = paper.get("context_mode") or paper_info.get("context_mode") or "fields"`; `extract_from_retrieved_chunks` forwards `reasoning_effort`, `max_tokens`, and `extra_body={"think": ...}` only when configured (wiring both production and `Phase1Adapter.extract`; `FakeLLM` accepts `**kwargs`).

### CR3. Offline Retrieval Screen for Tier-3 Oversized Fallback & Phase 3 Chat (Runs Before Cluster Experiments)

Because `6/6` gold papers fit Tiers 1–2 at 32k, Tier-3 fallback rarely fires on the gold set, while genuinely >32k papers and Phase 3 Library QA depend on strong RAG. Run offline before Step R4 so Tier-3 settings never drift from `eval/reference.json` (ratified offline acceptance rule: `RETRIEVAL_ONLY=1` `prompt_recall` `net >= +2` from `>= 2` papers, sequential stacking against the previous offline winner, CPU time `<= 3 s/paper`):

1.  **CR-R1 (`RETRIEVAL_EXCLUDE_REFERENCES=true`):** exclude `references` and `acknowledgements` in `rank_chunks` — shipped on by default for Tier-3 fallback and Phase 3 Library QA once verified offline.
2.  **CR-R2 (`CONTEXT_PIN_PAGES=2` + `CONTEXT_DEDUP=true`) and CR-R3 (`RETRIEVAL_MODE=hybrid` / `FIELD_QUERY_STYLE=questions`):** **gated on `includes_text.py` showing `>= 15%` Tier-3 rate** across screening-set gold includes (otherwise deferred to Phase 3 Library QA). If triggered: screen `CONTEXT_PIN_PAGES=2` (pages 1–2 into `"front"` section, wiring `"front"` rendering into `extraction.py:152–156` and relaxing `fields`-mode limitations rule), `CONTEXT_DEDUP=true` (backfill to 5), `BM25Okapi` + RRF (`k=60`, `rank-bm25` pinned in `requirements.txt` only while kept), and `[owner]` `FIELD_QUESTIONS` one at a time sequentially.
3.  **Deferred to Block D:** `CR-R4` (`BAAI/bge-small-en-v1.5`) moves to Block D (decision `1a`; keeps single production embedding model and `eval/reference.json` provenance aligned).

### CR4. 32k Judge Calibration & Fast Thinking-OFF / MoE Diagnostics (Eval-Only)

Diagnostics never move `eval/reference.json`; each has a pre-registered reading rule in `docs/decisions.md` and a 180 s/paper time guard.

1.  **32k Judge (`gpt-oss:20b-ctx32k`) & tool plumbing:** check free GPU memory (`nvidia-smi` / `ollama ps`), create `eval/ollama/Modelfile.gpt-oss-20b-ctx32k` and pin it (plus `qwen3.6:27b-ctx32k` and chosen MoE, noting `WHERE=cluster` for 27B/35B models) in `eval/ollama/models.txt`, add `gpt-oss-20b-ctx32k` to `CLUSTER_JUDGES` and `REASONING_EFFORT` (`low`) in `eval/harness/judge_clients.py`. Wire `--judge` / `judge_id` and `--no-select` across `eval/harness/judge.py` (validating `eval/calibration/calibration_v1/<id>/<faithfulness_prompt_sha>.json` + `identity`, preserving legacy `eval/judge.json` `prompt_sha` lookup), `scoring.py`, `score.py`, `compare.py` (also enabling `--target complete` for S1 amendment i), and `Makefile`. Calibrate `gpt-oss:20b-ctx32k` on `calibration_v1` with `NO_SELECT=1` (30 calls, S3 gate).
2.  **Candidate models (judge family rule preserved — all `qwen`) & zero-thinking smoke check:** check available fast Qwen Mixture-of-Experts (MoE) tag on cluster Ollama `0.40.14` (e.g., `qwen3:30b-a3b` or `qwen3.5/3.6` 35B-A3B), create `-ctx32k` Modelfile, verify 100% GPU via `ollama ps` (backlog #44), and run a **1-call zero-thinking smoke check** confirming `reasoning_tokens == 0` / no `<think>` output on `qwen3.6:27b-ctx32k` and the MoE (using `EXTRACTION_THINKING=false` if Ollama ignores `reasoning_effort="none"`).
3.  **Correctness-first diagnostic runs** on identical 3-tier subtractive full-body context (`CONTEXT_FULL_BODY=true`, `v2-full`, screened `--correctness-only` first; run 32k faithfulness only on the top 1–2 Pareto candidates balancing quality and speed):
    *   **D-E:** `qwen3.6:27b-ctx32k`, thinking OFF.
    *   **D-F1:** Fast Qwen MoE (`-ctx32k`), thinking OFF.
    *   **D-F2:** Fast Qwen MoE (`-ctx32k`), lightly capped thinking ON (`EXTRACTION_MAX_TOKENS=3072`).
    *   *(Optional **D-G**: `qwen3:14b-ctx32k`, thinking OFF, only if D-E and D-F fail quality, ~15–30 s/paper target speed, or GPU fit.)*

### CR5. S1 Experiments, Non-Destructive Placebo (`CD3`), & Fuller Prompt `v3`

Before `CX-M+FB`, promote `gpt-oss:20b-ctx32k` to `eval/judge.json` (`REPEAT=1` to record `repeat_diff`) and re-judge the current reference (`CF`); re-judge the frozen baseline once `CX-M+FB` is kept. All S1 guards (`screening_include`, `screening_exclude`, `prompt_recall`, `extraction_found`, `faithfulness`, `correctness` when not target) remain active on every S1 comparison; each `keep` updates `eval/reference.json` and `src/llm/settings.py` defaults in the same commit:

| Order | ID | Change | Target & Guards | Notes |
| --- | --- | --- | --- | --- |
| 1 | **CX-M+FB** | Paired promotion of CR4 winner: `EXTRACTION_MODEL` (+ thinking setting) + `CONTEXT_FULL_BODY=true` (3-tier subtractive 32k + `[Bn p.k \| Section]`, `v2-full`) | Target: `correctness`; all S1 guards active (key: `faithfulness`, `extraction_found`, `prompt_recall`) | Documented two-setting S1 exception (exact precedent of original `CX6`; avoids deadlocked/abstained standalone model swap on `10/29` `fields` mode); expects `prompt_recall` `29/29` |
| 2 | **CD3** *(diagnostic)* | Non-destructive `full`-mode placebo: relabel block IDs `[B1]` → `[P1]` and change separator line while preserving exact reading order and chunks | Diagnostic, not compared (`eval-compare FIX=1`) | Runs **before `CX-P3`** on the `CX-M+FB` reference so `keep_threshold` (movement ≥ 2) and guard tripwire (`\|W−L\| ≥ 2`) remain active for `CX-P3` |
| 3 | **CX-P3** | Fuller-answer prompt `v3` (`EXTRACTION_PROMPT_VERSION=v3`, `v3` / `v3-full`) | Target: **`complete`** (`yes` only); all S1 guards active (key: `correctness`, `faithfulness`, `extraction_found`) | Agent drafts domain-generic `v3` prompt for owner review before running; updates `extraction.py:33`, `extraction.py:36`, AND `schemas.py:30` (`ExtractedField.value` description) to synthesize 1–3 sentence multi-aspect answers grounded across all blocks (excluding prior-work gaps under `limitations`) while `has_evidence` verifies the primary verbatim `block_id` + `quote` anchor. Strict S3 on `faithfulness`: if `supported + quote_not_in_context` causes a reject, inspect and revise prompt `v3` once |
| 4 | **CX-PF** *(conditional)* | 1 call per scored field (5 calls/paper, stable paper prefix first; `paper_type`, `relevance_to_research_question`, `confidence` bundled in call 1 or a 6th call) | Target: **`complete`**; all S1 guards active | **Triggered only if** `CX-P3` leaves `complete < 10/29` or shows `≥ 2` cross-field synthesis misses |

### CR6. Block C Closing Checks

On the final redesigned reference: `CX7` offline evidence enforcement (`C6`), `C8` Loop 2 check, `C7` 5-paper unseen faithfulness run (`PAPERS=unseen` using saved PDFs via `verified_pdf`, reporting Tier 1/2/3 split, `found`, `evidence`, `faithfulness`, extraction time), owner-approved Claude Sonnet CLI confirmation (`C7`, `>= 80%`), `C9` clean-up (delete `eval/harness/adapters/oracle.py`, `full_paper.py`, `placebo.py`, unused settings, conditional `rank-bm25` if unused, and update `test_oracle_adapter.py` / `test_phase1_adapter.py`), `eval/reports/2b_block_c.md`, drift check, and explanation notes.

### Redesign Risks & Mitigations

| Risk | Effect | Mitigation |
| --- | --- | --- |
| Heading heuristic misclassifies a body section as `references` or `appendix` | Valid facts stripped in Tiers 1–2 | Exact ToC + font prominence + `seen_references` guard; Tier 1 keeps appendices unless over budget; `limitations`/`ethics`/`conclusion` retained; strict `29/29` `prompt_hit` check + unit tests |
| `gpt-oss:20b-ctx32k` fails `calibration_v1` or hits short-context caveat (`Part 3:1457`) | Faithfulness guard blocked or unverified on long prompts | Check VRAM first; if calibration fails, **stop and consult owner** (S3 Groq / Claude CLI fallback — never use natively-16k `phi4:14b` at 32k or an uncalibrated judge); Sonnet confirmation (`C7`) is the long-context backstop |
| Dense unseen paper near `27,500` est. overflows 32k extractor or judge (`JUDGE_MAX_TOKENS=2048`) | `PromptTruncatedError` on unseen paper | `chars / 3.2 <= 27_500` leaves headroom; `PromptTruncatedError` guard catches any overflow cleanly and records it rather than silently truncating |
| `v3` fuller answers trigger `supported + quote_not_in_context` flips in `CX-P3` | `faithfulness` guard rejects `CX-P3` | Strict S3 enforced (no override); inspect flips and allow 1 prompt revision |

### Detailed Implementation Plan (Redesign Steps R1–R6)

Each step ends with `make test`, `ruff check src tests eval`, `ruff format --check src tests eval`, and `docs/STATUS.md` + `docs/experiments_2b.md` updates. No code tour; explain only at marked learning points.

*   **Step R1 — Section-aware ingestion (`v2`), migration `0003`, & 3-tier builder:** implement CR1 + CR2 (`pdf.py`, `chunking.py`, `models.py`, `records.py`, `repository.py`, `memory_repository.py`, `0003_chunk_sections.py`, `ingestion/node.py`, `extraction/node.py`, `settings.py`, `context.py`, `extraction.py`, `adapters/__init__.py`, `phase1.py`, `oracle.py`, `full_paper.py`, `run.py`, `truncation_check.py`), refactor `check_sections_tokens.py` onto `src` (`29/29` strict `prompt_hit`, `6/6` Tier 1–2), and build `includes_text.py` (Tier 1/2/3 fit report + saved PDFs + `unseen.json`). Update `test_phase1_adapter.py:133`, `test_run_dry.py:202`, `test_oracle_adapter.py:430` (and 5 monkeypatches), and regenerate `tests/fixtures/golden_run.json` for `v2` metadata while keeping `CS`/`CF` `RETRIEVAL_ONLY=1` reproduction 6/6 green via the B3 gate.
    *   *Tests:* ToC/font/fallback headings (`seen_references`, late `Limitations`/`Conclusion`, citation-year non-match, `section_role`-only mid-page split, `joined_runs` + `quote_on_page` across chunk boundaries), `0003` integration migration + Postgres `NULL` `exclude_roles` test, 3-tier budget selection, `context_mode` + thinking plumbing, `verified_pdf` hash check.
    *   *Learning point:* why 3-tier subtractive context beats unconditional appendix stripping (`W4405090304` p.10) and raw `chars/3` (`W7127576860` tables).
*   **Step R2 — Offline retrieval screen (CR3):** verify `CR-R1` (`exclude_roles`) offline with `RETRIEVAL_ONLY=1`; if `includes_text.py` reports `>= 15%` Tier-3 rate, screen `CR-R2`/`CR-R3` sequentially (`[owner]` writes `FIELD_QUESTIONS` if questions are screened), keeping winners (`net >= +2`, `>= 2` papers, `<= 3 s/paper`) and deleting rejected code.
*   **Step R3 — 32k Judge calibration, `--target complete`, & fast model diagnostics (CR4):** add `gpt-oss:20b-ctx32k` + 32k extractor entries to `eval/ollama/models.txt`, wire `--judge`/`--no-select` (`judge.py`, `scoring.py`, `score.py`, `compare.py`, `Makefile`) and `--target complete` (`compare.py`), calibrate `gpt-oss:20b-ctx32k` (`NO_SELECT=1`), run zero-thinking smoke check + `ollama ps` 100%-GPU check, record pre-registered reading rules in `docs/decisions.md`, and run `D-E`, `D-F1`, `D-F2` (optional `D-G`) `--correctness-only` first then 32k faithfulness on top 1–2 candidates.
*   **Step R4 — S1 experiments & placebo (CR5):** promote `gpt-oss:20b-ctx32k` (`REPEAT=1`), re-judge `CF`, run **`CX-M+FB`** (re-judge frozen baseline on `keep`), run **`CD3` placebo** (non-destructive `[P1]` + separator) to set `keep_threshold`/tripwire, owner-review agent-drafted `v3` prompt (`extraction.py:33,36` + `schemas.py:30`), run **`CX-P3`** (`TARGET=complete`), and run conditional **`CX-PF`** only if triggered.
    *   *Learning point:* how `v3` fuller-answer synthesis moves `complete` vs `faithfulness` and `quote_not_in_context`.
*   **Step R5 — Block C closing checks (CR6):** `CX7` offline evidence enforcement, `C8` Loop 2 check, `PAPERS=unseen` 5-paper run, owner-approved Claude Sonnet confirmation (`eval/harness/confirm.py`).
*   **Step R6 — Clean-up & block report (CR6):** `C9` clean-up, `eval/reports/2b_block_c.md`, `docs/reviews/2b_block_c_drift_check.md`, `docs/notes/phase2b_explanations.md`, `docs/findings.md`, and `docs/plan_v2.md` checkboxes.

### Verification Plan (Redesign)

*   **Unit & integration:** `make test`, `make integration` (`0003_chunk_sections.py` + `rank_chunks(exclude_roles=...)` including `NULL` rows), `ruff check` + `ruff format --check`.
*   **Offline PDF check:** `python -m eval.gold_build.check_sections_tokens` passes `29/29` strict `prompt_hit` and `6/6` Tier 1–2; `python -m eval.gold_build.includes_text` reports Tier 1/2/3 split on screening-set gold includes.
*   **Cluster & S1:** every run `complete` with 100% GPU (`ollama ps`), 0 failed calls, `gpt-oss:20b-ctx32k` faithfulness guard active, owner review of flipped `correctness`/`complete` verdicts (amendment g), and `eval/reports/2b_block_c.md` checking `CG2`–`CG5` and `CG7`.

--------------------------------------------------------------------------------

## Part 4 — Block B: Paper Selection (2026-12-05)

*   **Status:** Reviewed 2026-12-05 via consolidated EGM review ([report](../reviews/2b_block_b_consolidated_review_report.md); review decisions `1a`–`4a` and all 11 Blockers, 9 Majors, and 7 Nits applied; ready for Step B1)
*   **Predecessors:** [Block B concepts brief](../reviews/2b_block_b_concepts_brief.md), owner decisions `1a`–`6a` and review decisions `1a`–`4a` (2026-12-05) in [decisions.md](../decisions.md), [Phase 2a baseline report](../../eval/reports/2a_baseline.md) (F1–F4, F9–F10), [plan section 10](../plan_v2.md#block-b--paper-selection)
*   **Reference run at start:** `eval/results/20261203T163148-phase1-8a13fd8.json` (`CX-M+FB`; screening and search are unchanged from the frozen cluster baseline `20261127T160606-phase1-e7f7169`)

Shared rules [S1–S3](#part-1--shared-rules-all-blocks) apply as amended below.

### Goals (Block B)

*   **BG1. Search judge & Block B eval scaffolding.** Judge ID `gpt-oss-20b-ctx32k` (Ollama model `gpt-oss:20b-ctx32k`) passes **≥ 80% agreement (≥ 48/60)**, **`0` format failures**, `|judge_includes - gold_includes| <= 2`, and binary `include` agreement **≥ 52/60** on the 60 gold screening papers before judging any search run; `--run-search` (`RUN_SEARCH=1`) and `--search-only` (`SEARCH_ONLY=1`) run live search; `scoring.py` and `compare.py` measure `search_precision` and apply the amended Include gate; a unit test enforces backlog #47 (`eval/reference.json` matches the last `keep` row in `experiments_2b.md`).
*   **BG2. Persistence & ingestion hygiene.** Migration `0004` adds append-only `screenings` and `extractions` tables (settling all three data rules of `plan_v2.md` section 6); a `store` node persists extractions; screening persists screenings; missing `openalex_id` (#34) skips cleanly; duplicate `openalex_id`/DOI upserts (#35) merge into one canonical row.
*   **BG3. Retrievable PDFs > 15/22 gold includes (#40).** Multi-location OpenAlex fallback + `%PDF-` verification + `html.parser` `citation_pdf_url` extraction beats the 15/22 baseline on the 22 screening-set gold includes (measured in a fresh temp dir with per-stage rescue counts).
*   **BG4. Screening exclude recall > 8/36 with include recall kept.** Per-criterion output + deterministic decision derivation + prompt `v2` improves `screening_exclude` under S1 with 0 newly missed gold includes (`exclude`/`failed`), `<= 3` gold includes `uncertain`, and sends `uncertain` papers downstream (#37).
*   **BG5. Search pooled `precision@10` > 12/30.** Same-session live control (`BX-SE0`), deduplication (`BX-SE1a`), all-`locations` PDF check (`BX-SE1b`), and search prompt `v2` (`BX-SE2`) improve `search_precision` under S1; OpenAlex HTTP 429 retries are capped; optional `subfield_id` filter (#7) is wired from `reviews.criteria` to `OpenAlexClient`.
*   **BG6. Loop 1 re-search.** Conditional edge after `document_processing_node` rewrites the query from exclusion reasons when usable `include` PDFs `< target_included` (default 10), skips already-screened papers from `screenings`, stops at `max_search_iterations` (default 2) or 0 new papers, and reports any shortfall.

### Non-Goals

*   **Model swaps for screening or search.** Prompt/schema changes are measured first on `qwen2.5-coder:7b-ctx16k`; cross-family model benchmarking belongs to Block D.
*   **Latency gate enforcement.** Latency stays report-only in Block B (decision `6a`); end-to-end latency optimisation and budget review stay in Block D.
*   **Modifying Block C's kept extraction prompt.** `src/llm/prompts/extraction.py` and `src/pipeline/extraction/schemas.py` stay untouched (decision `4a`), preserving Block C's 96.7% faithfulness / 89.7% correctness.
*   **Phase 3 UI views.** Domain disambiguation chat UI (#7 UI) and screening-log / evidence-table views stay in Phase 3.
*   **External paper/PDF APIs beyond OpenAlex** (e.g., Unpaywall, Semantic Scholar).

---

### B1. S1 Amendments & Eval Scaffolding

**S1 amendments (decisions `2a`, `3a`, `6a` and review decisions `1a`, `2a`, 2026-12-05):**

*   **Include gate & `screening_include` (amends `S1` for #37):** Because `uncertain` papers now proceed downstream to ingestion and extraction, `_gates` inspects `screening_1.json` directly (not `metrics["screening_include"].losses`) and trips the hard Include gate if any gold `include` has `ref not in {"exclude", "failed"} and cand in {"exclude", "failed"}` (`0` allowed) *(The `<= 3` `uncertain` cap was removed on 2026-12-08, post hoc, when `BX-SC3` was adopted; see `docs/decisions.md`.)* Model `uncertain` on a gold `include` is **non-loss** on `screening_include` (preventing a 1-paper rejection cliff when `ref` has 22/22 includes), and model `uncertain` on a gold `exclude` is NOT a `screening_exclude` win.
*   **`search_precision` enabled:** `compare.py` removes the `NOT_MEASURED_TILL_BLOCK_B` block and passes `base_scores`/`cand_scores` into `_metrics`. `search_precision` is unpaired pooled relevant (`decision == "include"` only) top-10 slots over 3 topics (`30` slots total, fixed denominator `size=10`): `wins = max(cand_k - base_k, 0)`, `losses = max(base_k - cand_k, 0)`. Because it is unpaired, `_verdict` and `render()` skip `MIN_WIN_PAPERS` for `target == "search_precision"`; keep requires `wins - losses >= 2` and all guards/gates passing. Whenever `cand` has no live `search.json`, `search_precision` is marked `not measured` (skipped as a guard; refused if `TARGET`) so non-search runs after a kept search reference are never falsely rejected.
*   **`correctness` guard scope & reference judgments:** `correctness` stays an active guard for any Block B experiment that touches ingestion, PDF download, document processing, or extraction code (including `FIX=1` comparisons), and is report-only in `compare.py` **only** for pure search or screening changes (`target in {"screening_include", "screening_exclude", "search_precision"}` with extraction provenance unchanged). Every run that moves `eval/reference.json` still runs `make eval-judge RUN=<id>` (0 LLM calls on extraction cache hit) so Block D keeps reference judgments.
*   **Latency:** Remains report-only in Block B (`report_only=True` in `compare.py`, same as Block C). Add optional `search_s: dict[str, float] | None = None` to `Timings` (`records.py`); when `--run-search` is active, live mean `SearchSnapshot.duration_s` replaces the frozen 27.9 s constant in `timings.json` and `scoring.py::_latency_budget`.

**Search judge (`eval/harness/search_judge.py`, decision `3a` & review decisions `1a`, `4a`):**

*   **Primary backend — judge ID `gpt-oss-20b-ctx32k` (Ollama model `gpt-oss:20b-ctx32k`):** Calls cluster Ollama via a new `OllamaJudge.judge_with_usage()` method on `eval/harness/judge_clients.py` (using `create_with_completion` to return `(result, prompt_tokens, completion_tokens)`, `reasoning_effort="low"`, `temperature=0`, non-Qwen family check via `families.py` applied to Ollama judges only), sending `render_labeling_prompt(topic)` + `paper_input_text(title, abstract)` (moved from `eval/gold_build/label_prepare.py` into `eval/harness/topics.py`) with a per-`Topic` Pydantic response model validating exact `topic.checks` IDs and deriving `include | exclude | uncertain` via `derive_decision(answers)`.
*   **Optional Claude backend (`--search-judge claude`):** Reuses `eval/gold_build/claude_cli.py::run_claude` with `labeling_json_schema(topic)` and `claude-opus-5-5` once CLI auth is restored (reading `output["structured_output"]["answers"]` and `output["modelUsage"][model]["inputTokens" | "outputTokens"]`; skips Ollama `check_judge_family`).
*   **Mandatory 60-paper validation gate (safeguard):** `make eval-search-judge-validate` runs the search judge on all 60 gold screening papers (`in_screening_set=True` across `t1`, `t2`, `t3`), computes exact 3-way decision agreement (`include | exclude | uncertain`), binary `include` agreement (`include` vs non-`include`, reporting FP/FN and `include` counts), `format_failures` (any `None`/validation failure counts as disagreement), and the 3×3 confusion matrix, writing `eval/calibration/search_judge/<judge_id>.json` (`judge_id`, `identity`, `prompt_sha`, `agree_k`, `agree_n`, `include_agree_k`, `judge_includes`, `gold_includes`, `format_failures`, `confusion_matrix`, `prompt_tokens`, `completion_tokens`, `passed`). **Gate: `agree_k >= 48` (≥ 80% of 60), `format_failures == 0`, `|judge_includes - gold_includes| <= 2`, and `include_agree_k >= 52`.** `eval-search-judge` refuses to judge any search run unless a passed validation file exists matching the judge's `identity` and `prompt_sha`. If `gpt-oss-20b-ctx32k` fails, stop and consult the owner (e.g., try `phi4:14b` or wait for Claude CLI).
*   **Caching, new-papers-only rule & `#43` spot-check:** `make eval-search-judge RUN=<run_id>` reads `outputs/<run_id>/search.json` (top 10 per topic). For each paper (`paper_key = openalex_id or normalized_doi or eval.harness.text.normalize_title(title)`):
    1.  If matched in `eval/gold/v0/<topic>/pool.json` (by `paper_key`, `openalex_id`, `aliases`, normalized DOI, or `eval/harness/text.py::normalize_title`) and present in `eval/gold/v0/screening.json`, reuse its gold label (0 judge calls).
    2.  Otherwise, check cache at `EVAL_DATA_DIR/search_judgments/<judge_id>/<topic_id>/<cache_key>.json` (where `cache_key` = SHA-256 of canonical JSON of `judge_id`, `identity`, `prompt_sha`, `topic_id`, `title`, `abstract`). Call the judge only on cache miss; fail `eval-search-judge` clearly on unrecoverable format/validation failure (never silently score an unjudged paper as non-relevant).
    3.  Write `outputs/<run_id>/search_judgments.json` as nested JSON `dict[topic_id, dict[paper_key, {decision, source: "gold"|"judge", answers, prompt_tokens, completion_tokens}]]` plus totals (`new_papers_judged`, `cache_hits`, `prompt_tokens`, `completion_tokens`), and print a compact summary table of newly judged top-10 papers (title, decision, per-check reasons) for owner spot-check before moving `eval/reference.json` (backlog #43).

**Live search in harness (`eval/harness/run.py`, `scoring.py`, `error_report.py`, `Makefile`):**

*   `eval/harness/run.py` adds `--run-search` (`RUN_SEARCH=1`) and `--search-only` (`SEARCH_ONLY=1`, skips screening/extraction for ~1 min search experiment screening before promoting a keeper with a full `RUN_SEARCH=1` run). When set, runs `adapter.search(topic)` for each of the 3 topics, times each call into `Timings.search_s`, and writes `outputs/<run_id>/search.json` (`dict[topic_id, SearchSnapshot]`). OpenAlex transport / 429-exhaustion errors or `fallback_used=True` mark the run `incomplete` in `_incomplete_reason`. When `--run-search` / `--search-only` has unjudged new papers, `run.py` skips auto-`score_run` and prints `Next: make eval-search-judge RUN=<id> && make eval-score RUN=<id>`. Default `make eval-run` skips live search so screening experiments are never perturbed by live OpenAlex index drift.
*   `scoring.py::_search_section` and `error_report.py::_search_section` read `outputs/<run_id>/search.json` if present (else frozen `eval/gold/v0/<topic>/search.json`). For live `search.json`, resolve decisions from `eval/gold/v0` + `outputs/<run_id>/search_judgments.json` (failing clearly if new papers are unjudged), mark any second copy of the same study within a topic's top-10 (matching normalized base DOI or normalized title) as not relevant (matching Phase 2a), and report `search.precision_at_10` and `search.judge_tokens`.
*   **Backlog #47 hygiene test:** `tests/unit/eval/test_reference_sync.py` parses `eval/reference.json` and `docs/experiments_2b.md` (stripping `**` in `Decision`, selecting rows whose decision starts with `keep` or `accept fix`, and extracting the run ID via `\d{8}T\d{6}-[a-z0-9_-]+-[0-9a-f]+` from the last matching row's `Change` column) and asserts it equals `reference_run`.

---

### B2. Persistence (`screenings` & `extractions`, Migration `0004`) & Store Node

**Migration `src/db/migrations/versions/0004_screenings_extractions.py`** (`revision = "0004"`, `down_revision = "0003"`, reversible `downgrade()`):

*   **`screenings` table** (private, append-only):
    *   `id`: `Integer`, `Identity()`, PK
    *   `user_id`: `Integer`, FK `users.id` (`ondelete="RESTRICT"`), NOT NULL
    *   `review_id`: `Integer`, FK `reviews.id` (`ondelete="CASCADE"`), NOT NULL
    *   `paper_id`: `Integer`, FK `papers.id` (`ondelete="CASCADE"`), NOT NULL
    *   `decision`: `Text`, NOT NULL, `CheckConstraint("decision IN ('include', 'exclude', 'uncertain', 'failed')")`
    *   `reason`: `Text`, NOT NULL
    *   `criterion_checks`: `JSONB`, nullable (stores `{"inclusion": [...], "exclusion": [...]}` when prompt `v2` runs)
    *   `model`: `Text`, NOT NULL
    *   `prompt_version`: `Text`, NOT NULL
    *   `created_at`: `DateTime(timezone=True)`, `server_default=func.now()`, NOT NULL
    *   Index: `ix_screenings_review_paper_latest` on `(review_id, paper_id, created_at DESC, id DESC)`.
*   **`extractions` table** (shared, append-only, review-independent):
    *   `id`: `Integer`, `Identity()`, PK
    *   `paper_id`: `Integer`, FK `papers.id` (`ondelete="CASCADE"`), NOT NULL
    *   `field`: `Text`, NOT NULL, `CheckConstraint("field IN ('paper_type', 'method', 'dataset', 'task', 'main_findings', 'limitations')")`
    *   `status`: `Text`, NOT NULL, `CheckConstraint("status IN ('found', 'not_reported', 'missing')")`
    *   `value`: `Text`, nullable
    *   `evidence_quote`: `Text`, nullable
    *   `evidence_page`: `Integer`, nullable
    *   `evidence_ordinal`: `Integer`, nullable
    *   `chunker_version`: `Text`, NOT NULL
    *   `model`: `Text`, NOT NULL
    *   `prompt_version`: `Text`, NOT NULL
    *   `created_at`: `DateTime(timezone=True)`, `server_default=func.now()`, NOT NULL
    *   Index: `ix_extractions_paper_field_latest` on `(paper_id, field, created_at DESC, id DESC)`.

**Settled data rules (`plan_v2.md` section 6, decision `4a`):**

1.  **Append-only & current-row rule:** Inserts never overwrite existing rows. The current row for `(review_id, paper_id)` or `(paper_id, field)` is the one with the largest `(created_at, id)` (`ORDER BY created_at DESC, id DESC LIMIT 1`).
2.  **Three-state status mapping at store time (no extraction prompt change):**
    *   `ExtractedField.status == "found"` → `"found"` (with `value`, and `evidence_quote`, `evidence_page`, `evidence_ordinal` populated from the verified `evidence[field]` dict when present, else `None`).
    *   `ExtractedField.status == "not_found"` in `context_mode == "full"` (Tier 1/2: whole paper body read) → `"not_reported"`.
    *   `ExtractedField.status == "not_found"` in `context_mode == "fields"` (Tier 3 RAG fallback: partial context) → `"missing"`.
    *   `paper_type`: `"found"` with `value=paper_type` when non-empty, else `"not_reported"` (`full`) / `"missing"` (`fields`).
3.  **Review-independent fields only:** Shared `extractions` stores only `paper_type`, `method`, `dataset`, `task`, `main_findings`, and `limitations`. `relevance_to_research_question` and `confidence` stay in `runs.result` only. *(Note: decision `4a` intentionally amends `plan_v2.md:267` by keeping `research_question` in the extraction prompt untouched to protect Block C's kept scores.)*
4.  **Evidence pointer stability:** Storing `(evidence_page, evidence_ordinal, chunker_version)` instead of a `chunks.id` FK avoids breaking `extractions` when `replace_chunks` re-chunks a paper.

**Repository contract (`src/db/records.py`, `repository.py`, `memory_repository.py`):**

*   New dataclasses in `records.py`: `NewScreening` (`paper_id`, `decision`, `reason`, `criterion_checks`, `model`, `prompt_version`), `StoredScreening`, `NewExtraction` (`field`, `status`, `value`, `evidence_quote`, `evidence_page`, `evidence_ordinal`, `chunker_version`, `model`, `prompt_version`), `StoredExtraction`.
*   Methods on both `PostgresRepository` and `InMemoryRepository`:
    *   `add_screenings(review_id: int, screenings: Sequence[NewScreening]) -> None` (derives `user_id` from the `reviews` row; raises `ValueError` if `review_id` not found; `InMemoryRepository` seeds `user_id=1` on `Review`/`Run`, uses monotonic ID counters + UTC timestamps, and round-trips `criterion_checks` via `_json_round_trip`).
    *   `list_screened_paper_keys(review_id: int) -> tuple[set[str], set[str]]` (joins `screenings` → `papers`, scoped by `Screening.user_id == review.user_id` per `plan_v2.md:159`, returning `(openalex_ids, normalized_dois)` for rows with `decision != "failed"` so Loop 1 skips DOI-merged duplicates too).
    *   `list_latest_screenings(review_id: int) -> list[StoredScreening]` (latest row per `paper_id`, scoped by `Screening.user_id == review.user_id`).
    *   `add_extractions(paper_id: int, extractions: Sequence[NewExtraction]) -> None`.
    *   `list_latest_extractions(paper_id: int) -> list[StoredExtraction]` (latest row per `field`).

**Pipeline persistence & `store_node`:**

*   `src/api/main.py::start_pipeline` reads `review_id` from the created `Run` (`repository.get_run(run_id).review_id`) and passes `"review_id": review_id` into `initial_state` (preserving `create_run`'s return signature).
*   `screening_node` (`src/graph/nodes.py`): when `review_id` is present in state, upserts every screened paper that has an `openalex_id` into `papers` (status `pending` if new) and writes its `NewScreening` row (including `failed_papers` with `decision="failed"`, `reason=item.error`, `criterion_checks=None`, and active `prompt_version` from settings) via `await asyncio.to_thread(repository.add_screenings, review_id, ...)` immediately after screening. *(Intentional adjustment to `plan_v2.md:266`: persisting here satisfies `plan_v2.md:120` so Loop 1 reads `screenings` before extraction, and interrupted runs keep their screening log; synced in B7.)*
*   `document_processing_node` (`src/pipeline/ingestion/node.py`): writes `paper_id` and `pdf_status` onto **both** `paper` and `paper_info` on success and failure (ensuring `extraction_node`/`store_node` always receive `paper_id` and Loop 1 checks `pdf_status` consistently).
*   `extraction_node` (`src/pipeline/extraction/node.py`): returns `current_step = "extraction"` (not `"completed"`, preventing UI polling from exiting before `store_node` runs) and includes `paper_id`, `openalex_id`, `context_mode`, `model`, `prompt_version` (`"v2-full"` in `full` mode, `"v2"` in `fields` mode), and `chunker_version` on each entry in `extracted_papers` (keeping existing UI keys unchanged).
*   `store_node` (`src/graph/nodes.py`, wired after `extraction_node` → `store_node` → `END` in `src/graph/graph.py`): persists `NewExtraction` rows via `await asyncio.to_thread(repository.add_extractions, paper_id, ...)` for every non-error extracted paper with a `paper_id`, appends `loop1_shortfall` to the final `status_message` when set, and sets `current_step = "completed"`.

---

### B3. Ingestion Fixes (#40 PDF Fallback, #34 Missing `openalex_id`, #35 Upsert Duplicate)

**PDF fallback (`src/pipeline/ingestion/pdf.py`, `node.py`, decision `5a` + safeguards):**

*   **Strict magic bytes & HTTP safety guards (safeguard):** Tighten `PDF_MAGIC = b"%PDF-"` (5 bytes). `download_pdf` MUST restrict URLs (including resolved `citation_pdf_url`) to `http`/`https`, cap redirects (5), stream with size limits (`50 MB` PDF, `2 MB` HTML), and verify `content.startswith(PDF_MAGIC)` before writing the file (never trust `Content-Type: application/pdf` alone without checking `%PDF-`). `is_cached_pdf` checks the same 5-byte prefix.
*   **Multi-candidate OpenAlex lookup:** Replace single-URL `get_openalex_pdf_url(doi)` with `get_openalex_pdf_candidates(openalex_id: str | None, doi: str | None, *, email: str | None = None, api_key: str | None = None) -> list[str]`:
    1.  Normalize `openalex_id` (`.removeprefix("https://openalex.org/")`) and `doi` (`src.db.records.normalize_doi`). Fetch `https://api.openalex.org/works/{openalex_id}` when `openalex_id` is given (else `https://api.openalex.org/works/https://doi.org/{doi_clean}`), passing `params={"mailto": email}` (from settings) and `Authorization: Bearer <api_key>` when configured.
    2.  Collect unique non-empty URLs in priority order:
        1.  `best_oa_location.pdf_url`
        2.  `locations[*].pdf_url` — ordering repository hosts (`arxiv.org`, `pmc.ncbi.nlm.nih.gov`, `ncbi.nlm.nih.gov`, `osf.io`, `hal.science`, `europepmc.org`, `zenodo.org`, `biorxiv.org`, `medrxiv.org`) before publisher domains that frequently return 403
        3.  `open_access.oa_url`
        4.  `locations[*].landing_page_url` (candidates for `citation_pdf_url` extraction)
    3.  Delete `get_openalex_pdf_url(doi)` and update callers/fakes/tests (`tests/conftest.py`, `src/llm/fake.py::fake_pdf_candidates`, `test_ingestion_node.py`) per YAGNI.
*   **Built-in `html.parser` `citation_pdf_url` extraction (safeguard):** Implement `_CitationPdfParser(HTMLParser)` in `pdf.py` (using Python's stdlib `html.parser`, zero new dependencies). On an HTML `200 OK` response (`"html"` in `Content-Type`, ≤ `2 MB`), scan `<meta>` tags for `name.lower() == "citation_pdf_url"` and extract `content`, resolved against `response.url` via `urllib.parse.urljoin` (`http`/`https` only). `download_pdf` makes at most **one** follow-up GET to that resolved URL and verifies `content.startswith(b"%PDF-")`.
*   **Headers & attempt cap:** `download_pdf` sends a standard browser `User-Agent` and `Accept: application/pdf,text/html;q=0.9,*/*;q=0.8`. `fetch_pdf` passes `settings.openalex_email`/`openalex_api_key`, tries `paper.pdf_url` first, then up to **5** unique fallback candidates from `get_openalex_pdf_candidates` (skipping any URL already tried).
*   **Goal check (`BG3`):** Add `python -m eval.gold_build.check_pdfs` downloading into a **fresh temporary directory** (never `EVAL_DATA_DIR/pdfs/`, whose SHA-256s are pinned) and reporting `primary_ok`, `fallback_locations_rescued`, `citation_pdf_url_rescued`, and `failed` across the 22 screening-set gold includes (`> 15/22`, recorded in `eval/reports/2b_block_b.md`).

**Missing `openalex_id` (#34):**

*   In `document_processing_node` (`src/pipeline/ingestion/node.py`), before calling `paper_fields(paper_info)`: if `not paper_info.get("openalex_id")`, log a warning, set `paper["pdf_status"] = NOT_AVAILABLE` and `paper_info["pdf_status"] = NOT_AVAILABLE`, and `continue` (no `ValueError`, run does not crash).

**Upsert duplicate merge (#35):**

*   In `PostgresRepository.upsert_paper` (`src/db/repository.py`) and `InMemoryRepository.upsert_paper` (`src/db/memory_repository.py`), when `len(matches) > 1` (`openalex_id` matched row A and `doi` matched row B):
    1.  Choose `survivor`: sort `matches` by `(row.ingestion_status != "chunked", row.id)` and take the first (`survivor.openalex_id` is retained; multi-ID alias mapping stays deferred in backlog `#19`).
    2.  For each duplicate `dup` in `matches` (`dup.id != survivor.id`):
        *   Re-point `screenings.paper_id` and `extractions.paper_id` from `dup.id` to `survivor.id`.
        *   If `survivor` has no chunks and `dup` has chunks, re-point `chunks.paper_id` to `survivor.id` and copy `ingestion_status`.
        *   Copy any missing `year`, `venue`, `pdf_url`, `doi` from `dup` into local variables.
        *   Delete `dup` (in `InMemoryRepository`, also `self._chunks.pop(dup.id, None)` and use monotonic `_next_paper_id` so IDs never collide after deletion) and `session.flush()` **before** writing `doi` onto `survivor` (preventing Postgres `UNIQUE` violation on `papers.doi`).
    3.  Fill any missing fields on `survivor` from the incoming payload and return `survivor.id`.

*Built as follows (Step B3, 2026-12-05):* the chunk re-pointing in step 2 is not needed, because the sort puts a `chunked` row first, so a duplicate that still holds chunks cannot exist; the duplicate's chunks go with it (`ON DELETE CASCADE`). `download_pdf_via` returns how a PDF was reached (`direct` or `citation_pdf_url`) so `check_pdfs` can count rescues per stage; `download_pdf` wraps it. `extraction_node` also skips a `paper_id` it already extracted: the merge makes two included entries share one `paper_id`, and the fixture pair did get extracted twice before.

---

### B4. Screening Experiment (`BX-SC1`): Per-Criterion Output, Prompt `v2`, & `uncertain` Downstream (#37)

**Schema (`src/pipeline/screening/screening_schemas.py`, decision `1a` & review B5):**

```python
class InclusionCheck(BaseModel):
    criterion_id: str  # e.g. "I1", "I2" (compact; avoids 7B copying long text)
    status: Literal["met", "not_met", "unclear"]
    evidence: str

class ExclusionCheck(BaseModel):
    criterion_id: str  # e.g. "E1", "E2"
    status: Literal["triggered", "not_triggered", "unclear"]
    evidence: str
```

*   Use a separate LLM `response_model` `PaperScreeningResponseV2` (omitting `decision`) that places `inclusion_checks` and `exclusion_checks` **first**, followed by `reasoning`, `confidence_score`, `relevance_score`. `screen_single_paper` converts it into the normalized `PaperScreeningResult` (which gains optional `inclusion_checks` / `exclusion_checks` fields serialized into `NewScreening.criterion_checks`).
*   Deterministic `derive_screening_decision(inclusion_checks, exclusion_checks, *, expected_inclusions: int, expected_exclusions: int) -> ScreeningDecision`:
    *   If any `c.status == "not_met"` in `inclusion_checks` OR any `c.status == "triggered"` in `exclusion_checks` → `ScreeningDecision.EXCLUDE`.
    *   Verify completeness: any expected `I1..In` or `E1..Em` ID omitted by the LLM counts as `"unclear"` (never `INCLUDE` if a criterion was skipped).
    *   Else if all `expected_inclusions` are `"met"` AND all `expected_exclusions` are `"not_triggered"` AND at least one check exists → `ScreeningDecision.INCLUDE`.
    *   Else → `ScreeningDecision.UNCERTAIN`.
*   Backward compatibility: `matched_inclusion_criteria` is populated with the matching criterion text for each `"met"` check and `matched_exclusion_criteria` for each `"triggered"` check, so `eval/harness/adapters/phase1.py`, `ScreeningRecord`, and UI stay compatible.

**Prompt `v2` (`src/llm/prompts/screening.py`, safeguard included):**

*   Setting `screening_prompt_version: Literal["v1", "v2"] = "v1"` in `src/llm/settings.py` (flipped to `"v2"` on `keep`, `v1` deleted in B7). Read active prompt version dynamically via `get_settings()` in `Phase1Adapter.provenance()`, `src/api/main.py::build_provenance()`, and `screening_node` (so `provenance.json`, `screenings.prompt_version`, and `compare.py` latency attribution reflect `v2`).
*   User prompt (`render_user_prompt` and `screen_papers` accept `Sequence[str] | str`, stripping leading `"- "` bullets when given a string) renders numbered inclusion criteria (`I1, I2, ...`) and numbered exclusion criteria (`E1, E2, ...`), followed by the untrusted paper metadata block (stable → variable ordering per `plan_v2.md` section 7.1).
*   System prompt rules (domain-generic, no gold leakage):
    *   Evaluate every numbered inclusion criterion and every numbered exclusion criterion independently using **only** the title, abstract, and metadata.
    *   **Inclusion statuses (owner safeguard):**
        *   `"met"`: the title/abstract clearly satisfies the criterion.
        *   **`"not_met"`: the title/abstract explicitly contradicts the criterion** (e.g., explicitly states a review/meta-analysis when a primary study is required, or states an adult-only sample when adolescents are required).
        *   **`"unclear"`: the title/abstract does not mention or provide enough information to judge the criterion.** Never mark `"not_met"` merely because a detail is missing.
    *   **Exclusion statuses (owner safeguard, tightened in review):**
        *   `"triggered"`: the title/abstract explicitly shows the exclusion condition applies.
        *   `"not_triggered"`: no indication in the title/abstract that the exclusion condition applies (an abstract describing a study that does not fit the exclusion counts as `"not_triggered"`).
        *   `"unclear"`: the abstract is missing or too vague to tell whether the exclusion condition applies.
    *   Cite a brief phrase from the title/abstract in `evidence` (or `"not stated in title/abstract"` for `"unclear"`).

**`uncertain` downstream (#37, decision `2a`):**

*   `document_processing_node` (`src/pipeline/ingestion/node.py`) iterates over both `included_papers` and `uncertain_papers`, tagging each item with `screening_decision = "include" | "uncertain"` and updating its status denominator to `len(included_papers) + len(uncertain_papers)`.
*   `extraction_node` (`src/pipeline/extraction/node.py`) extracts both `included_papers` and `uncertain_papers` that have `pdf_path` and `context_blocks`, propagating `screening_decision` onto each `extracted_papers` entry.
*   `src/ui/app.py` displays a clear badge/label when an extracted paper came from `uncertain` screening.

**Experiment `BX-SC1`:**

*   Cluster run with `SCREENING_PROMPT_VERSION=v2` (frozen search, no `--run-search`), judged with `make eval-judge RUN=<id>` (`gpt-oss-20b-ctx32k`, 0 LLM calls where extraction outputs hit cache, required before moving `eval/reference.json`), compared via `make eval-compare CAND=<id> TARGET=screening_exclude`.
*   Goal check: `screening_exclude > 8/36` (wins − losses ≥ 2), Include gate passing (`0` `exclude`/`failed` on gold includes AND `<= 3` gold includes `uncertain`), `screening_include` guard not worse, 0 failed calls.
*   *(Conditional `BX-SC2`: only if `BX-SC1` fails to reach `keep` or over-marks `unclear` on gold includes; inspect errors, revise prompt `v2` once, re-run.)*

---

### B5. Search Fixes & Experiments (`BX-SE0`, `BX-SE1a`, `BX-SE1b`, `BX-SE2`, #7)

**Guarded engineering fixes (`src/pipeline/search/api_client.py`, `agent.py`, `new_main.py`, `src/api/schemas.py`, `src/api/main.py`, `src/graph/state.py`, `src/graph/nodes.py`):**

*   **OpenAlex 429 retry cap, pagination cap & deterministic search temperature:** In `OpenAlexClient.execute_retrieval`, track consecutive 429 responses; cap at `MAX_429_RETRIES = 3` with exponential backoff (`2, 4, 8 s`, injectable sleep for fast unit tests). After 3 failed 429 attempts, log and raise/surface the transport error cleanly instead of looping forever. Add `MAX_PAGES = 5` and safe `meta` null-guards on pagination (`api_client.py:124`). Set search LLM `temperature=0` (`agent.py:81`, review decision `1a`) to remove query-sampling noise.
*   **Optional OpenAlex subfield filter (#7):** Add `subfield_id: str | None = None` to `ResearchRequest`, `reviews.criteria`, `PipelineState`, `new_main.main`, `UniversalAcademicSearchAgent.run_precise_retrieval_cycle`, `OpenAlexClient.execute_retrieval`, and `src/llm/fake.py::fake_execute_retrieval`. Normalize bare IDs (e.g. `"1702"` or `"https://openalex.org/subfields/1702"` → `"subfields/1702"`). Verify live against OpenAlex `search.semantic` whether `primary_topic.subfield.id:<id>` is accepted in `filter`; if the semantic endpoint rejects it (HTTP 400), apply the exact same filter locally after normalizing both sides of `doc.get("primary_topic", {}).get("subfield", {}).get("id")`.

**Same-session live control (`BX-SE0`, review decision `1a`):**

*   Run an unmodified `v1` search (`SEARCH_ONLY=1` + `make eval-search-judge`) in the same session right before `BX-SE1a`, `BX-SE1b`, and `BX-SE2` so live OpenAlex index drift and judge shift cancel out across search experiments (reporting both `BX-SE0` and frozen baseline in `experiments_2b.md`).

**Experiment `BX-SE1a` (`TARGET=search_precision`): Deduplication (split per review decision `3a`):**

*   Setting `search_dedup: bool = False` in `src/llm/settings.py` (flipped to `True` on `keep`; recorded in `RunProvenance`).
*   **Deduplication helper (`src/pipeline/search/dedup.py` or in `api_client.py`):**
    *   `normalize_base_doi(doi)`: lowercase, strip `https?://(dx\.)?doi\.org/`, strip version suffixes (`(?:_v|/v|\.v)\d+$`).
    *   `normalize_title(title)`: lowercase, keep alphanumeric + single spaces, strip (`search_judge.py` keeps `eval/harness/text.py::normalize_title` for gold-pool matching).
    *   Run deduplication **after** `pdf_url`, `start_year`, `min_citations`, and `subfield_id` filtering (so filtered-out works never poison `seen_dois`/`seen_titles`); on duplicate, replace in-place at `seen_index` (preserving rank order and accurate `len(retrieved_documents)`) when the new record is better: journal article (`doc.get("type") == "article"` or `doc.get("type_crossref") == "journal-article"` AND non-preprint venue, matching `build_pool.py::is_journal_venue`) over preprint, then higher `publication_year`, then has `pdf_url`.
*   Screen via `SEARCH_ONLY=1 SEARCH_DEDUP=true` + `make eval-search-judge` (spot-checking newly judged papers, `#43`) + `eval-compare TARGET=search_precision`; promote keepers with one full `RUN_SEARCH=1` + `eval-judge` run to update `eval/reference.json`.

**Experiment `BX-SE1b` (`TARGET=search_precision`): All-`locations` PDF check (split per review decision `3a`):**

*   Setting `search_all_locations_pdf: bool = False` in `src/llm/settings.py` (flipped to `True` on `keep`; recorded in `RunProvenance`).
*   Extract one shared `best_pdf_url_from_work(work)` helper (reusing Step B3's repository-priority host ordering across `primary_location.pdf_url`, `best_oa_location.pdf_url`, and `doc.get("locations", [])`) used by both `api_client.py` and `agent.py::format_openalex_work`.
*   Screen via `SEARCH_ONLY=1 SEARCH_ALL_LOCATIONS_PDF=true` + `make eval-search-judge` (`#43` spot-check) + `eval-compare TARGET=search_precision`; promote on `keep` with a full `RUN_SEARCH=1` + `eval-judge` run.

**Experiment `BX-SE2` (`TARGET=search_precision`): Search prompt `v2`:**

*   Setting `search_prompt_version: Literal["v1", "v2"] = "v1"` in `src/llm/settings.py` (flipped to `"v2"` on `keep`; read dynamically in `provenance()` and `build_provenance()`).
*   Update `new_main.py::main` and `UniversalAcademicSearchAgent` to pass structured `research_question`, `inclusion_criteria`, and `additional_info` instead of pre-flattening into one string.
*   Prompt `v2` (`src/llm/prompts/search.py`): takes `research_question` and `inclusion_criteria` explicitly (structured sections in the user prompt rather than a flat blob); instructs the LLM to write a 120–150 word synthetic abstract that concretely encodes **study design** (e.g. primary empirical study, survey, panel, benchmark), **population / data level**, and **measured outcomes** from the inclusion criteria using positive-only scientific phrasing, strictly forbidding filler openings (*"This paper investigates..."*).
*   Screen via `SEARCH_ONLY=1 SEARCH_PROMPT_VERSION=v2` + `make eval-search-judge` (`#43` spot-check) + `eval-compare TARGET=search_precision`; promote on `keep` with a full `RUN_SEARCH=1` + `eval-judge` run.

---

### B6. Loop 1: Re-Search Conditional Edge

**Settings & state (`src/llm/settings.py`, `src/api/schemas.py`, `src/graph/state.py`, `src/ui/app.py`):**

*   `Settings`: `max_search_iterations: int = Field(default=2, ge=0)` (2 re-search iterations = at most 3 searches total: iteration 0, 1, 2).
*   `ResearchRequest`: add `target_included: int = Field(default=10, ge=1)` (distinct from `target_output_count: int = 25`, the per-search batch size; raise Streamlit `app.py`'s `target_output_count` default from `10` to `25` so interactive runs don't loop unnecessarily) and `subfield_id: Optional[str] = None`.
*   `PipelineState`: add `review_id: Optional[int]` (default `None`), `subfield_id: Optional[str]` (default `None`), `target_included: int` (default `10`), `search_iteration: int` (default `0`), `last_new_papers_count: int` (default `0`), `previous_synthetic_abstract: Optional[str]` (default `None`), `exclusion_feedback: Optional[str]` (default `None`), `loop1_shortfall: Optional[str]` (default `None`). *(Keeps v1's dict shape for `/status/{job_id}` until Phase 3 per backlog `#18`, while reading screened keys from `screenings` per `plan_v2.md:120`.)*

**Graph topology (`src/graph/graph.py`):**

```text
pre_search → search_agent → pre_screening → screening_agent
  ─┬─ (last_new_papers_count == 0 AND search_iteration > 0) → pre_extraction
   └─ (otherwise) → pre_document_processing → document_processing_node
        ─┬─ (usable_included < target_included AND search_iteration < max_search_iterations AND last_new_papers_count > 0)
         │    → prepare_research_node → pre_search
         └─ (otherwise)
              → pre_extraction → extraction_node → store_node → END
```

**Loop 1 mechanics:**

1.  **Counting (`6a`):** `usable_included` counts only papers in `screening_results["included_papers"]` with `pdf_status == DOWNLOADED` (state constant `"Downloaded"`, distinct from DB `"chunked"`, written on both `paper` and `paper_info`; `uncertain_papers` are extracted when available, but do NOT count toward `target_included`).
2.  **Skip already-screened papers:** After `search_agent` returns papers, `screening_node` reads `(screened_ids, screened_dois) = await asyncio.to_thread(repository.list_screened_paper_keys, review_id)` (plus any in-state screened `openalex_id`s / normalized `doi`s when `review_id is None`), filters out any paper matching either key (preventing DOI-merged duplicates like `W9000000005` from re-screening), records `last_new_papers_count = len(new_papers)`, and screens only `new_papers`.
3.  **Accumulation without re-ingesting:** `screening_node` appends new `included_papers`, `excluded_papers`, `uncertain_papers`, `failed_papers` to the existing `screening_results` buckets. `document_processing_node` skips any paper that already has `pdf_status` set from an earlier iteration.
4.  **Query rewrite (`prepare_research_node` + `search_node`):** `search_node` saves `state["previous_synthetic_abstract"] = search_results.get("synthetic_abstract")`. `prepare_research_node` reads up to 10 top/recent exclusion reasons (capped at `<= 1,000` chars) from the review's `screenings` rows (or `excluded_papers` in state) — using a fallback hint (*"Previous search yielded too few downloadable PDFs; broaden terminology/synonyms while staying within scope"*) when 0 papers were excluded — increments `search_iteration`, and passes `exclusion_feedback` + `previous_synthetic_abstract` via `new_main.py` to `UniversalAcademicSearchAgent` using `RETRY_USER_PROMPT_TEMPLATE` (`src/llm/prompts/search.py`) so OpenAlex receives a genuinely redirected synthetic abstract.
5.  **Shortfall reporting:** Conditional edges only return the next node name (no state mutation). `pre_extraction_node` checks `usable_included < target_included` and sets `state["loop1_shortfall"] = f"Included {usable_included}/{target_included} usable papers (shortfall: {shortfall})"`; `store_node` appends `state["loop1_shortfall"]` to the final `status_message` before `END`.

---

### B7. Block B Clean-Up & Close

*   Delete rejected experiment settings/code, unused `v1` prompt branches replaced by kept `v2` prompts, and dead `_apply_programmatic_gatekeeping_firewall` and `_emit` (`src/pipeline/search/agent.py:15–18, 97–140`) if unused.
*   Write `eval/reports/2b_block_b.md` (checking `BG1`–`BG6`), `docs/reviews/2b_block_b_drift_check.md`, and add Block B section to `docs/notes/phase2b_explanations.md`.
*   Update `docs/findings.md`, `docs/architecture.md`, `eval/README.md`, `docs/plan_v2.md` checkboxes, and `docs/STATUS.md`.

---

### Risks & Mitigations (Block B)

| Risk | Effect | Mitigation |
| --- | --- | --- |
| `gpt-oss-20b-ctx32k` fails validation (`< 48/60`, format failure, or `include` bias `> 2`) | Search judge cannot be trusted for `BX-SE1a`/`BX-SE1b`/`BX-SE2` | Hard 60-paper validation gate (3-way agreement, 0 format failures, bounded `include` bias) stops before any search run; escalate to owner (`phi4:14b` or wait for Claude CLI) |
| Screening `v2` on 7B over-marks `unclear` on terse abstracts | Gold includes move to `uncertain` | Safeguard in prompt (`not_met` = explicit contradiction only; tightened `not_triggered`); `uncertain` goes downstream (`2a`) and is non-loss on `screening_include` up to the `<= 3` Include-gate cap; allow 1 prompt revision (`BX-SC2`) if needed |
| OpenAlex `search.semantic` rejects `primary_topic.subfield.id` server-side | HTTP 400 on subfield-filtered runs | Live probe during Step B5; automatic local fallback normalizing both sides of `doc["primary_topic"]["subfield"]["id"]` |
| Live OpenAlex results fluctuate vs frozen baseline or between runs | Noise in `search_precision` | Search `temperature=0`, same-session `BX-SE0` live control before `BX-SE1a`/`BX-SE1b`/`BX-SE2`, and `#43` spot-check; keep frozen search for all screening runs |
| Loop 1 infinite loop in `PROFILE=test` | `make test` hangs or fails `golden_run.json` | `list_screened_paper_keys` (`openalex_id` + normalized `doi`) + `last_new_papers_count == 0` stops Loop 1 immediately on duplicate fake results; explicit fake-LLM tests for all 3 stop conditions |

---

### Detailed Implementation Plan (Block B Steps B1–B7)

Each step ends with `make test`, `ruff check src tests eval`, `ruff format --check src tests eval`, and `docs/STATUS.md` + `docs/experiments_2b.md` updates. No code tour; explain only at marked learning points.

*   **Step B1 — S1 amendments, search judge & live-search eval scaffolding:**
    *   `eval/harness/search_judge.py` (Create): `gpt-oss-20b-ctx32k` + optional `claude` search judge, 60-paper validation (`>= 48/60`, `0` format failures, `|judge_includes - gold_includes| <= 2`, binary `include` `>= 52/60`), per-paper cache, token accounting, `#43` new-paper summary table.
    *   `eval/harness/topics.py`, `eval/gold_build/label_prepare.py`, `eval/harness/judge_clients.py`, `eval/harness/run.py`, `scoring.py`, `error_report.py`, `compare.py`, `records.py`, `eval/harness/adapters/phase1.py`, `Makefile` (Modify): move `paper_input_text` to `topics.py`, add `OllamaJudge.judge_with_usage`, `--run-search` (`RUN_SEARCH=1`), `--search-only` (`SEARCH_ONLY=1`), skip auto-score on unjudged live search, live `error_report.py::_search_section`, `Timings.search_s`, `.PHONY` targets (`eval-search-judge-validate`, `eval-search-judge`), `search_precision` enabled in `compare.py` (unpaired, skip `MIN_WIN_PAPERS`, `not measured` without live `search.json`), amended Include gate (`0` `exclude`/`failed`, `<= 3` `uncertain`; non-loss on `screening_include`), `correctness` active as guard for ingestion/PDF/document-processing/extraction changes and report-only only for search/screening changes, latency report-only.
    *   `tests/unit/eval/test_search_judge.py`, `test_reference_sync.py` (#47) (Create); update `test_compare.py`, `test_scoring.py`, `test_run_dry.py`.
    *   Cluster step: run `make eval-search-judge-validate` and confirm all gate bars pass before proceeding to search experiments.
    *   *Learning point:* how the 60-paper validation check (including `include`-rate bias) catches judge drift before trusting live `precision@10` numbers.
*   **Step B2 — Persistence (`screenings` & `extractions`, migration `0004`) & `store_node`:**
    *   `src/db/models.py`, `records.py`, `repository.py`, `memory_repository.py` (Modify: `0004` models/methods, `user_id` scoping, `InMemoryRepository` monotonic IDs & `user_id=1`); `src/db/migrations/versions/0004_screenings_extractions.py` (Create).
    *   `src/api/main.py`, `src/graph/state.py`, `src/graph/nodes.py`, `src/graph/graph.py`, `src/pipeline/ingestion/node.py`, `src/pipeline/extraction/node.py` (Modify): pass `review_id`, persist `screenings` (incl. `failed_papers`) after screening via `asyncio.to_thread`, write `paper_id` + `pdf_status` on both `paper` and `paper_info`, set `extraction_node` `current_step = "extraction"` with full provenance metadata, add `store_node` after `extraction_node` (mapping `not_found` → `not_reported` vs `missing`, setting `current_step = "completed"`).
    *   Tests: `tests/unit/test_store_persistence.py` (Create: append-only, latest-row rule, `not_reported` vs `missing`, review-independent fields, `user_id` scoping); `tests/integration/test_migrations_0004.py` (Create: `make integration` round-trip); update `tests/integration/conftest.py` (`LIBRARY_TABLES`), `test_duplicate_doi.py`, `test_duplicate_run.py`, `test_extraction_node.py`; regenerate `tests/fixtures/golden_run.json` if state keys change.
*   **Step B3 — Ingestion fixes (#40 PDF fallback, #34 missing `openalex_id`, #35 upsert duplicate):**
    *   `src/pipeline/ingestion/pdf.py` (Modify): `PDF_MAGIC = b"%PDF-"`, `get_openalex_pdf_candidates` (deleting `get_openalex_pdf_url`), `_CitationPdfParser(HTMLParser)`, `http`/`https` + redirect + size guards, browser headers.
    *   `src/pipeline/ingestion/node.py` (Modify): iterate up to 5 fallback candidates passing settings email/key; skip missing `openalex_id` (#34, setting `pdf_status` on both dicts).
    *   `src/db/repository.py`, `memory_repository.py` (Modify): merge duplicate `openalex_id`/DOI rows in `upsert_paper` (#35, deterministic sort, `_chunks.pop` & monotonic IDs).
    *   `src/llm/fake.py`, `tests/conftest.py` (Modify): replace `fake_pdf_url` / `get_openalex_pdf_url` monkeypatch with `fake_pdf_candidates`.
    *   `eval/gold_build/check_pdfs.py` (Create): measure retrievable PDFs on the 22 gold includes in a fresh temp dir with per-stage rescue counts (`BG3`, goal `> 15/22`).
    *   Tests: `%PDF-` rejection of fake PDF content-type, `html.parser` `citation_pdf_url` resolution + size/scheme guards, candidate ordering & 5-attempt cap, #34 skip (update `test_ingestion_node.py`), #35 merge (unit + `make integration`).
*   **Step B4 — Screening experiment `BX-SC1` (per-criterion + prompt `v2` + #37 `uncertain` downstream):**
    *   `src/pipeline/screening/screening_schemas.py`, `screening_agent.py`, `src/llm/prompts/screening.py`, `src/llm/settings.py`, `src/graph/nodes.py`, `src/api/main.py`, `eval/harness/adapters/phase1.py`, `src/pipeline/ingestion/node.py`, `src/pipeline/extraction/node.py`, `src/ui/app.py` (Modify).
    *   Tests: deterministic `derive_screening_decision` (all combinations + omitted-criterion guard), `v2` prompt rendering (`Sequence[str] | str`) + safeguard wording, `uncertain` flowing through ingestion & extraction, update `tests/fakes.py`, `tests/unit/eval/test_run_dry.py`, `tests/e2e/test_fake_pipeline.py`, `tests/integration/test_restart.py`, `test_prompts.py`, `test_phase1_adapter.py`, `test_run_status.py`.
    *   Cluster run (`SCREENING_PROMPT_VERSION=v2`) + `make eval-judge RUN=<id>` + `eval-compare TARGET=screening_exclude` + `experiments_2b.md` row `BX-SC1`. On `keep`, flip default to `"v2"`, update `eval/reference.json`, regenerate `golden_run.json`. *(Optional `BX-SC2` only if needed.)*
    *   *Learning point:* why placing per-criterion checks before the verdict and deriving the decision in Python breaks the 7B topical-fit bias.
*   **Step B5 — Search fixes (429 cap, #7 `subfield_id`, `temp=0`) & experiments (`BX-SE0`, `BX-SE1a`, `BX-SE1b`, `BX-SE2`):**
    *   Fixes: `OpenAlexClient` 429 retry cap (`max_retries=3` + backoff), `MAX_PAGES = 5` + `meta` null-guards, search `temperature=0`, optional `subfield_id` filter (#7, with live OpenAlex check + normalized local fallback), and `ResearchRequest`/`reviews.criteria`/`PipelineState`/`new_main.py`/`src/api/schemas.py`/`src/api/main.py`/`src/llm/fake.py`/`adapters/phase1.py` plumbing.
    *   `BX-SE0` (same-session live `v1` control, `SEARCH_ONLY=1` + `eval-search-judge`).
    *   `BX-SE1a` (`SEARCH_DEDUP=true`): post-filter DOI-version + normalized-title dedup (in-place replacement, `type == "article"` / `type_crossref == "journal-article"` + non-preprint venue); screen `SEARCH_ONLY=1` + `eval-search-judge` (`#43` spot-check) + `eval-compare TARGET=search_precision`.
    *   `BX-SE1b` (`SEARCH_ALL_LOCATIONS_PDF=true`): shared `best_pdf_url_from_work` helper across `api_client.py` & `agent.py`; screen `SEARCH_ONLY=1` + `eval-search-judge` (`#43` spot-check) + `eval-compare TARGET=search_precision`.
    *   `BX-SE2` (`SEARCH_PROMPT_VERSION=v2`): structured criteria-aware empirical synthetic abstract prompt `v2` via `new_main.py`; screen `SEARCH_ONLY=1` + `eval-search-judge` (`#43` spot-check) + `eval-compare TARGET=search_precision`. Promote keepers with full `RUN_SEARCH=1` + `eval-judge` run to update `eval/reference.json`.
    *   Tests: 429 retry cap (stubbed sleep), `MAX_PAGES`/null-meta, `subfield_id` normalization & filtering, dedup (versioned OSF DOI + identical title + journal tie-break + post-filter ordering), shared `best_pdf_url_from_work`, prompt `v2` rendering; update `test_restart.py` (`reviews.criteria`), `test_fake_pipeline.py`, `test_prompts.py`, `test_phase1_adapter.py`.
    *   *Learning point:* how duplicate removal and positive empirical framing move `precision@10` on semantic search.
*   **Step B6 — Loop 1 conditional re-search:**
    *   `src/llm/settings.py`, `src/api/schemas.py`, `src/api/main.py`, `src/graph/state.py`, `src/graph/nodes.py`, `src/graph/graph.py`, `src/pipeline/search/new_main.py`, `src/pipeline/search/agent.py`, `src/llm/prompts/search.py`, `src/ui/app.py` (Modify).
    *   Tests: `tests/unit/test_loop1.py` (Create: stops when `usable_included >= target_included`, stops at `max_search_iterations`, stops when `last_new_papers_count == 0`, skips already-screened papers by `openalex_id` AND normalized `doi` from `screenings`, does not count `uncertain` toward `target_included`, handles 0-excludes PDF-shortfall rewrite, sets `loop1_shortfall` in `pre_extraction_node` and appends in `store_node`); update `tests/e2e/test_fake_pipeline.py` and `tests/fixtures/golden_run.json`.
*   **Step B7 — Block B clean-up & closing docs:**
    *   Delete unused v1 prompt branches, rejected flags, and dead `_apply_programmatic_gatekeeping_firewall` + `_emit` (`src/pipeline/search/agent.py`).
    *   Write `eval/reports/2b_block_b.md`, `docs/reviews/2b_block_b_drift_check.md`, update `docs/notes/phase2b_explanations.md`, `docs/findings.md`, `docs/architecture.md`, `eval/README.md`, `docs/plan_v2.md`, `docs/STATUS.md`.

### Verification Plan (Block B)

*   **Unit & integration:** `make test`, `make integration` (`0004_screenings_extractions.py`, `screenings`/`extractions` round-trips, `user_id` scoping, #35 duplicate merge on Postgres), `ruff check src tests eval`, `ruff format --check src tests eval`.
*   **Search judge gate:** `make eval-search-judge-validate` passes `>= 48/60` agree, `0` format failures, `|judge_includes - gold_includes| <= 2`, and binary `include` agreement `>= 52/60` on the 60 gold screening papers before any search experiment runs.
*   **PDF fallback check:** `python -m eval.gold_build.check_pdfs` (fresh temp dir) reports `> 15/22` retrievable gold includes (`%PDF-` verified) with per-stage rescue breakdown.
*   **Cluster & S1:** `BX-SC1`, `BX-SE0`, `BX-SE1a`, `BX-SE1b`, `BX-SE2` complete with 0 failed calls, `#43` spot-check reviewed on newly judged search papers, `eval-compare` blocks logged in `docs/experiments_2b.md`, `eval/reference.json` updated on each `keep` (with `eval-judge` run and verified by #47 test), and `BG1`–`BG6` checked in `eval/reports/2b_block_b.md`.

--------------------------------------------------------------------------------

*Drafted with EGM*
