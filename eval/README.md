# Evaluation harness

Measures the pipeline against a hand-checked gold set: screening, search precision@10, retrieval recall and extraction
field status. The design, the metrics and the reasons for every choice are in `docs/designs/eval.md`; this file is the
how-to. Commands run from the repository root.

## What is committed where

| What | Where | Why there |
| --- | --- | --- |
| Topic configs (question, min year, yes/no checks) | `eval/topics/*.json` | One source for the labeling prompt and the screener's criteria |
| Frozen search, candidate pools, gold labels, labeling prompts, provenance | `eval/gold/v0/` | They define the gold set; titles and abstracts come from OpenAlex (CC0), extraction gold holds one-sentence quotes only |
| One results file per run | `eval/results/<run_id>.json` | Scores, timings and provenance of a run |
| PDFs, page text, raw run outputs, labeling work files | the **eval data folder** (`EVAL_DATA_DIR`), outside this repository | Full text and bulky files must not enter this public repository |

`eval/snapshots/v1/` holds the old v1 search results; they are kept for history and are not used by gold set v0.

## One-time setup: the eval data folder

1. Create a **private** GitHub repository for the backup (for example `literature-review-eval-data`).
2. Clone it outside this repository, for example `~/eval-data`.
3. Set `EVAL_DATA_DIR=~/eval-data` in `.env` (see `.env.example`). Only eval commands read it.

The folder holds `pdfs/`, `pages/`, `outputs/<run_id>/` and `labeling/`. `make eval-sync` commits everything in it
and pushes. Run it after every build step or run that writes to the folder; the commands print a reminder.

Live commands also need Ollama serving the configured models and `OPENALEX_EMAIL` set. `claude` (Claude Code) must be
on the path for the labeling steps.

## Build the gold set

`python -m eval.gold_build <step>`. Steps run in this order. **Human** marks the steps you do by hand.

| # | Step | What it does |
| --- | --- | --- |
| 1 | (manual) | Finalize `eval/topics/*.json`. The search adds the `yes` statements to its query, so change them before step 2 or not at all |
| 2 | `freeze_search --topic <id>` | Runs the Phase 1 search once and writes `eval/gold/v0/<topic>/search.json`. Refuses when the query expansion fell back to the raw question: run it again. Never overwrites; delete the file to freeze again |
| 3 | `build_pool` | Writes `pool.json` per topic (search output, plus the v1 link list for topic 1, read from git history). Unresolved links are listed: add them by hand to `eval/gold/v0/t1_social_media/link_list_manual.json` (URL to OpenAlex id) and run again after deleting the pool. `build_pool --extend <topic>` appends the next results of the same query |
| 4 | `label_prepare` | Writes one title-and-abstract file per pool paper, and the prompt and schema, into the data folder; writes `eval/gold/v0/labeling_prompt.md` |
| 5 | `label_run --model <id>` | One headless `claude -p` call per paper, from inside the inputs folder. Pass the pinned model id (for example `claude-opus-5-5`); it stops if another model answered. A stopped run continues where it ended |
| 6 | `label_import` | Turns the answers into gold records, source `model`. Only adds papers without a record |
| 7 | `select_sets` | Chooses the 20-paper screening set per topic from a seed (`--seed`, default 2026). `--needs-extension` lists topics under 8 gold includes; fix those with `build_pool --extend <topic>`, then repeat steps 4-6 and 7 |
| 8 | `blind_sample` | **Human:** writes `labeling/blind_sheet.csv` in the data folder: 7 papers per topic, shuffled. Fill each check column with `yes`, `no` or `not_stated` **without looking at the model's answers** |
| 9 | `compare` | Counts agreement per topic and check into `provenance.json`. For each check with 2 or more disagreements in a topic it writes `labeling/escalation_sheet.csv` |
| 10 | `escalation_import` | **Human first:** fill the `answer` column of the escalation sheet (about 20 minutes; empty rows count as not reached). Then run: confirmed answers become `model_verified`, changed ones `human`, decisions are derived again, the log is written |
| 11 | `extraction_prepare --model <id> --paper <key> ...` | Downloads each chosen paper's PDF, stores page text and hash, asks Claude to pre-fill fields with page and quote, and checks every quote is on its page. Failures are listed: run the step again. Choose 3 gold-include papers each from topics 1 and 2 |
| 12 | `extraction_verify` | **Human:** writes `labeling/extraction_sheet.csv`. Mark each row `ok` or `wrong` against its quote and page. Then `extraction_verify --import` writes `extraction.json` (`wrong` rows are dropped) |
| 13 | `validate` | Checks sizes, mix, derived decisions, sources, duplicate studies, quotes and PDF hashes. Exits non-zero on any problem |

