# Phase 2b — explanations

Plain-language notes after each block. Numbers and tables are in the block's report (`eval/reports/2b_block_a.md`).

## Block A — Setup and judges

Block A made Phase 2b measurable: before changing the pipeline, we needed a fair way to say "this change helped" and a
baseline to compare against.

### Prompts no longer get cut silently (A1)

Ollama cuts a prompt that is longer than the model's context window and says nothing. The Phase 2a baseline already ran
with a larger window, but the pipeline did not. Now the default model is `qwen2.5-coder:7b-ctx16k`, a copy of the base
model with `num_ctx` 16384 (made by `make ollama-models`). A run stops at the start if a model's context is too small,
and every call raises an error if its prompt plus answer fills the window. Ollama 0.40.14 hides a cut in an odd way (it
reports half the window), so the guard also compares the reported token count with the number of characters (finding
F12). After a pod restart on the cluster, `make ollama-models WHERE=cluster` brings the models back.

### One rule for "keep or reject" (A2, A3)

`make eval-compare` reads two runs and prints wins, losses, the gates and a verdict: `keep`, `reject` or `no change`. The
rule is written down once (S1 in `docs/designs/phase2b.md`), including the fix for backlog #41: gold excludes count too, and
losing a gold include is a gate. Two more cluster runs gave the latency budget (**174.48 s**, 1.2 times the slowest
run) and showed noise of zero: identical runs give identical scores, because `temperature=0`. So a single flip is a real
change.

### The faithfulness judge (A4)

"Faithful" means the chunks the model was shown support the value it extracted. A judge model reads one value and its
chunks and answers `supported`, `partial` or `unsupported`; `partial` and `unsupported` count as unfaithful. Because a
judge can be wrong, its verdicts are compared with your hand labels on 30 items first (the calibration set). The set mixes
real values with made-up ones: a value whose supporting chunks were removed, a value shown with another paper's chunks,
and a value with one number changed. The gate asks for 26 of 30 agreements and for catching nearly all unfaithful values.

What happened, in order:

1.  gpt-oss and phi4 (the two judges on the cluster, from model families that did not produce the extractions) both
    failed the gate on prompt v1: 19 and 18 of 30. Both were stricter than you.
2.  You fixed the quote check, wrote a labelling guideline (clearly implied meaning is `supported`; an inference leap or
    an added detail is `partial`), and changed three labels (i16, i18, i20). Judge prompt v2 repeats the guideline and adds
    a step that checks each claim in the value separately.
3.  gpt-oss with prompt v2 scored 23 of 30. You reviewed the seven disagreements: the judge was right on i11 (label
    changed to `partial`) and its three spliced quotes were fine (the quote check now accepts spans copied word for word).
    That gives **27 of 30**, 14 of 16 unfaithful values caught, 10 of 12 hard ones, no format failures, and the same
    answers on a second run. gpt-oss is the faithfulness judge.

