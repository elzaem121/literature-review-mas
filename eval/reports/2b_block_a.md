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