Sheets that a human fills are never overwritten: move a sheet away to write it again. Commit `eval/gold/v0/` after
`validate` passes, then run `make eval-sync`.

## Check truncation, then run the baseline

```bash
python -m eval.harness.truncation_check     # compares Ollama's prompt token count with the model family's tokenizer
make eval-run                               # ADAPTER=phase1 by default
make eval-run PAPERS=unseen                 # 5 unseen open-access papers (skips screening; uses saved PDFs)
make eval-run RETRIEVAL_ONLY=1              # context builder only on the 6 gold papers, no Ollama calls
make eval-score RUN=<run_id> [JUDGE=<judge_id>]  # re-score saved outputs; also writes errors.md for complete runs
make eval-compare CAND=<run_id> TARGET=<metric> [BASE=<run_id>] [JUDGE=<judge_id>]  # decision rule S1 (`TARGET=complete` allowed per amendment i)
make eval-compare CAND=<run_id> FIX=1 [BASE=<run_id>] [JUDGE=<judge_id>]            # guarded fix verdict (accept fix / reject)
python -m eval.harness.enforce <run_id>     # offline evidence enforcement derived run (C6 / CX7)
python -m eval.harness.context_tools compare <run_id> [--base <run_id>]   # offline prompt_recall, block equality and tokens
python -m eval.gold_build.check_sections_tokens [--verbose]               # offline v2 section parsing, 3-tier 32k fit, strict 29/29 prompt_hit
python -m eval.gold_build.includes_text [--no-write-unseen]               # freeze screening-set gold includes, Tier 1/2/3 fit report, write unseen.json
python -m eval.gold_build.check_pdfs                                      # BG3: retrievable PDFs of the 22 gold includes by stage, fresh temp dir (network, no model)
make eval-judge RUN=<run_id> [JUDGE=<judge_id>] [CORRECTNESS_ONLY=1]      # judge saved outputs (cluster port-forward needed; a key already judged in any run is reused, earliest run wins)
make eval-confirm RUN=<run_id>              # Claude Sonnet CLI faithfulness confirmation (1 call/paper; needs owner approval)
make eval-run RUN_SEARCH=1                  # also run the live search per topic (writes search.json; judge new papers next)
make eval-run SEARCH_ONLY=1                 # live search only, about a minute: no screening, no extraction
make eval-search-judge-validate [SEARCH_JUDGE=claude]   # 60 gold screening papers; the gate before any search run is judged
make eval-search-judge RUN=<run_id> [SEARCH_JUDGE=claude]   # judge a live search's new top-10 papers (cached), print the #43 table
make eval-sync
```

`truncation_check` runs the largest extraction-gold paper. On 2026-11-27 it reported truncation (8,860 tokens needed,
2,050 seen), so every eval run, including the baseline, uses a derived model with an explicit context length:

```bash
make ollama-models WHERE=local              # pulls the base model, creates qwen2.5-coder:7b-ctx16k
python -m eval.harness.truncation_check     # now reports truncated: False
```

`qwen2.5-coder:7b-ctx16k` is the default for search and screening; `qwen3.6:35b-a3b-ctx32k` (thinking OFF via `EXTRACTION_REASONING_EFFORT=none`, `CONTEXT_FULL_BODY=true`) is the default for extraction (promoted by `CX-M+FB`). Every run
checks that each role model sets a `num_ctx` of at least `MIN_CONTEXT_LENGTH` and stops with a message if not. The check
reads the model's own Modelfile, so it cannot see a server-wide `OLLAMA_CONTEXT_LENGTH`: on a server that sets one, the
check fails although the context is large enough; set `MIN_CONTEXT_LENGTH=0` there.

