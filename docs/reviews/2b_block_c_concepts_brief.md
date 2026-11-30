# Phase 2b Block C: Paper reading (chunking, retrieval, extraction)

* **Author:** Mohamed Elsayed
* **Date:** 2026-11-29

## Overview

Block C targets the largest measured loss in the pipeline: the passage that holds the answer does not reach the
extraction prompt. On the reference run the gold quote is somewhere in the prompt for 10 of 29 gold fields (6 papers),
and on the 59-page paper the gold chunk ranks 35th to 152nd for its field query. Extraction errors come second: 4 of 9
judged values are wrong even when the passage is in the prompt.

The plan is to run a full-paper-context upper bound first, on a 32k derived model, to find where retrieval is still
needed. Then about 4 to 6 measured changes are picked from eight candidates, one change per experiment, each compared
with the reference run under S1 (`docs/designs/phase2b.md`). The primary retrieval metric becomes "gold quote anywhere in
the prompt", with recall@5 kept beside it, always read with correctness and latency.

Reviewer status (Mode: BRAINSTORM):

| Reviewer | Status |
| --- | --- |
| `egm-design` | completed |
| `egm-codebase-details` | completed |
| `egm-zoom-out` | completed |
| `egm-comprehension` | completed |
| `egm-implementation-readiness` | completed |
| `egm-structural` | completed |
| `egm-inventive-catalyst` | completed |

## Analysis

Findings are deduplicated across lenses. The lenses that raised each one are in brackets.

### Blockers: the first experiment cannot run as planned

**1. The judge cannot read a full-paper context.** [all seven lenses] Under S3 the judge gets every chunk the extraction
model saw (`eval/harness/judge.py:249`). The selected judge is `gpt-oss:20b-ctx16k` with the prompt guard on
(`eval/harness/judge_clients.py:28-33,58`). The 23k and 42k papers raise `PromptTruncatedError`, nothing catches it, and
the whole `eval-judge` run stops. A 32k judge has a new Modelfile hash, so it is a new identity
(`eval/harness/ollama_models.py:57-63`): `judge.py:480-483` refuses it until it is re-calibrated, and S3 then requires
re-judging the reference. `calibration_v1` holds only short contexts, so it does not test long-context judging.

**2. The 42k paper does not fit 32k, and it is probably the paper that matters most.** [design, codebase,
implementation readiness, inventive catalyst] qwen2.5-coder:7b tops out at 32,768 tokens without rope scaling. The guard
counts prompt plus completion plus the 256-token margin (`src/llm/ollama.py:140-154`). The error is recorded as an
extraction error (`eval/harness/adapters/phase1.py:57,196`), so the failed-calls gate fails (`compare.py:389-393`) and the
run is rejected automatically. That paper is likely the 59-page, 168-chunk one that missed all 5 fields. An upper bound
that leaves it out says nothing about the case where retrieval is hardest. The design must name what happens to papers
that do not fit. A retrieval fallback for them makes the run two changes in one.

**3. The primary metric has no definition, no code and no artifact to read from.** [all seven lenses] `compare.py:38-45`
(`GUARD_METRICS`, which also limits `--target`) and `scoring.py` know only the per-field top-5 `retrieval_hit`
(`scoring.py:113-116`). S1 has no row for the new metric, and nothing committed computes 10/29. S3 promises that an
adapter which changes the context "also writes the context it sent" (`phase2b.md:307-308`), but no such file exists:
`_save_outputs` (`eval/harness/run.py:194-207`) does not write one, and the judge and calibration rebuild context from
`retrieval.json`. `RetrievedChunk.field` is a `ScoredField` Literal (`records.py:43`), so a pinned or full-paper section
either fails validation or, as a new dict key, is dropped silently by `render_user_prompt`
(`src/llm/prompts/extraction.py:150`) while still counting as "in prompt". Two readers would also compute the metric
differently: which matcher (`quote_on_page`, `squash`, chunk id), whether a match may cross field sections, and whether it
counts per field or per paper. Requirement: one per-paper `context.json` (blocks as sent, with page, ordinal and source),
read by the metric, the judge and evidence enforcement; an S1 row; and code that reproduces 10/29 on the reference run
before any experiment counts. `calibration._quote_present` (`calibration.py:195-196`) can be reused.

