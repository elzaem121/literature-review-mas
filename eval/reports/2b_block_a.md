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
| `faithfulness`, `correctness` | not measured at this step (no judge yet); see "Baseline faithfulness and correctness" below |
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

Status at the end of Step 5 (2026-11-29; later sections supersede this): the owner labelled the set and the two cluster
judges failed the gate on prompt v1. gpt-oss was later selected with prompt v2 ("Owner review" below), so
`eval/judge.json` exists and the baseline is scored.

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
*   The quote check first looked for the quote in any single chunk, instead of the design's `joined_runs`. Corrected
    on 2026-11-29: the quote may run across two chunks, and whitespace and line-break hyphenation are ignored (see the
    section "Quote check, adjudication and calibration_v2" below).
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
prompt for either. Repeat-run difference was not measured at this step (no judge selected; later 0, see below).

**gpt-oss setup.** At Ollama's default reasoning effort the first attempt stopped on item `i21` after 20 items: one
call used 8,794 completion tokens and the prompt guard raised. The 20 stored verdicts were deleted, and all 30 were
judged again with `reasoning_effort="low"` and `max_tokens=2048` (a longer answer is a format failure), set in
`judge_clients.py`. The prompt did not change, so this is not a prompt revision; the first attempt had produced no
result and no attempt file. phi4 is sent neither option.

**Not met at this step (superseded: G5 and G6 are met, see "Block A against its goals").** G5 and G6 (a calibrated faithfulness judge and baseline faithfulness) are not met. Judge 3 (Groq)
and judge 4 (the Claude CLI) are not built: S3 requires the owner to decide the call unit (Q7) first, and sending the
eval chunks to Groq, or running the Claude CLI over them, is the owner's call.

## Quote check, adjudication and calibration_v2 (A4, 2026-11-29)

The owner asked for four things before choosing between Groq, the Claude CLI and stopping; each is a row in
`docs/decisions.md`.

**1. Quote check fix; no new calls.** `squash` (`eval/harness/text.py`) ignores whitespace and every hyphen
character, so "capabil- ities", "capabil-\nities" and "capabilities" match; `quote_in_chunks` (`eval/harness/judge.py`) also lets a quote run from
one chunk into another (any two chunks, because page neighbours are not always adjacent in the context list). Gold
quote matching (`quote_on_page`) is unchanged. Re-scoring the stored v1 verdicts (`--rescore`, no calls) **changed no
number**: gpt-oss still has 4 quote flags and phi4 has 1. They are not hyphenation: i04, i14 (gpt-oss, and i14 for phi4)
are quotes spliced from separate passages (i04 skips "Please see reference 4 for details. Study population"), and i02,
i15 (gpt-oss) join two spans with "...". The prompt asks for one verbatim span, so these stay flags. Accepting
ellipsis-separated parts would not change any count either (checked, not implemented; the owner then decided to
accept spans, see "Owner review" below).

**2. Adjudication.** Three owner labels changed after both judges' verdicts were known: i20 supported to partial (201
against 200 in the text), i18 supported to unsupported (teenage against children aged 8-12), i16 supported to
unsupported (limitations not addressed). Originals are in `labels_original.csv`; reasons in
`eval/calibration/calibration_v1/adjudication.md`. Since these labels moved after the verdicts were seen,
`calibration_v1` is no longer an untouched test. Results with the fixed matcher, prompt v1 (no new calls; the two v1 attempt records in `eval/calibration/calibration_v1/` hold these re-scored numbers, 22/30 and 21/30, under the labels at that time, before i11 changed):

| Judge | Labels | Agree | Caught | Hard caught | Gate (agree / caught / hard) | Passed |
| --- | --- | --- | --- | --- | --- | --- |
| gpt-oss | original (12 unfaithful) | 19 / 30 | 11 / 12 | 8 / 9 | 26 / 11 / 8 | no |
| gpt-oss | adjudicated (15 unfaithful) | 22 / 30 | 14 / 15 | 10 / 11 | 26 / 14 / 9 | no (agreement only) |
| phi4 | original | 18 / 30 | 10 / 12 | 7 / 9 | 26 / 11 / 8 | no |
| phi4 | adjudicated | 21 / 30 | 13 / 15 | 9 / 11 | 26 / 14 / 9 | no (agreement and recall) |

With the adjudicated labels the 2x2 for gpt-oss is 8 / 7 / 1 / 14 (owner faithful then unfaithful, judge faithful then
unfaithful, in the order faithful-faithful, faithful-unfaithful, unfaithful-faithful, unfaithful-unfaithful), for phi4
8 / 7 / 2 / 13. Seven items still differ from both judges (split faithful against unfaithful): i11, i14, i15, i17, i21,
i27, i29. They are listed with the chunk passages in `<data>/labeling/calibration_v1/disagreements.md` for the
owner's review; no label was changed. Two notes: i14 differs only because both judges' quotes are spliced (the verdict
is `supported`); and i27 is a case where the owner's `partial` and the judges' `supported` differ on a real mismatch
(the value says smartphone use rose from 192 to 205 minutes; the chunk gives those figures for social media).

