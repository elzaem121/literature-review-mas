# Phase 2b Block A report

Written during Block A (2026-11-28); each section is added by its design step. Design:
`docs/designs/phase2b.md`, Part 2. The rules the numbers follow are S1 (decision rule) and S2 (latency budget).

## Latency budget and noise (A3, design Step 4)

Three cluster runs of the `phase1` adapter, all with `qwen2.5-coder:7b-ctx16k` for the three roles, `num_ctx` 16384,
Ollama 0.40.14, gold version `v0`. The two new runs were made after the A1 fix, back to back, after one warm-up call
(0.4 s, so the model was already loaded). All three are `complete` with 0 failed calls.

| Run | Role | Screening pass 1 / pass 2 (s) | Screening per paper (s) | Retrieval + extraction per paper (s) | Latency estimate (s) |
| --- | --- | --- | --- | --- | --- |
| `20261127T160606-phase1-e7f7169` | baseline | 106.1 / 102.3 | 1.74 | 7.41 | 145.4 |
| `20261128T210403-phase1-426bc0d` | new run 1 | 73.2 / 70.6 | 1.20 | 7.73 | 135.1 |
| `20261128T214017-phase1-426bc0d` | new run 2 | 103.4 / 103.8 | 1.73 | 5.22 | 123.2 |

**Budget.** `latency_budget_s` = 1.2 × 145.4 s = **174.48 s**, written with the three run IDs (`latency_runs`) to
`eval/reference.json`. The estimate formula and its fixed 27.9 s search part are in S2.

**Model identity.** Both new runs report the same identity, `qwen2.5-coder:7b-ctx16k` =
`dae161e27b0e+b3273d3b96d4`, and Ollama 0.40.14. The baseline results file records neither (it was made before the
provenance fields of A1), so `eval-compare` against it prints the warning "Ollama version unrecorded vs 0.40.14". The
baseline's role models have the same name and `context_length` 16384, but its model identity and Ollama version are
not proven by the file.

**Noise.** `make eval-compare ... TARGET=extraction_found` on the three pairs (new 1 vs baseline, new 2 vs baseline,
new 2 vs new 1):

| Metric | Largest wins + losses between two runs |
| --- | --- |
| `screening_include` | 0 |
| `screening_exclude` | 0 |
| `retrieval_recall` | 0 |
| `extraction_found` | 0 |
| `faithfulness`, `correctness` | not measured yet (no judge) |
| `search_precision` | not measured until Block B |

Every pair has verdict `no change`, every gate passes (0 newly missed gold includes, 0 failed calls in both runs,
latency 135 s and 123 s against the 174 s budget). Within each run, the screening flip count (pass 1 against pass 2) is 0, as in
the baseline. The saved outputs of the runs are different files (timings differ), but every screening decision, every
retrieved top-5 and every `found` status is the same.

**Tripwire (A3).** Not tripped: no gold-include flip, and wins + losses is 0 on every metric (the threshold is 2). No
`decisions.md` row is needed; the noise is reported only.

What this does and does not show: the model's answers did not change between three runs on this gold set, so the
decision rule's threshold of 2 is not being set against any observed noise yet. Latency did vary, by 18% between the
fastest and slowest estimate (123.2 to 145.4 s); the 20% margin covers that spread, and the slowest run is the baseline
itself. The faithfulness judge's repeat difference (S3) is measured in Step 5.

## Judge build and calibration set (A4, design Step 5)

Status (updated 2026-11-29): the owner labelled the set; the two cluster judges were scored and both failed the gate.
There is no `eval/judge.json` and no baseline faithfulness number yet. The next judge in the S3 order (Groq) needs the
owner's Q7 decision first.

**Judges pulled** (cluster Ollama 0.40.14; the slice is 40,192 MiB and qwen used 8,740 MiB before the pulls, so about
31 GB was free). `make ollama-models WHERE=cluster` created both derived models; the base digests are pinned in
`eval/ollama/models.txt`.

| Judge | Base digest | Size on disk | GPU memory loaded at `num_ctx` 16384 (qwen evicted) | Fits |
| --- | --- | --- | --- | --- |
| `gpt-oss:20b-ctx16k` | `f38aa0c53da5` | 13 GB | 14.5 GB | yes |
| `phi4:14b-ctx16k` | `ac896e5b8b34` | 9.1 GB | 22.1 GB | yes |

Memory was read with `nvidia-smi` in the pod. Both fit, so no judge was skipped for memory. The base tags exist in the
Ollama library (`gpt-oss:20b`, `phi4:14b`). `OLLAMA_MAX_LOADED_MODELS=1`, so loading a judge evicts qwen; the eval's
one-token precheck reloads qwen before any timed run.

**Calibration run.** `20261128T215416-phase1-k2-8b88c65` (adapter `phase1-k2`, top 2 chunks per field; calibration-only,
not an experiment, not compared). `complete`, 0 failed calls. Against the baseline it shows what fewer chunks do:
retrieval recall@5 falls from 6/29 to 3/29 (only two chunks are kept) and `found` from 25/29 to 17/29 gold fields. The
working tree had the new adapter uncommitted when the run started, so its `git_commit` (`8b88c65`) is the parent.