**4. Evidence is a plan goal, but the concept makes it an optional experiment.** [structural, zoom-out, design] The Block
C goal says "every found field with evidence" and the exit says "every found extraction has an evidence chunk"
(`plan_v2.md:275,279`). Candidate 7 can be rejected. Evidence cannot be recorded today: `search_chunks` returns text only
(`src/db/repository.py:203-213`, `memory_repository.py:171-180`), the adapter recovers pages by text lookup
(`phase1.py:169-171`), and `ExtractedPaperInfo` has no status or evidence fields (`schemas.py:12-33`). Split it: (a)
carrying chunk id and page through retrieval and recording evidence, as a "fix, no metric" row (the A1 precedent); (b)
enforcement as candidate 7.

### Major: measurement validity

**5. The primary metric rises by construction when context grows.** [design, zoom-out, comprehension, inventive
catalyst] Full paper scores 29/29 (or 24/24 without the 42k paper) by definition. Pinning pages 1-2 adds up to 11 of the
23 misses whether or not retrieval improves. The remaining signal is correctness, which is uncalibrated and report-only
under S1 and cannot be a `compare.py` target. Options: report prompt tokens per paper beside the metric, or measure the
metric at a fixed token budget; calibrate correctness on about 20 owner labels (value against gold quote, an easy label,
reusing the calibration builder); or write the decision rule for the upper-bound result in `docs/decisions.md` before
the run.

**6. The guards conflict with the new target.** [design, codebase, implementation readiness, structural] Cross-field
dedup pushes a chunk out of a field's top 5, which `retrieval_recall` counts as a loss while the quote is still in the
prompt. A full-paper run with an empty `retrieval.json` loses all 6 recall wins and is rejected. Fix: keep
`retrieval.json` per field and un-deduplicated so recall@5 keeps its meaning (decision 6c); deduplicate only when building
`context.json`; or make recall@5 report-only once the new metric is the target.

**7. The full-paper run is two changes.** [zoom-out, codebase, design] The prompt template is split by field and says
"For limitations, use only the limitations-related chunks" (`extraction.py:80-95,129`). A full-paper prompt needs a new
template and a `PROMPT_VERSION` bump. The same line undercuts pinning: a limitations quote in a pinned block counts as
"in prompt" while the model is told not to use it. The 32k model is also a new model identity; running the reference
prompts on it separates the context change from the model change.

**8. Candidate 2 bundles two changes.** [structural, design, comprehension] Not repeating a pinned chunk inside field
sections is part of pinning. Cross-field dedup is a separate change (length, order, recall). Split into 2a and 2b, or
record the bundle as an owner exception in `docs/decisions.md`. "Pinned" also needs a definition: once per paper or per
field, inside or outside top-k, and whether dedup backfills to 5.

**9. Noise across prompt changes is not measured.** [design] The A3 noise of 0 comes from temperature-0 determinism
(`2b_block_a.md:47-49`). Any context change re-rolls all 29 values, and headroom is small: at most 5 faithfulness wins
(5 unfaithful reference values) and at most 4 `extraction_found` wins. A placebo run (same chunks in reversed rank order
inside each field, then judged, about 50 calls) shows whether guards flip by 2 from harmless changes.

**10. Overfitting and leakage.** [design, zoom-out, inventive catalyst] The 29 fields sit in 6 clusters, and the 59-page
paper holds 5 of them, so a +2 keep can come from one paper. The owner writes queries, chunking and prompts while knowing
the gold quotes. Mitigations: break wins down by paper in each `experiments_2b.md` row and require wins from at least 2
papers; commit the query text (hash) before the run and keep it topic-independent; on unseen papers report found rate and
prompt size, not only faithfulness. If retrieval candidates are screened offline (item 19), fix the grid and the
selection rule first and report how many configurations were tried.

