# Phase 2b — Block C (Paper reading): design draft

*   **Owner and author:** Mohamed Elsayed ("the owner" below)
*   **Status:** Draft
*   **Date:** 2026-11-30
*   **Predecessor:** [Block C concepts brief](2b_block_c_concepts_brief.md); owner decisions 1 to 25 there, recorded in
    [decisions.md](../decisions.md) when this design is committed
*   **Target:** a new Part 3 of [phase2b.md](../designs/phase2b.md), after Block A. The shared rules S1 to S3 stay in
    Part 1; the changes this block makes to them are dated amendments there.

--------------------------------------------------------------------------------

## Overview

Block C works on paper reading: how a paper's text is cut into chunks, which chunks reach the extraction prompt, and
what the extraction model returns for each field ([plan, Block C](../plan_v2.md#block-c--paper-reading)).

The Phase 2a and Block A measurements show that the answer is usually not in front of the model. On the reference run
the gold quote is somewhere in the extraction prompt for 10 of 29 gold fields. When it is there, 5 of 9 judged values
are correct; when it is not, 2 of 16 are. The block therefore:

1.  **Builds the measurement first** (scaffolding): a record of exactly what the extraction model was shown, a metric
    computed from it, and the evidence (chunk, page, quote) for each reported value. The scaffolding must reproduce
    10/29 on the reference run before any experiment counts.
2.  **Runs two diagnostics** that never move the reference: an oracle run, where the gold chunk is put into each
    field's context, and a full-paper run, where every paper that fits in 32k tokens is sent whole. Together they show
    how much is lost to retrieval and how much to extraction, and so which experiments are worth running.
3.  **Fixes the output format:** the model reports a status, a block and a quote per field (a guarded fix), so every
    later experiment is measured in the final format.
4.  **Measures the noise of a prompt change** with one placebo run.
5.  **Runs 4 to 5 single-change experiments**, chosen from the diagnostics, each kept or rejected under the decision
    rule ([S1](../designs/phase2b.md#s1-decision-rule)).
6.  **Checks the result** on a few unseen papers and with one Claude Sonnet confirmation.

## The Problem

**The passage that holds the answer does not reach the model.** Retrieval asks one keyword-list query per field and
keeps the 5 closest chunks of 1,200 characters. For 21 of the 23 fields it misses, the chunk with the gold quote ranks
below 10th; on the 59-page paper it ranks 35th to 152nd of 168. 11 of the 23 misses are quotes on pages 1 and 2, the
abstract and introduction. 182 of the 406 chunks are longer than the embedder's 256-token input, so their ends are
never embedded, although only 1 gold quote starts in such an end.

**Even with the passage present, extraction is often wrong.** 4 of the 9 judged values whose gold passage was in the
prompt do not match the gold. The prompt also works against wider context: it tells the model to use "only the
limitations-related chunks" for limitations (`src/llm/prompts/extraction.py:129`).

**The output cannot be checked.** The model returns one string per field, with no status and no pointer to the text it
used. Retrieval returns chunk texts only (`search_chunks`), so the page of a value can only be guessed by text lookup.
The plan requires that every `found` value has an evidence chunk.

**The current metrics cannot measure the changes this block needs.** Retrieval recall@5 counts a quote only in the
field's own top 5, but the model sees all fields' chunks: the per-field count is 6/29, the prompt holds 10/29. Pinning
pages or sending the whole paper raises "in the prompt" by construction, so it has to be read with correctness and
latency. Nothing records the context that was sent; the judge rebuilds it from `retrieval.json`, which cannot describe
pinned pages or a whole paper. A context change re-rolls every value at temperature 0, and the noise of such a change
has never been measured.

**The margins are small.** The latency budget (174.48 s) leaves about 2.9 s per paper for any added retrieval or
extraction work. There are 29 gold fields on 6 papers, and the 59-page paper holds 5 of them, so a net gain of 2 can
come from one paper.

## Goals

Each goal is checked at the end of Block C. Metric names refer to the S1 table as amended by this block.

*   **CG1. The measurement reproduces the reference.** Every eval run writes, per paper, the context the extraction
    model was sent. The new metric `prompt_recall` ("gold quote anywhere in the prompt") reads it and gives 10/29 on
    the reference run `20261127T160606-phase1-e7f7169`. Re-scoring the reference changes no other number, and the
    judge, reading the new record, makes no new calls for it (same cache keys).
*   **CG2. The diagnostics are measured and read by a rule written before they run.** The oracle and full-paper runs
    are scored and judged; their reading rules are in `decisions.md` before each run; their results choose the
    experiment queue.
*   **CG3. More answers reach the prompt, and more are right.** The final reference has `prompt_recall` above 10/29,
    reached by kept experiments (S1, each keep with wins from at least 2 papers), and correctness above 7/25, read
    beside `prompt_recall`. Correctness is the block's real target. It stays report-only in S1 and uncalibrated, so it
    is a block goal, not a metric an experiment is kept on.
*   **CG4. Faithfulness above the baseline.** The final reference's faithful share of reported `found` values, by the
    calibrated judge, is above the baseline's 20/25, and `faithfulness` is not worse than the frozen baseline under S1.
    Correctness is reported beside it.
*   **CG5. Every `found` value has evidence.** Each value the final pipeline reports `found` carries a chunk, a page and
    a quote, stored in the `extractions` table with `model` and `prompt_version`; the share of quotes found word for
    word in the sent context is reported.
*   **CG6. One run within the latency budget.** One cluster eval run of the final configuration stays within
    174.48 s under the S2 formula, using the reference run's screening time (decision 20).
*   **CG7. The result holds outside the gold set and with a second judge.** A faithfulness check on about 5 unseen
    papers is reported, and Claude Sonnet agrees with the selected judge on at least 80% of the final reference's
    fields.

If a goal is not met, the block's report says why, and the block closes on that record (plan rule).

## Non-Goals

*   **Heavy retrieval work:** a cross-encoder reranker, contextual retrieval and HyDE (backlog #52 to #54, latency).
*   **Embedders other than `bge-small-en-v1.5`,** and the vector-column migration a 768-dimension model would need. The
    embedding benchmark stays in Block D.
*   **Re-chunking:** token-based chunking, overlap and section-aware retrieval (backlog #32). Token chunking returns
    only if the oracle run shows misses at chunk boundaries.
*   **The generation-model benchmark** (Block D), and new derived models other than the 32k extraction and judge models.
*   **A `pages` table** (backlog #28): page text is rebuilt from the chunks, which partition each page.
*   **More extraction gold, and calibrating the correctness judge** (backlog #49). Correctness stays uncalibrated.
*   **Screening, search and ingestion changes** (Block B).
*   **Changing the shared cluster Ollama deployment** (unchanged from Block A).

## Critical User Journeys (CUJs)

### CUJ 1: Run a Block C experiment

*   **Given**: the reference run in `eval/reference.json` has `context.json` and judgments; the experiment's row in
    `docs/experiments_2b.md` names its target metric and its one changed setting.
*   **When**: the owner runs `make eval-run` with the setting changed (`.env` or the environment), then
    `make eval-judge RUN=<id>` and `make eval-compare CAND=<id> TARGET=<metric>`.
*   **Then**: the comparison prints wins and losses per metric with the papers the target wins come from, the gates
    and a verdict (`keep`, `reject`, `no change`). The run's provenance records every context setting, so the row
    shows what changed.

### CUJ 2: Accept the evidence fix

*   **Given**: the owner has written the evidence prompt; the run reports a block and a quote per `found` value.
*   **When**: the owner runs `make eval-compare CAND=<id> FIX=1`.
*   **Then**: the verdict is `accept fix` when no gate fails and no guard is worse; no target win is needed. The run
    becomes the reference.

### CUJ 3: Read a diagnostic

*   **Given**: the reading rule for the diagnostic is in `docs/decisions.md`.
*   **When**: the oracle, full-paper or placebo run is scored and judged.
*   **Then**: its `experiments_2b.md` row says "diagnostic, not compared"; the reference does not move; the row applies
    the reading rule and names the experiments it adds to or removes from the queue.

## Technical Plan (Architecture)

### How the pieces fit

```text
                    pipeline (src)                                   eval harness (eval/harness)
 chunks (repository) ──► context builder ──► blocks ──► render ──► extraction LLM
   list_chunks           (C1: settings      (id, section,  prompt      │
   rank_chunks            pin, dedup,        page, ordinal, v1 or v2   ▼
                          queries, hybrid,   text)                 values (+ evidence, C5)
                          embedder)            │                       │
                                               │                       ▼
                                               │                   store node ──► extractions table (C5)
                                               ▼
                   adapter "pipeline" writes context.json, retrieval.json, extraction.json
                   diagnostic adapters (oracle, full-paper, placebo) change the blocks, reuse render
                                               │
                         scoring: prompt_recall, recall@5 ◄──┤──► judge: chunks = block texts (S3)
                         compare: S1 as amended (C2)
```

The context builder is the one place that decides what the extraction model reads. It replaces
`retrieve_field_chunks` and the chunk rendering in `src/llm/prompts/extraction.py`; the old code is deleted, not kept
beside it. Every candidate experiment is one setting of the builder; the diagnostics are eval-only adapters that edit
the builder's blocks and render them with the same function.

### C1. Context blocks and `context.json` (scaffolding)

**Blocks.** The builder returns an ordered list of blocks for one paper. A block is one chunk as it appears in the
prompt: `block_id` (`B1`, `B2`, … in prompt order), `section` (`method`, `dataset`, `task`, `main_findings`,
`limitations`, and later `front` for pinned pages or `full` for a whole paper), `rank` (within its field section, else
none), `page`, `ordinal` and `text`. The v1 layout is: the five field sections in the v1 order, each with its top 5
chunks by cosine distance, duplicates across fields kept. Rendering the v1 layout gives the v1 user prompt byte for
byte; the golden-transcript test and a new render test check this.

**Repository.** Two methods replace `search_chunks`, in both repositories: `list_chunks(paper_id)` returns every chunk
(page, ordinal, text) in reading order, and `rank_chunks(paper_id, query_embedding, limit)` returns the closest chunks
with page and ordinal. Pinning, dedup, BM25, the oracle and the full-paper run all need chunks with their position; no
caller looks up a page by text any more (`phase1.py:169-171` goes).

**Embedding.** `embed_texts` splits into `embed_documents` and `embed_queries`; the second adds the configured query
prefix (empty for MiniLM, the bge prefix for CX5) and caches the five field queries per process, since they never
change. This removes five embedder calls per paper from `retrieval_s`. The cache is part of the scaffolding, so every
later run carries the same saving; the scaffolding run re-measures the reference timing once.

**State.** `document_processing_node` puts the paper's blocks in the state as `context_blocks`, in place of
`retrieved_chunks_by_field`; `extraction_node` renders from them. The golden transcript changes only by that key and
is regenerated as a reviewed step.

**`context.json`.** Every eval run writes `<outputs>/<run>/context.json`: per paper, the mode (`fields`, `full`, or
`fields_fallback` for a paper too long for the full-paper run), the extraction prompt version, the blocks, the prompt
characters and the prompt tokens Ollama reported for the call. `retrieval.json` stays as it is: the per-field ranking
before any dedup or pinning, which is what recall@5 needs (decision 6c). The judge, `prompt_recall`, the calibration
builder and evidence enforcement read `context.json`; `rebuild_context` is deleted. The six stored runs (reference,
two latency runs, the laptop baseline, `phase1-k2`, `phase1-k3`) get `context.json` once, through a backfill command
that applies the v1 layout to their `retrieval.json`; it is deleted at block end (C9).

**Provenance.** `RunProvenance` gains `context_settings` (every builder setting and its value). The adapter `phase1`
becomes `pipeline`, because its behaviour now depends on settings. `phase1-k2` and `phase1-k3` become
`pipeline-k2` and `pipeline-k3` and stay as calibration sources.

**Exit check (CG1).** On the reference run: `prompt_recall` = 10/29; re-scoring gives the committed results file plus
the new `context` section and nothing else; `make eval-judge` on the reference makes 0 calls (every key already
stored). A unit test pins the v1 render against a stored prompt.

### C2. `prompt_recall` and the S1 amendments (scaffolding)

**`prompt_recall`.** Unit: a gold `found` field (29). A field is a hit when its gold quote is in the paper's prompt:
the blocks are de-duplicated by (page, ordinal), consecutive ordinals of one page are joined (as `joined_runs` does
now), and `quote_on_page` (whitespace-normalized) must find the quote in one joined text. Win and loss are paired per
field, as for `retrieval_recall`. On the reference it gives 10/29; per-field top-5 recall stays at 6/29. F6's "passage
in context for 5 of 25" is the per-field count of `found` values; the same count under `prompt_recall` is 9 of 25.
Scoring also reports prompt tokens per paper beside it, because pinning and full paper raise `prompt_recall` by sending
more text.

**S1 amendments**, each a dated note in S1 and a `decisions.md` row, implemented in `eval/harness/compare.py`:

| # | Amendment | Source |
| --- | --- | --- |
| a | `prompt_recall` is a "target or guard" metric; `retrieval_recall` becomes report only | decisions 1, 13 |
| b | A reference `found` value judged unfaithful that the candidate reports `not_found` is not an `extraction_found` loss | decision 6a |
| c | With target `faithfulness`, a keep needs net ≥ 2 + the selected judge's repeat difference from `eval/judge.json` (0 today); "beyond" read as "at least" | decision 6b |
| d | A keep needs its target wins from at least 2 papers; the comparison prints the papers | decision 19 |
| e | The latency gate uses the reference run's screening time when both runs have the same screening model and prompt version | decision 20 |
| f | New verdict `accept fix` (`FIX=1`): no gate fails and no guard is worse; the target is not needed | evidence answer, 2026-11-30 |
| g | `GUARD_CORRECTNESS=1` makes correctness a guard for one comparison (evidence enforcement only) | decision 16 |
| h | `keep_threshold` in `eval/reference.json` (default 2) replaces the fixed 2 for the target; the guards' "worse" stays at 2 | decision 22 |
| i | `CORRECTNESS_TARGET=1` allows correctness as the target for one comparison (CX6, full paper when it fits); faithfulness stays a guard | owner decision 2026-11-30 |

Recall depth stays 5 whatever top-k a setting uses (decision 6c); no code change.

### C3. Diagnostics (eval-only adapters; never move the reference)

Each diagnostic gets a reading rule in `docs/decisions.md` before it runs (decision 12), a row marked "diagnostic, not
compared", and judgments. The rules below go into those rows.

**CD1. Oracle** (adapter `oracle`). The v1 blocks, except that for each gold field whose quote is not in that field's
section, the field's rank-5 block is replaced by the chunk (or the consecutive chunks) that hold the gold quote. Nothing
else changes; line 129 of the prompt stays, since the gold chunk sits in the field's own section. Reading rule:
*   correctness on the oracle minus correctness on the reference is the most retrieval can buy at this prompt;
*   if it is below +2, retrieval candidates (CX2 to CX5) drop to at most two;
*   fields still wrong with the gold chunk in their own section are extraction errors; they are listed for the
    evidence prompt;
*   if 2 or more oracle misses come from a gold quote that crosses a chunk boundary, token chunking with overlap
    (backlog #32) returns as a candidate (decision 18).

**CD2. Full paper where it fits** (adapter `full-paper`). Needs: the 32k extraction model
`qwen2.5-coder:7b-ctx32k`, a free-GPU-memory check before loading it (the check and its threshold are in
`eval/README.md`), and the judge `gpt-oss:20b-ctx32k` re-calibrated on `calibration_v1` under the S3 gate (30 calls)
after its own memory check (decision 10). Each paper is sent whole: one `full` section with every chunk in reading
order, under a full-paper user template whose rules let every field use the whole text (the line 129 change, decision
21). If the prompt guard raises `PromptTruncatedError`, the paper falls back to the v1 blocks and its mode is
`fields_fallback` (decision 9); a fallback is not an extraction error. The 32k judge judges this run and re-judges the
reference, so the two are read with one judge; the 16k judge stays the selected judge for S1. Reading rule:
*   on the papers sent whole, compare correctness, faithfulness and `extraction_found` with the reference;
*   if correctness gains at least 2 there, from at least 2 papers, and the latency estimate is within the budget,
    "full paper when it fits" (CX6) enters the queue first;
*   the retrieval candidates are then measured on what full paper leaves (the fallback paper and any paper above the
    chosen size), so the queue keeps only those whose possible wins can reach the keep threshold.

**CD3. Placebo** (adapter `placebo`). The reference's blocks with the order inside each field section reversed; nothing
else. It runs after the evidence fix (C5), on the reference the experiments use, and before the first experiment.
Movement = |wins − losses| of correctness against the reference; the flips (wins plus losses) are reported beside it,
with the faithfulness and `extraction_found` flips. If movement ≥ 2, `keep_threshold` in `eval/reference.json` becomes
movement + 1 (decision 22, amendment h). One-paper noise is already covered by the two-paper rule (amendment d).

### C4. Candidate experiments and how the final set is chosen

Each candidate is one builder setting, off by default. The final 4 to 5 are chosen after CD1 to CD3, by their reading
rules and one offline screen: for each retrieval candidate (CX2 to CX5) the harness first computes
`prompt_recall` and prompt tokens without any LLM call (`make eval-run RETRIEVAL_ONLY=1`, a few seconds on the
harness machine); a candidate whose offline `prompt_recall` net is below the keep threshold, or whose wins come from one
paper, is not run on the cluster. The choice and the reasons go in `docs/experiments_2b.md` before the first
experiment.

| ID | Setting | Change | Target | Who writes it |
| --- | --- | --- | --- | --- |
| CX1 | `CONTEXT_PIN_PAGES=2` | Every chunk of pages 1 and 2 goes into one `front` section, once; field sections take their top 5 from the other chunks. The limitations rule (line 129) adds the front section; prompt version bumped | `prompt_recall` | agent |
| CX2 | `CONTEXT_DEDUP=true` | A chunk appears only in the first field section that ranks it; later sections fill to 5 from their next-ranked chunks | `prompt_recall` | agent |
| CX3 | `FIELD_QUERY_STYLE=questions` | Field queries are questions; the questions live in `src/pipeline/retrieval/queries.py` | `prompt_recall` | **owner** (the questions) |
| CX4 | `RETRIEVAL_MODE=hybrid` | Per field, BM25 over the paper's chunks (library `rank_bm25`) and the vector ranking, fused by reciprocal rank fusion with k = 60; then top 5 | `prompt_recall` | agent |
| CX5 | `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5` | 384 dimensions, 512-token input, query prefix "Represent this sentence for searching relevant passages: " | `prompt_recall` | agent |
| CX6 | `CONTEXT_FULL_PAPER=true` with the 32k extraction model | Only if CD2 qualifies it: full paper when the guard allows, v1 blocks otherwise | correctness, as a one-experiment exception (amendment i); faithfulness stays a guard | agent |
| CX7 | `EVIDENCE_ENFORCEMENT=true` | C6 | `faithfulness`, with `GUARD_CORRECTNESS=1` | **owner** (the enforcement wording of the prompt) |

Order of the block (owner decision 2026-11-30): scaffolding, CD1 oracle, CD2 full paper, CF evidence fix (C5), CD3
placebo, the chosen candidates from CX1 to CX6 in table order, CX7 last. The output format is fixed before any tuning,
so every kept candidate is measured in the final format and the placebo runs on the reference the experiments use.
The prompt change of CX1 is part of CX1 (decision 21). CX6 counts as two changes (model and context); the owner
accepted it as one candidate (decision 9), and its row says so.

A kept setting becomes the default in `src/llm/settings.py` in the same commit that moves the reference.

### C5. Evidence recording (guarded fix CF) and the `extractions` table

**Output.** The extraction output becomes, for each scored field: `status` (`found` or `not_found`), `value`,
`block_id` (the block the value comes from) and `quote` (words copied from that block). `paper_type`,
`relevance_to_research_question` and `confidence` stay as they are. The prompt renders each block with its id and
page (`[B17 p.2]`) and asks for the id and a quote per field. **The owner writes this prompt** (`SYSTEM_PROMPT` and
the user template in `src/llm/prompts/extraction.py`, version `v2`); the agent writes the schema, the rendering of ids
and the tests. `v1_status` (reading "not specified" out of free text) is deleted: the status comes from the model.

**Accepting it.** CF is measured: one cluster run, judged, compared with `FIX=1`. `accept fix` moves the reference.
If it is rejected, the owner revises the prompt once and it runs again; if the second run is rejected too, CG5 is not
met and the block report says why.

**Storage.** A new `extractions` table (migration `0003`): `paper_id` (foreign key), `field`, `status`, `value`,
`evidence_quote`, `evidence_page`, `evidence_ordinal`, `chunker_version`, `model`, `prompt_version`, `created_at`;
one row per (paper, field, model, prompt version), upserted. The evidence points to a chunk by (paper, ordinal,
chunker version), not by chunk id, because re-chunking replaces chunk rows. A new `store_node` after `extraction_node`
writes the rows through the repository (`save_extractions`, in both repositories). The per-review value
`relevance_to_research_question` stays in the run result, not in the shared table (plan section 6).

**Reported (CG5).** Scoring reports, per run, the share of `found` values whose quote is in the cited block, using the
eval matcher (`quote_in_chunks`: whitespace and line-break hyphens ignored).

### C6. Evidence enforcement (CX7)

After the model answers, a `found` value whose quote is not in the sent blocks becomes `not_found` (value kept in the
raw output for the record). The match ignores whitespace and hyphenation, like the judge's `quote_in_chunks`; the
pipeline gets its own small matcher in `src/pipeline/extraction/evidence.py`, because `src` does not import `eval`.
Decision 16: kept when `faithfulness` wins (amendment c) and correctness is not worse (amendment g). Under 6a a dropped
unfaithful value is not an `extraction_found` loss; a dropped faithful value is.

### C7. Unseen papers and the Sonnet confirmation (block end)

**Unseen papers (CG7).** About 5 gold includes from the three topics that are not extraction-gold papers and have a
retrievable PDF, picked by a fixed rule before the run: in paper-key order, 2 from t1, 2 from t2, 1 from t3.
A new command builds their page text in the data folder (as the gold build does), runs the final configuration on
them, and judges faithfulness. The report gives found share, faithful share and prompt tokens per paper. No gold, no
correctness.

**Sonnet confirmation (CG7).** After owner approval (the chunks leave the machine), `claude-sonnet-5-5` through the
Claude CLI judges faithfulness on the frozen baseline and the final reference, one call per paper returning a verdict
per `found` value (decision of 2026-11-29). Confirmed when Sonnet gives the same verdict class (faithful or not) as
the selected judge on at least 80% of the final reference's `found` values (decision 23). Verdicts are stored under
`judgments/claude-sonnet-5-5/`; they never feed S1.

### C8. Parallel extraction and Loop 2

**Parallel extraction.** `extraction_node` extracts papers concurrently, limited by a new setting
`extraction_concurrency` (default 3, the screening value). The eval harness stays serial, so per-paper
timings and the latency formula are unchanged. Real run time is reported from one end-to-end API run on the cluster
before and after; no gate (decision 8).

**Loop 2.** Not built unless, after the last experiment, 3 or more gold fields are `not_found` while their gold quote
is in the prompt (decision 8). If triggered, it gets its own design addendum.

### C9. Block end clean-up

The settings and code of rejected candidates are deleted (owner rule 2026-11-30), with their tests; their rows in
`experiments_2b.md` keep the record. The backfill command and the diagnostic adapters are deleted; their outputs stay
in the data folder. Kept settings become plain code paths if they are always on (no setting for a value that never
changes).

## Alternatives Considered

### Alternative A: Each change as an eval adapter, ported to `src` when kept

*   **Pros**: fastest to write; `src` untouched until a change is kept.
*   **Cons**: the eval measures adapter code, not the pipeline; a port can differ in behaviour or latency.
*   **Reason for Rejection**: Rejected by author (2026-11-30): candidates are builder settings in `src`; only
    diagnostics are adapters.

### Alternative B: Diagnostics as `src` settings too

*   **Pros**: one code path for everything.
*   **Cons**: oracle and placebo need gold data or make no sense in production; settings production never uses.
*   **Reason for Rejection**: Rejected by author (2026-11-30): diagnostics stay eval-only and reuse the builder's rendering.

### Alternative C: Evidence recording as "fix, no metric", or merged with enforcement

*   **Pros**: no new verdict; or one experiment fewer.
*   **Cons**: the output change re-rolls every value, so a "no metric" fix can hide a loss that every later experiment is
    measured against; merged, a rejection leaves CG5 with no path.
*   **Reason for Rejection**: Rejected by author (2026-11-30): a guarded fix with the `accept fix` verdict.

### Alternative D: Token-budget context builder (one budget T instead of pin, dedup and full-paper settings)

*   **Pros**: one parameter; full paper is T = infinity.
*   **Cons**: changing T changes several things at once (pinning, dedup, neighbours), which breaks one change per
    experiment.
*   **Reason for Rejection**: Rejected by author: separate settings, one per experiment. Backlog item if the block ends
    with several kept context settings.

### Alternative E: Full paper at 16k first

*   **Pros**: no new model or memory check.
*   **Cons**: covers 3 of 6 papers.
*   **Reason for Rejection**: Rejected by author (2026-11-30): 32k covers 5 of 6.

### Alternative F: Cross-encoder reranker, contextual retrieval, HyDE

*   **Reason for Rejection**: Rejected by author: latency on the harness machine; about 2.9 s per paper of headroom
    (backlog #52 to #54).

### Alternative G: 768-dimension embedders (nomic-embed-text, bge-base)

*   **Reason for Rejection**: Rejected by author (2026-11-30): a vector-column migration owned by Block D, and more CPU
    time than the headroom.

### Alternative H: Token chunking with overlap; section-aware retrieval

*   **Reason for Rejection**: Rejected by author (2026-11-30): 1 of 29 gold quotes starts in a cut tail; overlap breaks
    the join of neighbouring chunks in scoring and in the judge; the PDF text has no heading information (backlog #32).
    Token chunking returns only under CD1's rule.

### Alternative I: Keep `search_chunks` and look pages up by text

*   **Cons**: two chunks with the same text get the first one's page; pinning, BM25 and evidence need positions.
*   **Reason for Rejection**: Rejected by author's clean-code rule: one repository path, carrying positions.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Latency.** Budget 174.48 s (S2, amendment e). Watch items: pinned pages add prompt tokens (CX1); BM25 and bge
    add harness CPU time (CX4, CX5: time bge on the 406 chunks before its run); the 32k model evicts the 16k model on
    the cluster (`OLLAMA_MAX_LOADED_MODELS=1`), so the full-paper run warms up its model before timing. The scaffolding
    run re-measures the reference timing with the query cache.
*   **GPU memory.** The 32k extraction and judge models load only after a free-memory check on the shared 40 GB slice
    (gpt-oss at 16k used 14.5 GB).
*   **Privacy.** Only the Sonnet confirmation sends text off the machine, after the owner approves it.
*   **Rollout.** Every candidate is a setting that defaults off; the pipeline's default stays the reference until a keep.
    Migration `0003` only adds a table.

## Future Improvements

*   Keep the research question out of the field-extraction context (the t2 task values restate it).
*   Pin "the first N tokens" instead of pages, for papers whose abstract is on page 3.
*   A token-budget builder (Alternative D), if several context settings are kept.
*   Graded evidence status (cited and verbatim, cited only, none) instead of a binary drop.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

Steps run in this order; each ends with `make test` and ruff clean, and each experiment step ends with its
`experiments_2b.md` row. **[owner]** marks the parts the owner writes by hand: the agent names file and line, the owner
edits, the agent reviews and adds tests.
There is no code tour and no per-file explanation; the agent explains in a few lines only at the learning points
named in Steps 2, 3, 4, 5 and 8 (owner decision 2026-11-30).

### Step 1: Design and doc amendments (one commit)

*   `docs/designs/phase2b.md` (Modify): add this design as Part 3, Block C; add amendments a to h to S1 as dated notes;
    title becomes "Shared rules, Block A and Block C".
*   `docs/plan_v2.md` (Modify): Block C goal ("`prompt_recall` above 10/29 and correctness above 7/25" in place of
    "retrieval recall@5 above 6/29"); checklist: drop the reranker and chunking items, add scaffolding, diagnostics,
    placebo, evidence fix, 4 to 5 experiments, unseen papers.
*   `docs/decisions.md` (Modify): one row each for decisions 9 to 25 and amendments a to h.
*   `docs/backlog.md` (Modify): Alternative D (token-budget builder) as a new item.
*   `docs/STATUS.md` (Modify): next step = scaffolding.

### Step 2: Scaffolding (C1, C2)

*   `src/pipeline/retrieval/__init__.py`, `src/pipeline/retrieval/context.py` (Create): `ContextBlock`,
    `build_context(repository, paper_id, settings) -> list[ContextBlock]`, v1 layout only at this step.
*   `src/pipeline/retrieval/queries.py` (Create): the five keyword queries moved from `retrieval.py`.
*   `src/pipeline/retrieval/embedding.py` (Create): `embed_documents`, `embed_queries` (prefix, per-process cache).
*   `src/pipeline/ingestion/retrieval.py` (Delete): replaced by the package above.
*   `src/pipeline/ingestion/node.py` (Modify): embed through `embed_documents`; put `context_blocks` in the state.
*   `src/llm/prompts/extraction.py` (Modify): `render_user_prompt(research_question, title, blocks)`; `CHUNK_SEPARATORS`
    keyed by section; output identical to v1.
*   `src/pipeline/extraction/node.py` (Modify): read `context_blocks`; return the reported prompt tokens
    (`create_with_completion`).
*   `src/db/repository.py`, `src/db/memory_repository.py`, `src/db/records.py` (Modify): `StoredChunk`,
    `list_chunks`, `rank_chunks`; `search_chunks` deleted.
*   `src/llm/settings.py` (Modify): `embedding_query_prefix` (empty).
*   `eval/harness/records.py` (Modify): `ContextBlock`, `PaperContext`; `RunProvenance.context_settings`;
    `ExtractionOutput.prompt_tokens`.
*   `eval/harness/adapters/phase1.py` → `eval/harness/adapters/pipeline.py` (Rename, Modify): calls `build_context`;
    returns blocks and the per-field ranking; `pipeline`, `pipeline-k2`, `pipeline-k3`.
*   `eval/harness/adapters/__init__.py` (Modify): registry and protocol (`retrieve` returns blocks and ranking).
*   `eval/harness/run.py` (Modify): write `context.json`; `RETRIEVAL_ONLY` mode (no LLM calls, no judgments).
*   `eval/harness/context.py` (Create): load `context.json`; `prompt_hit`; the backfill command.
*   `eval/harness/text.py` (Modify): delete `rebuild_context`.
*   `eval/harness/scoring.py` (Modify): `context` section (`prompt_recall`, prompt tokens per paper).
*   `eval/harness/judge.py`, `eval/harness/calibration.py` (Modify): chunks from `context.json`.
*   `eval/harness/compare.py` (Modify): amendments a to h; `prompt_recall` metric; win papers; `--fix`,
    `--guard-correctness`, `--correctness-target` (amendment i).
*   `eval/reference.json` (Modify): `keep_threshold: 2`.
*   `Makefile` (Modify): `ADAPTER=pipeline` default; `FIX`, `GUARD_CORRECTNESS`, `CORRECTNESS_TARGET`, `RETRIEVAL_ONLY` passed through.
*   `eval/README.md`, `docs/architecture.md` (Modify): new files, state key, context record, commands.
*   Tests (Create/Modify): `tests/unit/test_context_builder.py` (v1 layout, order, duplicates kept, render identical to
    a stored v1 prompt); `tests/unit/test_memory_repository.py`, `tests/integration/test_repository.py`
    (`list_chunks`, `rank_chunks`); `tests/unit/test_ingestion_node.py`, `test_extraction_node.py`, `test_prompts.py`;
    `tests/unit/eval/test_pipeline_adapter.py` (renamed); `tests/unit/eval/test_context.py` (`prompt_hit`, backfill
    equals `rebuild_context` on fixtures); `tests/unit/eval/test_compare.py` (each amendment: 6a exemption, threshold
    plus repeat difference, one-paper wins not kept, reference screening time, `accept fix`, correctness guard,
    `keep_threshold`); `tests/fixtures/golden_run.json` (regenerated, reviewed: only the state key changes).
*   **Exit:** backfill the six stored runs; CG1 checks pass on the reference; experiments row `CS` "fix, no metric"
    with the re-measured timing.
*   **Learning point** (a few lines in chat, no code tour): what the extraction model sees: the blocks, their order, and how `context.json`, `prompt_recall` and the judge read the same record.

### Step 3: Oracle (CD1)

*   `docs/decisions.md`: reading rule row first.
*   `eval/harness/adapters/oracle.py` (Create): v1 blocks with the gold chunk swapped in at rank 5; registered.
*   `tests/unit/eval/test_oracle_adapter.py` (Create): swap only when missing, quote across two chunks, nothing else
    changed.
*   Cluster run, judge, row `CD1`.
*   **Learning point** (a few lines in chat, no code tour): chunk size, and faithfulness against correctness, from the oracle result.

### Step 4: Full paper where it fits (CD2)

*   `eval/ollama/Modelfile.ctx32k`, `eval/ollama/Modelfile.gpt-oss-20b-ctx32k`, `eval/ollama/models.txt` (Create,
    Modify): the two 32k models with pinned base digests.
*   `eval/README.md` (Modify): the free-GPU-memory check (`nvidia-smi --query-gpu=memory.free` in the pod) and the
    required free memory per model.
*   `src/llm/prompts/extraction.py` (Modify): full-paper user template (`full` section; limitations from the whole
    text), version `v1-full`.
*   `eval/harness/adapters/full_paper.py` (Create): full blocks; fallback on `PromptTruncatedError`.
*   `eval/judge.json` is not changed; the 32k judge's calibration is stored under `eval/calibration/` as a second
    attempt record.
*   Tests: fallback path, mode in `context.json`, the template.
*   Reading rule row; calibrate the 32k judge; cluster run; judge run and reference with it; row `CD2`.
*   **Learning point** (a few lines in chat, no code tour): full paper against retrieval (RAG), from the full-paper result.

### Step 5: Evidence fix (CF) and storage

*   **[owner]** `src/llm/prompts/extraction.py`: `SYSTEM_PROMPT` and the user template `v2` (block ids, quote per
    field). Agent: block-id rendering.
*   `src/pipeline/extraction/schemas.py` (Modify): per-field `status`, `value`, `block_id`, `quote`.
*   `eval/harness/adapters/pipeline.py` (Modify): read the status from the model; `v1_status` deleted.
*   `eval/harness/records.py` (Modify): `FieldRecord.block_id`, `quote`.
*   `eval/harness/scoring.py` (Modify): the evidence share (CG5).
*   `src/db/models.py`, `src/db/migrations/versions/0003_extractions.py` (Create/Modify): `extractions` table.
*   `src/db/repository.py`, `src/db/memory_repository.py` (Modify): `save_extractions`.
*   `src/graph/nodes.py` or `src/pipeline/store/node.py` (Create) and `src/graph/graph.py` (Modify): `store_node` after
    extraction.
*   Tests: schema, rendering of ids, store node with the memory repository, migration in the integration suite,
    golden transcript regenerated (reviewed).
*   Run, judge, `eval-compare FIX=1`, row `CF`.
*   **Learning point** (a few lines in chat, no code tour): evidence and `not_found`: what a cited block and quote prove, and what the model's own status replaces.

*   **Learning point** (a few lines in chat, no code tour): deciding a change: how the first `eval-compare` block is read (wins, losses, guards, gates, verdict).

### Step 6: Placebo (CD3)

*   Runs on the reference after CF. `eval/harness/adapters/placebo.py` (Create) and its test; reading rule row (decision 22); run, judge, row `CD3`;
    `keep_threshold` written to `eval/reference.json` if movement ≥ 2.

### Step 7: Choose the experiments

*   `make eval-run RETRIEVAL_ONLY=1` for each retrieval candidate whose setting exists by then; `docs/experiments_2b.md`:
    the chosen 4 to 5 with reasons; `docs/STATUS.md`.

### Step 8: Experiments CX1 to CX6 (only the chosen ones), in order

For each: the setting in `src/llm/settings.py` (default off), its code in `src/pipeline/retrieval/` (and the prompt for
CX1, the 32k default for CX6), unit tests, a cluster run, judging, `eval-compare`, the row; on `keep` the default flips
and `eval/reference.json` moves in the same commit.

*   CX1: `context.py` (`front` section, exclusion from field sections); `extraction.py` line 129 and `PROMPT_VERSION`.
*   CX2: `context.py` (first-section-wins, fill to 5).
*   CX3: **[owner]** `src/pipeline/retrieval/queries.py`, the `FIELD_QUESTIONS` mapping (five questions); agent adds
    the setting and the test that each scored field has one question.
*   CX4: `src/pipeline/retrieval/lexical.py` (Create: tokenization, BM25 over a paper's chunks, RRF);
    `requirements.txt` (`rank_bm25`, pinned).
*   CX5: settings only (`EMBEDDING_MODEL`, `EMBEDDING_QUERY_PREFIX`); a timing check on the 406 chunks first.
    Learning point (a few lines in chat): embeddings, what the 256- and 512-token limits and the query prefix do.
*   CX6: only if CD2 qualifies it; `context.py` full mode with fallback; `extraction_model` default for this run;
    compared with `CORRECTNESS_TARGET=1 TARGET=correctness` (amendment i).

### Step 9: Evidence enforcement (CX7)

*   **[owner]** `src/llm/prompts/extraction.py`: the enforcement wording (what to return when no quote supports a
    value).
*   `src/pipeline/extraction/evidence.py` (Create): matcher and the drop rule; setting `evidence_enforcement`.
*   Tests: verbatim, hyphenated across a line break, whitespace, missing quote, quote from an unsent chunk.
*   Run, judge, `eval-compare TARGET=faithfulness GUARD_CORRECTNESS=1`, row `CX7`.

### Step 10: Parallel extraction, Loop 2 check

*   `src/pipeline/extraction/node.py` (Modify): concurrent extraction with `extraction_concurrency`;
    `src/llm/settings.py`; test that results keep input order and a failed paper does not stop the others.
*   One end-to-end API run on the cluster; time in the block report.
*   Loop 2 trigger check (C8) in the report.

### Step 11: Block end

*   `eval/harness/unseen.py` (Create): pick the papers by the fixed rule, build page text, run, judge; report.
*   `eval/harness/judge_clients.py`, `eval/harness/judge_prompts.py` (Modify): the Sonnet CLI per-paper judge (reuses
    `eval/gold_build/claude_cli.py`); `make eval-confirm`.
*   Clean-up (C9): rejected settings and code, backfill command, diagnostic adapters deleted.
*   `eval/reports/2b_block_c.md` (Create), `docs/findings.md`, `docs/notes/phase2b_explanations.md`, drift check in
    `docs/reviews/`, `docs/STATUS.md`, plan boxes.

## Verification Plan

*   **Unit tests:** `make test`; the tests listed per step; the golden transcript regenerated only in Steps 2 and 5.
*   **Lint:** `ruff check src tests eval`, `ruff format --check src tests eval`.
*   **Integration:** `make integration` for `list_chunks`, `rank_chunks`, `save_extractions` and migration `0003`.
*   **Scaffolding exit (CG1):** 10/29 on the reference; re-score diff limited to the new section; 0 judge calls on the
    reference.
*   **Cluster:** each run complete; `eval-compare` block in its row; one run within 174.48 s (CG6).
*   **Block goals:** CG2 to CG7 checked in `eval/reports/2b_block_c.md`.

## Open Questions

None. The owner settled the drafting assumptions on 2026-11-30: all as drafted, except the placebo movement
(|wins − losses|, flips reported beside it), CX6's target (correctness, as a one-experiment exception) and the order
(the evidence fix before the placebo and the candidates). The decisions are recorded in `docs/decisions.md`.
