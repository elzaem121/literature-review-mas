# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-12-01 · state as of commit `b9a0aa0` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** C — Paper reading (runs before Block B; decision 2026-11-29). Scaffolding done (CG1 passed); Step 3 (evidence fix CF) next. Block A is closed.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block C Steps 2a and 2b (scaffolding, C1 and C2, row `CS` in `docs/experiments_2b.md`):
  - `src`: `StoredChunk`, `list_chunks`, `rank_chunks` (`search_chunks` deleted); context builder in
    `src/pipeline/retrieval/` (`context.py`, `queries.py`, `embedding.py`; `src/pipeline/ingestion/retrieval.py`
    deleted); `ContextBlock` TypedDict and `build_messages` in `src/llm/prompts/extraction.py`; `context_blocks` in
    ingestion and extraction nodes; captured `v1_extraction_prompt.txt` and `v1_context.json` fixtures; regenerated
    `golden_run.json` (only the retrieval key changed).
  - `eval`: `ContextBlock`, `PaperContext`, `Retrieval` records; `eval/harness/tokens.py`, `context.py`,
    `context_tools.py` (`backfill`, `compare`); `run.py` writes `context.json` and supports `--retrieval-only`;
    `scoring.py` adds the `context` section (`prompt_recall`, `prompt_tokens`); `judge.py` and `calibration.py` read
    `context.json` (`rebuild_context` deleted); `compare.py` implements S1 amendments a–i; `keep_threshold: 2` in
    `eval/reference.json`; `FIX` and `RETRIEVAL_ONLY` in `Makefile`.
  - CG1 exit checks passed: backfilled `20261127T160606-phase1-e7f7169`, `20261128T215416-phase1-k2-8b88c65` and
    `20261129T135205-phase1-k3-d0d2abd`; re-scored reference gives `prompt_recall` = 10/29 with no other number
    changed; 0 new judge calls on the reference; retrieval-only run `20261130T214540-phase1-9c1f754` reproduces 6/6
    papers' blocks and prompt tokens identically.

## Next step

- Block C Step 3 (evidence fix `CF`): code, agent-written `v2` evidence prompt (`src/llm/prompts/extraction.py`),
  `has_evidence` (`src/pipeline/extraction/evidence.py`), node/adapter/scoring/UI updates and tests are implemented
  (pending owner review of the `v2` prompt). Next: cluster run, `make eval-judge`, `make eval-compare FIX=1`, and row
  `CF` in `docs/experiments_2b.md`.
- The owner runs `make eval-sync` (backfilled `context.json` files, retrieval-only run, calibration folders and judgments).

## Open decisions

- None open for Block C's design. Optional: trim Part 3 before implementation (it grew in review). The Sonnet
  confirmation sends chunks off the machine; the owner approves it when it runs. Optional: label `calibration_v2`
  (backlog #48).

## Blockers

- None.
