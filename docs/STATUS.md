# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-28 · state as of commit `facd1af` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** A — Setup and judges. Goal: the full baseline is measured.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block A design Step 2 (A1, context length fix), code and tests, in the commit that follows `facd1af`:
  - `src/llm/settings.py` (new default `qwen2.5-coder:7b-ctx16k`, `min_context_length`, `truncation_margin_tokens`);
    `src/llm/ollama.py` (moved helpers, `check_context_lengths`, `context_length_for`, `ollama_version`,
    `PromptTruncatedError`, `install_prompt_guard`); `get_llm(role, guard=...)`; the run-start check in the API and the
    eval run; the three provenance fields; `eval/ollama/models.txt`, `eval/harness/ollama_models.py`,
    `make ollama-models`; docs and tests. `make test` (434) and `make integration` (16) pass; ruff is clean.
  - Cluster checks (Ollama 0.40.14): `make ollama-models WHERE=cluster` twice gives "nothing to do" (the base digest
    matches the pin); `truncation_check` reports 8,860 tokens, no truncation; an eval run with
    `EXTRACTION_MODEL=qwen2.5-coder:7b` stops with the `num_ctx` message. **The guard probe (verification 3) failed.**
  - **The step is not closed:** the "Pipeline context length" box in `docs/plan_v2.md`, backlog #38 and the
    `experiments_2b.md` row wait for the guard decision below.

## Next step

- Owner decision on the guard (below), then fix and re-run the guard probe on the cluster; then tick the box, set #38
  to Done and add the "fix, no metric" row. After that, design Step 3 (A2, decision rule code).

## Open decisions

- **Guard cannot see truncation on the cluster's Ollama (found 2026-11-28).** `phase2b.md` A1 assumes a truncated prompt
  is reported near `num_ctx`. On Ollama 0.40.14 with `qwen2.5-coder:7b-ctx16k` (`num_ctx` 16384) it is not: chat
  prompts of 15,630 tokens are reported as 15,630, but 18,230, 26,030 and 39,030 tokens are all reported as 8,194
  (`num_ctx / 2 + 2`), with `finish_reason` and the native `prompt_eval_count` showing nothing else. So a 20k-token
  extraction call returned a normal answer twice and no `PromptTruncatedError` was raised. The laptop's 0.34.4
  reported `num_ctx + 2`. Options: (a) add a second check that compares the reported count with a tokenizer-free lower
  bound from the message characters (for example characters / 6), which flags 8,194 reported for about 108,000
  characters and passes an honest 8,194 (recommended); (b) also flag a count of `num_ctx / 2 + 2`, which depends on
  this Ollama version; (c) drop the per-call guard and rely on the run-start check and `truncation_check` (design
  Alternative E).
- Q7 in the design: the judge call unit (per value or per paper) if the judge falls back to Groq or the Claude CLI.
  Decided only if that fallback is reached.

## Blockers

- None. The faithfulness judge needs about 30 owner calibration labels (at least 8 unfaithful, at least 5 hard)
  before its scores are trusted.