**Calibration set** (`<data>/labeling/calibration_v1/`, 30 items, seed 20261128): 16 natural values from the k2 run,
6 leave-one-out (gold quote removed from the chunks, from the baseline and the k2 run), 4 swaps (a baseline value with
another paper's chunks) and 4 number perturbations of baseline values with their own chunks. No item pairs a
baseline value with its own unchanged baseline chunks. Ids `i01` to `i30` follow a seeded shuffle. The owner's sheet
shows no kind or source. The largest item has 27.7k characters of chunks, so every judge call fits in `num_ctx` 16384.

**Judge prompt frozen:** version `v1`, SHA `8383188636fd60573410642a712b4ab09886f7b05a1557644304a1767caacf94`
(also in `meta.json`), recorded before the owner's labels exist.

**Format check before labels.** One `gpt-oss:20b-ctx16k` pass over three calibration items (no labels involved, results
not kept) gave valid JSON each time in 5 to 13 s per call. This shows the format works with Instructor's JSON mode;
it says nothing about agreement. `phi4` has not been run.

**Deviations from the design text** (the design section is amended to match):

*   `rebuild_context` lives in `eval/harness/text.py`, not `judge.py`; `judge.py` imports it, which avoids an import
    cycle with `calibration.py`.
*   The quote check looks for the quote in any single chunk. The design said `joined_runs`; the judge sees the chunks
    as separate blocks, so a quote spanning two blocks is not a verbatim span of what it saw.
*   Leave-one-out removes only the chunks that hold the start or the end of the gold quote (in rank order), not
    every chunk up to them, so the rest of the context stays natural.
*   Added: `items.html` (the page the owner reads), `meta.json`, and `calibration status` (counts and the top-up
    size).

## Calibration results (A4, design Step 5)

The owner's labels: 18 `supported`, 9 `partial`, 3 `unsupported` (12 unfaithful, 9 of them hard, none marked
uninformative). Gate (S3, n = 30, u = 12, h = 9): agree on at least 26, catch at least 11 of 12 unfaithful, catch at
least 8 of 9 hard. Two judges and one prompt each were tried (prompt `v1`, SHA `83831886…`, unchanged). Attempt files:
`eval/calibration/<judge_id>/<prompt_sha>.json`.

| Judge | Agree (26 needed) | Caught (11 needed) | Hard caught (8 needed) | Format failures | Passed |
| --- | --- | --- | --- | --- | --- |
| `gpt-oss-20b-ctx16k` (`f38aa0c53da5+6ade43d4df82`) | 19 / 30 | 11 / 12 | 8 / 9 | 0 | no |
| `phi4-14b-ctx16k` (`ac896e5b8b34+13cb41fd3136`) | 18 / 30 | 10 / 12 | 7 / 9 | 0 | no |

2×2 table (owner in rows, judge in columns):

| | gpt-oss: faithful | gpt-oss: unfaithful | phi4: faithful | phi4: unfaithful |
| --- | --- | --- | --- | --- |
| Owner faithful (18) | 8 | 10 | 8 | 10 |
| Owner unfaithful (12) | 1 | 11 | 2 | 10 |

Recall of unfaithful values by kind: gpt-oss leave-one-out 1.0, natural 0.75, perturbation 1.0, swap 1.0; phi4
leave-one-out 0.5, natural 0.75, perturbation 1.0, swap 1.0.

**Reading.** Both judges catch most unfaithful values (gpt-oss clears the recall gates) but fail on agreement because
they call 10 of the owner's 18 faithful values unfaithful. For gpt-oss, 7 of those are `unsupported` verdicts and 3 are
`supported` verdicts whose quote is not verbatim in the chunks (`quote_not_in_context`). For phi4, 8 are `partial`
and 1 is `unsupported`, and 1 is a quote flag. Neither judge had a format failure, so the revision rule (S3) allows no second
prompt for either. Repeat-run difference was not measured (no judge selected).

**gpt-oss setup.** At Ollama's default reasoning effort the first attempt stopped on item `i21` after 20 items: one
call used 8,794 completion tokens and the prompt guard raised. The 20 stored verdicts were deleted, and all 30 were
judged again with `reasoning_effort="low"` and `max_tokens=2048` (a longer answer is a format failure), set in
`judge_clients.py`. The prompt did not change, so this is not a prompt revision; the first attempt had produced no
result and no attempt file. phi4 is sent neither option.

**Not met so far.** G5 and G6 (a calibrated faithfulness judge and baseline faithfulness) are not met. Judge 3 (Groq)
and judge 4 (the Claude CLI) are not built: S3 requires the owner to decide the call unit (Q7) first, and sending the
eval chunks to Groq, or running the Claude CLI over them, is the owner's call.