### Run on the university cluster's Ollama

The cluster's Ollama (namespace `mas-project`, service `ollama-service`, one NVIDIA A100 GPU) gives the same scores as
the laptop and runs the eval in minutes instead of hours; it is the reference for Phase 2b. Connection setup is in
`deploy/NOTES.md`. For the eval:

```bash
# Terminal 1: keep open. Local port 11435, because a local Ollama usually holds 11434.
kubectl port-forward svc/ollama-service 11435:11434 -n mas-project

# Terminal 2: pull the base model, check its pinned digest, and create the 16k model on the cluster.
# Do this again after every pod restart: the deployment has no storage volume, so pulled models are lost.
# It prints "nothing to do" when the model is already there.
make ollama-models WHERE=cluster

# Run the eval against the cluster. Set the URL for this command only; do not change .env.
OLLAMA_BASE_URL=http://localhost:11435/v1 make eval-run
```

The first call after a pod restart takes over a minute while the model loads into GPU memory. The cluster GPU is
shared, so timings can vary.

`make eval-run` sets `REPOSITORY_BACKEND=memory`, so it never touches the paper library. It checks that every model
answers, screens the screening set twice, retrieves and extracts the extraction-gold papers, saves every output to
`<EVAL_DATA_DIR>/outputs/<run_id>/` and writes `eval/results/<run_id>.json`. A run that loses Ollama partway is marked
`incomplete` and is not scored. Re-scoring after correcting a gold label needs no model call, and gives the same file
for the same outputs and gold set.

## Judge calibration (Block A, `docs/designs/phase2b.md` A4)

The faithfulness judge is scored against your labels before its numbers are used. A set lives in
`<EVAL_DATA_DIR>/labeling/<set>/`: `calibration_v1` (30 items, from the `phase1-k2` run and the baseline) and
`calibration_v2` (20 items from the `phase1-k3` run, none repeating a v1 value; built, unlabelled, unused). Every command takes `--set`
(`SET=` in the make target) to pick one. `eval/judge.json` names the selected judge (`gpt-oss-20b-ctx32k`, prompt v3).

```bash
python -m eval.harness.calibration build --set <set> --natural-run <run> --leave-one-out-run <run> [...] --swap-run <run> --perturbation-run <run>   # once; refuses to overwrite
python -m eval.harness.calibration status --set <set>   # after labelling: counts, and whether a top-up is needed
python -m eval.harness.calibration top-up N --set <set>   # N more items, if status asks for them; label the new rows too
make eval-calibrate JUDGE=gpt-oss-20b-ctx16k SET=<set> [NO_SELECT=1]  # one candidate judge at a time (cluster port-forward; NO_SELECT keeps eval/judge.json unchanged)
make eval-calibrate JUDGE=<selected> SET=<set> REPEAT=1  # once, for the selected judge: the repeat-run difference
python -m eval.harness.judge --rescore <prompt_sha> --judge <id> --set <set>   # score stored verdicts again: no model call
```

Open `items.html` to read each item and fill `labels.csv`, one row per `item_id`. `label` is `supported`, `partial` or
`unsupported`, judged from the chunks shown and nothing else (not the paper's title, not what you know of the paper).
The labelling guideline (also in judge prompt v2):

*   `supported`: the chunks state the value, or its meaning is clearly implied by what they say.
*   `partial`: reaching the value needs an inference leap, or the value adds a detail (such as a number, name, scope or
    qualifier) that the chunks do not give.
*   `unsupported`: the chunks do not address the value, or they contradict it.

Put `yes` in `uninformative` for a generic value such as "empirical study": it counts as faithful. `note` is free text.
A run is refused while any label is empty. `key.json` (each item's kind) is the answer key: do not open it before you
finish.

## Tests

`make test` covers the scoring, validation and build logic on the fake surface and fixtures in `tests/fixtures/eval/`
(`tests/unit/eval/`). There are no live evals in CI.