**11. Latency noise is about the size of the headroom.** [design, implementation readiness, zoom-out, codebase] Identical
runs gave 123 to 145 s. Screening alone swings 25 x 0.54 s = 13.5 s, and Block C does not touch screening. With
`OLLAMA_MAX_LOADED_MODELS=1` a 32k extraction model evicts the 16k screening model, so a reload lands in the first
extraction timing. A new embedder's lazy load lands in the first paper's `retrieval_s` (`src/llm/client.py:69-73`). The
harness `retrieval_s` includes re-embedding every chunk on every run (`phase1.py:146-149`), so a full-paper arm looks
about 2 s per paper faster than production would be. Fixes: warm up models before timing; gate Block C on
retrieval-plus-extraction per paper with the reference's screening time; count model swaps in the full-paper estimate.
Parallel extraction cannot show up in the S2 formula (10 x per-paper mean, `scoring.py:291-301`; serial loops in
`run.py:149-166` and `extraction/node.py:60`), and `OLLAMA_NUM_PARALLEL` on the shared deployment is fixed
(`phase2b.md:421`). The "time only" report needs its own wall-clock definition.

**12. Evidence numbers corrected.** [comprehension, codebase] The reviewers found that the brainstorm's numbers did not
add up; recomputed from the stored judgments and ranks (2026-11-29): of the 25 judged values, 9 had the gold passage
anywhere in the prompt and 5 of those are correct; 16 did not and 2 of those are correct (5 + 2 = 7/25, as F13). The
earlier "4 of 16" was wrong. Gold-chunk ranks: 6 at rank 1 to 5, 2 at rank 6 to 10, 21 below rank 10 (29 fields; the
earlier "17" was wrong). F6's "passage in context for 5 of 25" uses the per-field definition; the new metric gives
9 of 25. State both definitions in the design.