**Read the number with its caveat.** The prompt was written after seeing the verdicts on the same 30 items, and four labels
moved after the verdicts were known, all toward the judge. So 27 of 30 is likely higher than the agreement on new items. A
second set of 20 items (`calibration_v2`) is built but you chose not to label it; it stays in the data folder (backlog
#48). The plan therefore asks for one check at the very end of Block C: Claude Sonnet, one call per paper, on the
baseline and the final outputs.

### The baseline numbers (A5)

The judge scored the 25 values the baseline reported as found: **20 of 25 faithful (80%)** and **7 of 25 correct (28%)**
against the gold quotes. In words: the model mostly writes things the chunks say, but retrieval gave it the gold passage
for only 6 of 29 fields (F5), so it often answers from the wrong passage. That is the work of Block C. Correctness has no
calibration, so treat its number as a rough guide (finding F13).

### What is in the repository

*   `eval/harness/judge.py`, `judge_prompts.py`, `judge_clients.py`, `families.py`: the judge step, prompts (with a SHA),
    the cluster client, and the rule that a judge may not share a family with the extractor.
*   `eval/harness/calibration.py`: builds a calibration set and scores a judge against your labels; `eval/calibration/`
    keeps one record per judge and prompt tried.
*   `eval/judge.json`: names the selected judge, its identity, prompt SHA and calibration result.
*   `eval/harness/adapters/phase1.py`: the `phase1-k2` and `phase1-k3` runs (top 2 and 3 chunks per field) that only feed
    calibration sets.
*   Your data folder holds the labels, the set pages and the judge verdicts; `make eval-sync` backs them up.

### What to do next

Run `make eval-sync`, then start Block C.

## Block C — Paper reading

Block C fixed the two biggest extraction problems from Phase 2a: retrieval missed 19 of 29 gold passages (F5), and the 7B model struggled to synthesize complete answers even when shown the exact gold passage.

### What changed and why

1. **Per-field evidence recording (`CF`):** Each extracted field now returns `status` (`found` / `not_found`), `value`, `block_id`, and a verbatim `quote`, verified deterministically by `has_evidence` (`src/pipeline/extraction/evidence.py`).
2. **Section-aware ingestion (`CHUNKER_VERSION="v2"`, migration `0003_chunk_sections.py`):** PyMuPDF now tags chunks with `section_title` and `section_role` (`front_matter`, `body`, `limitations`, `references`, `acknowledgements`, `appendix`), keeping appendices and post-reference `Limitations`/`Conclusion` sections intact while letting us strip noisy `references` and `acknowledgements`.
3. **3-tier subtractive 32k context + fast MoE extractor (`CX-M+FB`):** Instead of sending only top-5 RAG chunks per field, the pipeline sends the paper body in reading order (`Tier 1: no_refs` → `Tier 2: body_only` → `Tier 3: fields` fallback with `references`/`acknowledgements` excluded). Across downloadable screening-set gold includes, 15/16 (93.8%) fit Tiers 1–2 at 32k. Pairing this with `qwen3.6:35b-a3b-ctx32k` (thinking OFF via `EXTRACTION_REASONING_EFFORT=none`, 100% GPU at 22.2 GB) lifted `prompt_recall` from **10/29 → 29/29**, `faithfulness` from **20/25 → 29/30 (96.7%)**, `correctness` from **16/25 → 26/29 (89.7%)**, and `complete` from **5/25 → 19/29 (65.5%)** at **13.9 s/paper** (vs 125.9 s/paper with 27B thinking ON).
4. **Why we rejected Prompt `v3` (`CX-P3`) and hard evidence enforcement (`CX7`):** Prompt `v3` netted `+0` (`2W/2L`) on `complete` against the already-strong `v2-full` prompt and was reverted. Hard evidence enforcement (`CX7`) dropped **7 faithful** multi-block syntheses to catch **1 unfaithful** value (`net = -6`), so it was rejected — evidence stays recorded and verified (`73.3%` gold, `86.4%` unseen) without discarding faithful answers.
5. **Unseen papers & closing checks (`C7`–`C9`):** On 5 unseen open-access papers exercising all 3 tiers (`eval/results/20261204T152950-phase1-1146c11.json`), the promoted defaults hit **21/22 (95.5%) faithfulness**, **19/22 (86.4%) verified evidence**, and **12.7 s/paper**. Loop 2 (`C8`) was not triggered (`29/29` found). Temporary diagnostic adapters (`oracle`, `full-think`, `placebo`), the `backfill` command, and unkept settings were deleted (`C9`). Full numbers: `eval/reports/2b_block_c.md`.

### Open caveat & next step

The one-time Claude Sonnet confirmation (`eval/harness/confirm.py`, `make eval-confirm`) ran on 2026-12-05. Sonnet agreed with the judge on 24/30 (80.0%) of the final reference's values, exactly at the bar, and on 18/25 (72.0%) of the baseline's. Sonnet is the stricter reader: 5 of the 6 disagreements are the judge saying `supported` where Sonnet says `partial`, so read the judge's 96.7% as an upper bound (Sonnet: 83.3%). Next up: lightweight Block B (Paper selection) design and implementation.
