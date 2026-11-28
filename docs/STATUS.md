# Status

> Where the project is now. Every commit updates it, unless its message contains `[no-status]` (`AGENTS.md`, "Definition of Done").
> Last updated: 2026-11-28 · state as of commit `facd1af` (a commit cannot name its own hash)

## Phase and block

- **Phase:** 2b — Pipeline (`v0.4`), `docs/plan_v2.md` section 10. Phase 2a is closed (tag `v0.3`).
- **Block:** A — Setup and judges. Goal: the full baseline is measured.
- **Reference run:** cluster baseline `eval/results/20261127T160606-phase1-e7f7169.json`.

## Last finished step

- Block A design Step 2 (A1, context length fix), closed in the two commits after `facd1af`:
  - `src/llm/settings.py` (new default `qwen2.5-coder:7b-ctx16k`, `min_context_length`, `truncation_margin_tokens`);
    `src/llm/ollama.py` (moved helpers, `check_context_lengths`, `context_length_for`, `ollama_version`,
    `PromptTruncatedError`, the prompt guard with its two checks); `get_llm(role, guard=...)`; the run-start check in the
    API and the eval run; the three provenance fields; `eval/ollama/models.txt`, `eval/harness/ollama_models.py`,
    `make ollama-models`; docs and tests. `make test` (439) and `make integration` (16) pass; ruff is clean.
  - Cluster checks (Ollama 0.40.14): `make ollama-models WHERE=cluster` twice gives "nothing to do"; `truncation_check`
    reports 8,860 tokens, no truncation; an eval run with `EXTRACTION_MODEL=qwen2.5-coder:7b` stops with the `num_ctx`
    message; the guard probe (a 20k-token extraction call, twice) raises `PromptTruncatedError` both times and a 5k
    control passes.
  - The probe first failed: Ollama 0.40.14 reports a cut prompt as `num_ctx / 2 + 2` ([findings F12](findings.md)).
    The owner chose option (a): the guard also compares the reported tokens with the message characters / 6
    (`decisions.md`, `phase2b.md` A1). Ticked: the plan box; backlog #38 is Done; `experiments_2b.md` row A1.

## Next step

- Design Step 3 (A2, decision rule code): `eval/harness/scoring.py` renames, `eval/harness/compare.py`,
  `eval/reference.json`, `make eval-compare`.

## Open decisions

- Q7 in the design: the judge call unit (per value or per paper) if the judge falls back to Groq or the Claude CLI.
  Decided only if that fallback is reached.

## Blockers

- None. The faithfulness judge needs about 30 owner calibration labels (at least 8 unfaithful, at least 5 hard)
  before its scores are trusted.