**13. Two owner decisions conflict with S1 text.** [structural, comprehension] Decision 6b ("beyond 2 plus the judge's
repeat difference") brings back the noise-derived threshold that S1 Alternative I rejected; pin it to the repeat
difference stored in `eval/judge.json` and say whether "beyond" means at least or more than. Decision 7 ("correctness does
not drop") makes correctness a guard, which S1 says it is not. Both need an S1 amendment and a decisions row. Also, under
decision 7 faithfulness can hardly win: it counts only values both runs report found (`compare.py:329-330`), and dropped
faithful values without a verbatim quote are `extraction_found` losses that 6a does not exempt.

### Major: candidate cost and order

**14. Embedder swap (6) is costly.** [implementation readiness, codebase, design, zoom-out, structural] The vector column
is `Vector(384)` (`src/db/models.py:21`, migration `0001`); nomic-embed-text and bge-base are 768-dimensional, and nomic
needs `trust_remote_code` and `einops`, which is not in `requirements.txt`. Prefixes need separate query and document
embedding (today one `embed_texts`). On the harness CPU a 110M to 137M model is about 5x MiniLM compute, plausibly 5 to 10 s
per paper against 2.9 s of headroom, the same reason the reranker was deferred. Block D owns the embedding benchmark and
the vector migration (`plan_v2.md:289-290`). The eval needs no migration (in-memory repository). Option: limit the swap to
bge-small-en-v1.5 (384 dimensions, 512-token limit), which removes the 256-token cut without re-chunking or migration.
Time 406 chunks on the harness CPU first.

**15. Token chunking with overlap (5) has an expected gain below the threshold.** [design, zoom-out, codebase,
implementation readiness, structural] Only 1 of 29 gold quotes starts in a cut tail. Overlap breaks `joined_runs`
(`text.py:33-48`) and the judge's pair join (`judge.py:140-147`), which assume no overlap, so recall and faithfulness
would move for measurement reasons. It also breaks the page-partition invariant that lets full text and pages 1-2 be
rebuilt from chunks (backlog #28). It needs character offsets on chunks, a `CHUNKER_VERSION` bump, and slicing by the
tokenizer's offset mapping (MiniLM is uncased, so decoded text fails the case-sensitive matcher). Smaller chunks at a
fixed top-5 also shrink the context. Cut it, or fold the size fix into a bge-small swap.

**16. Section-aware retrieval (8) has no basis in the PDF layer.** [design, zoom-out] `pdf.py:80` uses plain
`get_text()` with no font information, and pinning already covers abstract and introduction. Leave it in backlog #32.

**17. Hybrid BM25 + RRF (4) and question queries (3).** [codebase, design, zoom-out] There is no BM25 library and no
tsvector column, and Postgres `ts_rank` is not BM25, so the two repositories would differ while the eval measures only
the in-memory one. A Python BM25 over a paper's 17 to 168 chunks, with RRF in `retrieval.py`, keeps them equal. It and
hybrid both need a "list a paper's chunks with id, page and ordinal" repository method, which candidates 1, 2 and the
evidence fix also need. Run BM25 before question queries: question wording helps dense search but can hurt BM25. Run at
most one of 3 or 4, and only if 4 or more misses remain after pinning.

**18. Order follows from what each change touches.** [structural, design] Chunk-set changes (5, 6, and 8 if it labels at
ingest) need re-ingestion; selection changes (2a, 2b, 3, 4) do not; prompt and output changes (1, 7, Loop 2) come last.
Chunk-set changes go before selection tuning, and the embedder before chunking, because chunk size is tied to the
embedder's limit. Recall survives re-chunking (it is text-based), and the judge cache re-judges on new input. The
upper-bound run is a diagnostic, like phase1-k2: it gets a "not compared" row and never moves the reference.

### Inventive transforms and the Ideal Final Result

The concept accepts four trade-offs as fixed. The inventive catalyst lens, with support from the zoom-out and design
lenses, proposes these ways around them.

**19. Recall against cluster runs: screen offline.** "Gold in prompt" and recall@5 are deterministic functions of the
context builder and need no LLM. Candidates 2 to 6 and 8 can be scored on the harness CPU in seconds; only the top 3 or 4
go to cluster runs. This shows each candidate's best possible gain before a run is spent.

**20. Per-field slots against one prompt: a token-budget context builder.** Today 5 fields x top 5 fill up to 25 slots,
with duplicates, in score order. One builder with budget T: if the paper fits, send it whole; otherwise pin pages 1-2,
take the deduplicated union of the fields' hits, expand each to its neighbours or page, sort by page and ordinal, and fill
to T. Full paper is T = infinity; candidates 1 and 2 become one parameter. The largest baseline prompt was already 8,860
tokens, so T near 9k sends the 4k paper whole at the baseline's cost. The zoom-out lens states the same idea as a length
router: full paper when it fits, pinned pages plus retrieval otherwise, then count what is left. Its estimate is that
about 2 retrieval-dependent fields would remain, too few for any later retrieval candidate to show net +2; the rest of
the budget would then go to extraction.

**21. Better embeddings against CPU time: precompute.** `FIELD_QUERIES` are constant, yet `embed_texts` runs 5 times per
paper. Cache query embeddings per process, and check how much of the 2.1 s per paper is query encoding. Small-to-big
(embed small chunks, send neighbours or the page) removes the #33 conflict between embedding precision and context.

**22. Faithfulness against dropping paraphrased values: cite block IDs.** Number context blocks (`[C17 p.2]`) and have
the model cite block IDs per field. Evidence (chunk, page) is then a lookup; status can be graded (evidenced, chunk-only,
unsupported) rather than a binary drop. Enforcement can then run as an offline post-filter on saved outputs (no extra
cluster run). A missing citation is a better Loop 2 trigger than `not_found`, which the model gives for 4 of 29 fields
only, and it needs no gold data, so it also works in production.

**23. Smaller ideas.** Keep the research question out of the field-extraction context (all 3 t2 "task" values restate
it), aimed at the 4 of 9 wrong in-prompt values. Pin "the first N tokens of text" rather than pages, because preprint
cover sheets can push the abstract to page 3. Token-count the screening-set PDFs already in the eval data to learn how
often a fallback would run.

**Ideal Final Result:** every gold passage reaches the prompt and every value points to the block it came from, at no
more than the baseline's prompt size and with no added per-paper CPU or GPU time. The paper's own structure does most of
the retrieving, ranking work happens once at ingest or process start, and the model's citations decide what counts as
found.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Raise "gold quote anywhere in the prompt" above 10/29 without a correctness or faithfulness loss and within the
    latency budget (S1, S2).
  * A per-paper `context.json` and the new metric in scoring and compare, reproducing 10/29 on the reference run.
  * Evidence (chunk, page) recorded for every found value, as the plan requires.
  * A full-paper (or oracle-chunk) diagnostic that decides the later experiment queue by a rule written before the run.
  * About 4 to 6 single-change experiments, each with a row in `docs/experiments_2b.md`.
  * A faithfulness check on a few unseen papers and one Claude Sonnet CLI confirmation at the end.
* **Out-of-Scope Non-Goals:**
  * Heavy reranker, contextual retrieval, HyDE (backlog #52 to #54).
  * The generation-model benchmark and the pgvector migration (Block D).
  * A pages table (#28), unless overlap is adopted.
  * Building more extraction gold before the first two experiments.

## Alternatives Weighed

* **Cross-encoder reranker over retrieved candidates.** Rejected by owner: latency on the harness CPU (backlog #52). The
  design lens notes the cut is not consistent with keeping a 110M to 137M embedder swap, which costs about the same CPU.
* **Contextual retrieval (LLM-written chunk context at ingest).** Rejected by owner: latency (backlog #53).
* **HyDE (an LLM-written hypothetical answer as the query).** Rejected by owner: latency (backlog #54).
* **Retrieval on the cluster GPU.** Rejected by owner: retrieval stays on the harness machine.

Reviewer proposals and what became of them (2026-11-30):

* **Oracle-chunk arm** [design]: adopted, as a diagnostic before the full-paper run (decision 11).
* **Full paper at 16k first, 32k only on a clear win** [zoom-out]: rejected by owner: the upper bound uses 32k for every
  paper that fits, so it covers 5 of 6 papers instead of 3; the free-memory check guards the shared GPU.
* **Cut candidates 5, 6 and 8** [design, zoom-out]: 5 and 8 cut; 6 limited to `bge-small-en-v1.5` (decisions 17, 18).
* **Token-budget context builder** replacing pinning and full paper with one parameter [inventive catalyst]: not
  decided; left to `/egm-draft` as an implementation choice for the scaffolding, since each experiment still changes
  one setting.

* **Token-based chunking with overlap (candidate 5).** Rejected by owner (2026-11-30): only 1 of 29 gold quotes starts
  in a cut-off tail, and overlap breaks `joined_runs`, the judge's chunk-pair check and the page-partition invariant.
  Returns only if the oracle run shows misses at chunk boundaries (backlog #32).
* **Section-aware retrieval (candidate 8).** Rejected by owner (2026-11-30): `pdf.py` reads plain text without font or
  heading information, so section detection would be a new, separately failing step; pinning pages 1-2 covers the
  abstract (backlog #32).
* **A 768-dimension embedder (nomic-embed-text, bge-base).** Rejected by owner (2026-11-30): needs a vector-column
  migration owned by Block D and costs more CPU time than the 2.9 s per paper of headroom.

## Key Decisions & Staging for Next Steps

Owner decisions (2026-11-29, brainstorm), still in force:

1. Primary retrieval metric "gold quote anywhere in the prompt" (10/29 on the reference); recall@5 beside it; pinned
   pages 1-2 count as in the prompt. Always read with correctness and latency.
2. Full-paper context on a 32k derived model after a free-memory check on the shared GPU, framed as "where is retrieval
   still needed".
3. Retrieval stays on the harness machine; no heavy reranker; reranker, contextual retrieval and HyDE in backlog #52 to #54.
4. One embedder experiment in Block C; Block D keeps the generation-model benchmark.
5. A faithfulness-only check on unseen papers at the end of Block C.
6. S1 items handed to Block C: (a) dropping an unfaithful guess to `not_found` is not an `extraction_found` loss; (b) a
   faithfulness win counts only beyond 2 plus the judge's repeat difference (0 today); (c) recall stays at depth 5
   whatever top-k.
7. Evidence enforcement (a `found` value without a verbatim evidence quote in the context becomes `not_found`;
   hyphenation and whitespace normalized in the match) is a measured experiment.
8. Parallel extraction reports real run time only, no gate. Loop 2 only if 3 or more gold fields stay missing after the
   best config while their passage exists.

Owner decisions (2026-11-30, on the review's open questions):

9. **Upper bound:** full paper for papers that fit in 32k, retrieval for the rest (the 42k paper). It is a diagnostic:
   it never moves the reference. If it wins, "full paper when it fits" becomes an ordinary S1 candidate.
10. **Judge for full-paper values:** re-calibrate `gpt-oss` at 32k on `calibration_v1` (30 cluster calls, no new owner
    labels), after a free-GPU-memory check before loading it.
11. **Oracle run:** a diagnostic before the full-paper run: the gold chunk replaces each field's rank-5 chunk, so
    extraction errors are measured apart from retrieval errors.
12. **Reading the diagnostics:** the reading rule for the upper bound is written in `docs/decisions.md` before it runs.
    Correctness calibration stays in backlog #49.
13. **recall@5 is report-only;** the new metric replaces it as the retrieval guard.
14. **Candidate 2 is split:** 2a pins pages 1-2 (with the matching prompt change, see 21); 2b removes chunks repeated
    across fields.
15. **Evidence recording** (value, verbatim quote, chunk, page per field; the `extractions` table) is a required "fix, no
    metric" step. Only enforcement (decision 7) is an experiment. *Superseded 2026-11-30 (drafting): the output change re-rolls
    every value, so evidence recording is a guarded fix, accepted by a new S1 verdict `accept fix` when no gate fails and
    no guard is worse.*
16. **Correctness as a guard for evidence enforcement only:** an S1 exception with its own `decisions.md` row. Keep if
    faithfulness improves and correctness does not drop.
17. **Embedder swap:** `bge-small-en-v1.5` (384 dimensions, so no vector-column migration) with its query prefix. Its
    512-token limit also removes the 256-token cut of backlog #33.
18. **Cut from Block C:** token-based chunking with overlap (candidate 5) and section-aware retrieval (candidate 8), to
    the backlog (#32). Candidate 5 comes back only if the oracle run shows misses at chunk boundaries.
19. **A keep needs wins from at least 2 papers.**
20. **Latency gate in Block C:** the S2 formula with the reference run's screening time, so screening noise (about 13 s
    on the estimate) does not use the headroom.
21. **Prompt line `extraction.py:129`** ("use only the limitations-related chunks"): the diagnostic runs (oracle, full
    paper) may adapt it; for pinning, the matching prompt change is part of the same experiment.
22. **Placebo run** (chunks reordered, nothing else changed) before the first experiment. Rule, written in
    `docs/decisions.md` before the first experiment: if the placebo moves correctness by 2 or more, the keep threshold
    becomes (placebo movement + 1). Agent's reading for the draft: this replaces the keep threshold on the target only;
    the "worse" threshold for guards stays at 2. It overrides S1 Alternative I (no noise-derived threshold), so its
    row says so.
23. **Sonnet confirmation:** `claude-sonnet-5-5` through the CLI; confirmed when Sonnet gives the same verdict as the
    selected judge on at least 80% of fields in the final champion run.
24. **Unseen papers:** about 5 included, non-gold papers from the three existing topics, so the Block D held-out topic
    stays untouched.
25. **Hand-written parts, marked in the design:** the question-style field queries and the evidence prompt. The agent
    shows file and line, the owner edits, the agent reviews and adds tests.

Order of work:

1. **Scaffolding** (agent, with tests): `context.json` per paper (what the extraction model was shown, read by the
   metric, the judge and evidence enforcement); the new metric in `scoring.py` and `compare.py`; a field value for
   pinned or full-paper context in `RetrievedChunk`; a chunk-list repository method carrying page and ordinal;
   provenance for the retrieval settings. It must reproduce 10/29 on the reference run before any experiment counts.
   The same commit as the design amends `plan_v2.md` Block C (goal, reranker, number of experiments).
2. **Oracle run** (diagnostic).
3. **Full paper where it fits** (diagnostic; 32k judge re-calibrated first).
4. **Placebo run.**
5. **Pick the final 4 to 5 experiments** from these results, out of: 2a pinning, 2b cross-field dedup, question queries
   (owner-written), hybrid BM25 + vector with RRF, `bge-small-en-v1.5`, evidence enforcement (owner-written prompt),
   and "full paper when it fits" if the upper bound wins. Evidence recording runs as the fix step before enforcement.
6. Unseen-paper faithfulness check, Sonnet confirmation, drift check and notes.

No open questions remain for the brainstorm.