**3. Guideline and judge prompt v2.** The labelling guideline is in `eval/README.md` and the review page header. Prompt
v2 repeats it word for word and adds the atomic-claim step (split the value into numbers, names, populations and
measures; if any claim does not match, `partial`; a clearly implied claim counts as matched). Prompt SHA
`2fd3c44039761ec3c83d061697013993d5ca56bfa45e82e1e194dac6bb50166b`, recorded in `calibration_v2/meta.json` before any v2
label exists. The atomic-claim step is in the prompt only, not in the owner's guideline. A format check of v2 on three v1
items (not kept) gave valid JSON each time; prompt v2 has not been run on v1 beyond that, so as not to tune it on the
set it is not meant to be tested on.

**4. calibration_v2.** A new calibration-only run, `20261129T135205-phase1-k3-d0d2abd` (`phase1-k3`, top 3 chunks,
complete, 0 failed calls, 24/29 gold fields found). 20 items, none repeating a (paper, field, value) of v1: 11
natural (k3 run), 5 leave-one-out, 3 swaps, 1 number perturbation. The planned 2 swaps and 3 perturbations changed
because the k3 run has one value with a number to change, so leave-one-out and swaps took up the rest. The set is in
`<data>/labeling/calibration_v2/`. Gate on v2 (S3 formulas, n = 20): agree at least 18 of 20, catch 7/8 of the
unfaithful values, 4/5 of the hard ones; the labelled set needs at least 8 unfaithful and 5 hard unfaithful values.
The v2 result is not known: no judge has been run on it.

## gpt-oss with prompt v2 on calibration_v1 (A4, 2026-11-29)

Run after the owner chose not to label `calibration_v2` (kept, unused). **`calibration_v1` is both the development set
and the test set of prompt v2**: the prompt was written after the v1 verdicts were seen and three v1 labels were
adjudicated after they were seen (`docs/decisions.md`). So even a pass would have overstated agreement on new items.

`gpt-oss-20b-ctx16k`, prompt v2 (SHA `2fd3c440…`), `reasoning_effort=low`, adjudicated labels (15 unfaithful, 11 hard),
no format failures. Gate (n = 30): agree 26, caught 14, hard caught 9.

| Prompt | Agree | Caught | Hard caught | Passed |
| --- | --- | --- | --- | --- |
| v1 (re-scored, adjudicated labels) | 22 / 30 | 14 / 15 | 10 / 11 | no |
| **v2** | **23 / 30** | **13 / 15** | **9 / 11** | **no** (agreement and recall) |

2×2 (owner faithful / unfaithful by judge faithful / unfaithful): 10 / 5 and 2 / 13. Recall by kind: leave-one-out 1.0,
swap 1.0, perturbation 1.0, natural 0.6 (it was 0.8 with v1).

The 7 items where judge and owner differ: three are `supported` verdicts on values the owner labelled `supported`, flagged
`quote_not_in_context` (i04, i14, i17: elided or spliced quotes); two are values the owner labelled `partial` that the judge
called `supported` (i02, i27); i29 is `partial` and i11 `unsupported` on values the owner labelled `supported`. The two
`partial` values the judge missed are what cost the recall (13 / 15). If the three quote flags were not counted,
agreement would be 26 and recall would still be 13 / 15, so the gate would still fail. This is a description, not a
change: the quote check is as it was.

Prompt v2 improved agreement by one item and lost one catch. The stored attempt is
`eval/calibration/calibration_v1/gpt-oss-20b-ctx16k/2fd3c440….json`. This was the result at the first scoring; the owner then
reviewed the 7 disagreements and decided as below.

## Owner review of the 7 disagreements, and the judge selected (A4, 2026-11-29)

The owner reviewed i04, i14, i17, i11, i02, i27 and i29 and decided (rows in `docs/decisions.md`):

*   **i04, i14, i17**: the judge's verdict (`supported`) is the owner's. Its quotes are made of verbatim spans from the
    chunks (separated by an ellipsis, or two sentences with text between them), so the quote check now splits a quote at
    ellipses and at sentence ends and requires each span to be word for word in the chunks (`quote_in_chunks`). The three
    flags go away. A quote with a span that is not in the chunks is still flagged.
*   **i11**: the judge was right. The label changes from `supported` to `partial` (original kept in `labels_original.csv`;
    log in `eval/calibration/calibration_v1/adjudication.md`).
*   **i02, i27, i29**: the judge was wrong; the labels stay. They are two missed `partial` values (i02, i27) and one
    `partial` verdict on a `supported` value (i29).

Re-scored with no model call (`--rescore`), then `make eval-calibrate` with the stored verdicts (cache hits only), then
`REPEAT=1` (30 calls):

