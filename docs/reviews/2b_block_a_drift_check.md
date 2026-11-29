# Phase 2b Block A drift check

Date: 2026-11-29. Reviewer: the `egm:egm-codebase-details` subagent, read-only, against `docs/designs/phase2b.md`
(Part 2, Block A; Steps 1 to 6). The docs were edited while it read; it re-read the end-state files last. It could not
run `ruff` or `pytest`; the author ran both after the fixes (571 tests passed, ruff clean).

## Verdict

The code matches the design. Every numbered file in Steps 1 to 6 exists and does what the step says, the recorded
deviations hold in the code, and the A5 numbers in `eval/results/20261127T160606-phase1-e7f7169.json` match the report.
No layering break (nothing in `src/` imports `eval`). The unrecorded drift was one code defect, small code items and
stale docs; all but two nits are fixed in the Block A closing commit.

## Unrecorded drift and what was done

| # | Where | Finding | Resolution |
| --- | --- | --- | --- |
| D1 | `eval/harness/judge.py` (CLI) | `--set` not required for `--calibration` and `--rescore`: a `TypeError` instead of a message | Fixed: `parser.error`; test added |
| D2 | `eval/harness/text.py` | `quote_in_text` had no caller (dead code) | Fixed: deleted; report sentence corrected |
| D3 | `scoring.py`, `judge.py`, `compare.py`, `client.py`, `judge_clients.py` | `JUDGE_FILE`, `JUDGMENTS_DIR`, `OLLAMA_API_KEY` defined more than once | Skipped (nit): each copy is a path or key constant in its own module; to a later cleanup |
| D4 | `calibration.py` | S3 gate numbers (26/30, 7/8, 4/5) are inline literals | Skipped (nit): they are the S3 formulas, written once in `_ceil_ratio` calls with the formula in the docstring |
| D5 | `calibration.py` docstring | Said the set lives under `calibration_v1` | Fixed |
| D6 | design Step 5 item 43 | `format_failures` key missing | Fixed |
| D7 | `eval/calibration/calibration_v1/adjudication.md` | No i11 row; said v2 is the test | Fixed |
| D8 | the two v1 attempt records | Hold re-scored numbers, no `set` key | Noted in the report |
| D9 | `docs/STATUS.md` | Stale ("no judge passes") | Fixed |
| D10 | `eval/reports/2b_block_a.md` | Five stale status lines | Fixed: each marked superseded or rewritten |
| D11 | `docs/architecture.md` | "(Block A)" marks on built items | Fixed |
| D12 | `AGENTS.md`, `eval/README.md` | `SET=` and `--rescore`, `make eval-judge` missing | Fixed |
| D13 | `docs/backlog.md` #38 | "still runs with the default context" | Fixed |
| D14 | design Q7, `docs/decisions.md` | Q7 still "open" | Fixed: moot |
| D15 | design S3 and Step 5 items 41, 42 | Described the old quote check, revision rule and calibration API | Fixed: amended text |
| D16 | this file | Drift check file missing | This file |
| D17 | design status line | "ready for implementation" | Fixed |

## Recorded deviations (no action)

One revised prompt per judge and set; sets `calibration_v1` and `calibration_v2` with a required `--set`;
`calibration_v2` built and unused, v1 both development and test set; the `phase1-k3` adapter and a shared `_TopKAdapter`;
the span-wise quote check; prompt v2 (guideline, atomic claims); labels i16, i18, i20, i11 adjudicated; gpt-oss selected
(27/30, 14/16, 10/12, repeat difference 0, 3 attempts); `reasoning_effort=low` and `max_tokens=2048` for gpt-oss; Groq and
Claude CLI judges not built; correctness reported uncalibrated; the Block C Claude Sonnet confirmation. Sources:
`docs/decisions.md` 2026-11-28 and 2026-11-29 rows, and `eval/reports/2b_block_a.md`.