| Prompt | Agree (26 needed) | Caught (14 needed) | Hard caught (10 needed) | Format failures | Passed |
| --- | --- | --- | --- | --- | --- |
| gpt-oss v2, owner's review applied | **27 / 30** | **14 / 16** | **10 / 12** | 0 | **yes** |

2×2 (owner faithful then unfaithful, by judge faithful then unfaithful): 13 / 1 and 2 / 14. Recall by kind: leave-one-out
1.0, swap 1.0, perturbation 1.0, natural 0.6. Repeat-run difference: **0** of 30 items changed. `eval/judge.json` now names
`gpt-oss-20b-ctx16k` (identity `f38aa0c53da5+6ade43d4df82`), prompt v2 (SHA `2fd3c440…`), Ollama 0.40.14. Attempts counted: 3
(gpt-oss v1, gpt-oss v2, phi4 v1).

The owner's note said "13/15 unfaithful caught". With i11 set to `partial`, the owner-unfaithful count is 16 and the judge
catches 14 (i11 itself, which it called `unsupported`, is now a catch), so the table above is the record. The gate
(S3, n = 30, 16 unfaithful, 12 hard) is met on all three counts.

**Caveats the faithfulness numbers carry.**

1.  `calibration_v1` is both the development set and the test set of prompt v2: the prompt was written after the v1
    verdicts were seen, and four labels (i16, i18, i20, i11) were adjudicated after they were seen. The 27/30 overstates
    agreement on new items. `calibration_v2` (20 items) is built and unlabelled, kept unused.
2.  The four adjudications and the quote-rule change all moved the score toward the judge. Each is a decision row with
    the owner's reason.
3.  The judge is stricter than the owner on natural values: 2 of its 3 misses are faithful values called unfaithful.
    Its natural-value recall is 0.6, so the baseline rate below may understate faithfulness and may also miss some
    unfaithful values.
4.  A final check is planned for the end of Block C: one Claude Sonnet call per paper through the CLI confirms the
    baseline and final faithfulness numbers (`docs/plan_v2.md`, Block C).

## Baseline faithfulness and correctness (A5, 2026-11-29)

`make eval-judge RUN=20261127T160606-phase1-e7f7169` judged the saved baseline outputs (the outputs folder was already
committed and in sync with the data repository): 25 values (the gold fields the pipeline reported as found), 25
faithfulness calls and 25 correctness calls, 0 format failures. `make eval-score` wrote the two sections into
`eval/results/20261127T160606-phase1-e7f7169.json`.

| Field | Faithful (judge `gpt-oss-20b-ctx16k`) | Correct vs gold quote (uncalibrated) |
| --- | --- | --- |
| method | 4 / 6 | 1 / 6 |
| dataset | 4 / 4 | 1 / 4 |
| task | 5 / 6 | 1 / 6 |
| main_findings | 4 / 5 | 1 / 5 |
| limitations | 3 / 4 | 3 / 4 |
| **pooled** | **20 / 25 (80%)** | **7 / 25 (28%)** |

One of the 25 faithfulness verdicts is a `supported` verdict whose quote is not in the chunks; it counts as unfaithful
(`quote_not_in_context` = 1).

**Reading.** Of the 25 values the pipeline reported as found, 20 are backed by the chunks it was shown, so most reported
values are not invented. Yet only 7 match the gold quote. The gap fits findings F5 and F6: retrieval put the gold passage
in the 5 chunks for only 6 of 29 fields, so the model extracted something the chunks support but that is not the gold
answer. Faithfulness says the values are grounded; correctness says they are often not the right ones. Correctness has no
calibration against the owner and is reported as such. Both rates are measured on 25 values, so a pooled difference of
two or three values is within noise (the S1 rule for faithfulness is in `docs/designs/phase2b.md`).

## Block A against its goals

| Goal | Status |
| --- | --- |
| G1 no silent truncation | met (design Steps 1 to 3) |
| G2 one-command recovery after a pod restart | met (`make ollama-models`) |
| G3 one tested decision rule | met (`eval-compare`; settles #41) |
| G4 recorded latency budget | met: `latency_budget_s` 174.48 s (1.2 × 145.4 s); noise 0 on all metrics |
| G5 a calibrated faithfulness judge | **met with caveats**: `gpt-oss-20b-ctx16k`, prompt v2; 27/30 agree, 16 unfaithful and 12 hard unfaithful values, 3 judge attempts in all; development set equals test set |
| G6 baseline faithfulness and correctness | **met**: 20/25 faithful, 7/25 correct (uncalibrated) |

Judges tried: gpt-oss (prompts v1 and v2) and phi4 (prompt v1). Not built, and no longer needed: judges 3 (Groq) and 4 (the Claude CLI) and the Q7 call-unit decision; the judge call stays
one value per call.
