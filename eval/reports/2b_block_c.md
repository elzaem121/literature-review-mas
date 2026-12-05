# Phase 2b — Block C Report (Paper Reading)

- **Date:** 2026-12-04
- **Design:** [`docs/designs/phase2b.md`](../../docs/designs/phase2b.md) Part 3 & Part 3 Addendum
- **Frozen baseline:** [`eval/results/20261127T160606-phase1-e7f7169.json`](../results/20261127T160606-phase1-e7f7169.json)
- **Final Block C reference:** [`eval/results/20261203T163148-phase1-8a13fd8.json`](../results/20261203T163148-phase1-8a13fd8.json) (`CX-M+FB`)
- **Unseen 5-paper run:** [`eval/results/20261204T152950-phase1-1146c11.json`](../results/20261204T152950-phase1-1146c11.json)
- **Selected judge:** `gpt-oss-20b-ctx32k`, Prompt `v3` (`eval/judge.json`; `26/30` agree on `calibration_v1`, `14/16` unfaithful caught, `10/12` hard caught, `repeat_diff = 1`, `0` format failures)

## 1. End-to-End Progression (Same Judge: `gpt-oss-20b-ctx32k` Prompt `v3`)

| Metric | Frozen Baseline (`e7f7169`) | Evidence Fix `CF` (`c071bef`) | Final Reference `CX-M+FB` (`8a13fd8`) | Delta vs Baseline |
| --- | --- | --- | --- | --- |
| `prompt_recall` | 10/29 (34.5%) | 10/29 (34.5%) | **29/29 (100.0%)** | **+19** (19W/0L) |
| `extraction_found` | 25/29 (86.2%) | 28/29 (96.6%) | **29/29 (100.0%)** | **+4** (4W/0L) |
| `faithfulness` | 20/25 (80.0%) | 24/28 (85.7%) | **29/30 (96.7%)** (0 `qnic`) | **+4** paired (4W/0L) |
| `correctness` (`yes+partial`) | 16/25 (64.0%) | 17/28 (60.7%) | **26/29 (89.7%)** | **+7** paired (7W/0L) |
| `complete` (`yes` only) | 5/25 (20.0%) | 3/28 (10.7%) | **19/29 (65.5%)** | **+12** paired (12W/0L) |
| Verified `evidence` | n/a (v1) | 21/28 (75.0%) | **22/30 (73.3%)** | n/a |
| Mean extraction time | 7.4 s/paper | 11.1 s/paper | **13.9 s/paper** (8–23 s) | +6.5 s/paper |
| Failed calls / judge format failures | 0 / 0 | 0 / 0 | **0 / 0** | 0 |

## 2. What Changed (Kept vs Rejected)

- **Kept — `CS` (Scaffolding) & `CF` (Evidence recording):** Per-field `ExtractedField` schema (`status`, `value`, `block_id`, `quote`), `[Bn p.k]` block labels, `v2` evidence prompt, `has_evidence` verifier, `context.json`, and S1 amendments a–i.
- **Kept — `v2` Section-Aware Ingestion (`CHUNKER_VERSION="v2"`, migration `0003_chunk_sections.py`):** PyMuPDF ToC + font/bold heading parser tagging `section_title` and `section_role` (`front_matter`, `body`, `limitations`, `references`, `acknowledgements`, `appendix`), splitting mid-page only on `section_role` change. `CR-R1` (`exclude_roles = ("references", "acknowledgements")`) verified offline (`26/150` → `0/150` ref/ack blocks, `-3,679` tokens) and enabled on Tier-3 fallback.
- **Kept — `CX-M+FB` (3-Tier Subtractive 32k Context + Fast MoE Extractor):** `CONTEXT_FULL_BODY=true` (`no_refs` → `body_only` → `fields`, `27,500` tok / `3.2` chars/tok, `v2-full` with `[Bn p.k | section]` headers) paired with `qwen3.6:35b-a3b-ctx32k` (`EXTRACTION_REASONING_EFFORT=none`, thinking OFF, 22.2 GB / 100% GPU). Dominated `qwen3.6:27b` thinking ON (`D-D`, 125.9 s/paper) and thinking OFF (`D-E`, 39.2 s/paper) on both quality and speed.
- **Not kept — `CX-P3` (Fuller Prompt `v3`):** `complete` 19/29 (`+0`, 2W/2L vs `keep_threshold=4`), `correctness` 26/29 (`+0`), `faithfulness` 29/30 (`+0`, 30/30 `supported`, 1 `qnic`), `evidence` 24/30 (`+2`). Verdict: `no change`; unkept `v3` prompt/schema code reverted. Conditional `CX-PF` not triggered (`complete` 19/29 ≥ 10/29, 0 cross-field synthesis misses).
- **Not kept — `CX7` (Offline Evidence Enforcement, `C6`):** Running `eval/harness/enforce.py` on `20261203T163148-phase1-8a13fd8` dropped **1 unfaithful** field (`W4414975314:limitations`) and **7 faithful** fields (`W4405090304:dataset/task`, `W4416729275:method/limitations`, `W7127576860:dataset/main_findings/limitations`) — net **-6** (1 paper) vs the C6 bar of `+3` across ≥ 2 papers; `eval-compare FIX=1` returned **reject** (`extraction_found` `-7`, 0W/7L). Because `qwen3.6:35b-a3b` already achieves 96.7% faithfulness, strict single-block quote matching mainly rejects faithful multi-block syntheses.

## 3. Closing Checks (`C7`, `C8`, `C9`)

- **Loop 2 Trigger (`C8`):** **Not triggered.** Final reference has `extraction_found` = **29/29** (`0` `not_found` fields, below the `>= 3` trigger).
- **Unseen 5-Paper Check (`C7`, `20261204T152950-phase1-1146c11`):** Exercised all 3 tiers on saved unseen open-access PDFs (`3` Tier 1 `no_refs`, `1` Tier 2 `body_only`, `1` Tier 3 `fields` fallback on `W4414934022`), 0 failed calls, 0 judge format failures, mean extraction **12.7 s/paper** (9.4–17.2 s):
  - `found`: **22/25 (88.0%)**
  - Verified `evidence`: **19/22 (86.4%)** (`method` 5/5, `dataset` 4/4, `task` 5/5, `main_findings` 2/5, `limitations` 3/3)
  - `faithfulness` (`gpt-oss-20b-ctx32k` Prompt `v3`): **21/22 (95.5%)**, **0 `quote_not_in_context`**
- **Claude Sonnet Confirmation (`C7`, `eval/harness/confirm.py`), run 2026-12-05 with owner approval (`claude-sonnet-5-5`, 1 call/paper, 6 calls per run):** **CONFIRMED at the bar, with no margin.** On the final reference `20261203T163148-phase1-8a13fd8` Sonnet and the selected judge `gpt-oss-20b-ctx32k` (Prompt `v3`) give the same faithful/unfaithful class on **24/30 (80.0%, bar `>= 80%`)** `found` values (judge faithful `29/30` = 96.7%, Sonnet faithful `25/30` = 83.3%; both faithful 24, both unfaithful 0, Sonnet-only faithful 1, judge-only faithful 5, omitted 0; cost $0.41). All 6 disagreements: 5 are judge `supported` vs Sonnet `partial` (`W4405090304` dataset, main_findings, limitations; `W4414975314` main_findings; `W7127576860` dataset), 1 is judge `partial` vs Sonnet `supported` (`W4414975314:limitations`). So Sonnet is stricter than the judge, and the judge's 96.7% is likely optimistic: Sonnet's own number is 83.3%. Frozen baseline `20261127T160606-phase1-e7f7169` (informational, not the bar): agreement **18/25 (72.0%)**, judge faithful `20/25` (80.0%) vs Sonnet `17/25` (68.0%), cost $0.29; 7 disagreements (5 judge-only faithful, 2 Sonnet-only faithful incl. `W7127576860:task`, a judge `quote_not_in_context` flag). Direction holds: Sonnet also puts the final reference above the baseline (83.3% vs 68.0%). The `calibration_v1` short-context caveat on the judge's absolute numbers stays: report Sonnet's 83.3% beside the judge's 96.7%.
- **Clean-Up (`C9`):** Deleted temporary diagnostic adapters (`oracle.py`, `full_paper.py`, `placebo.py`) and their tests, removed the temporary `backfill` subcommand from `context_tools.py`, and removed unkept candidate settings (`extraction_prompt_version`, `extraction_thinking`, `extraction_max_tokens`) from `src/`. All saved outputs remain in `EVAL_DATA_DIR`.

## 4. Goal Checklist (`CG1`–`CG7`)

| Goal | Target | Result | Status |
| --- | --- | --- | --- |
| CG1 | Scaffolding reproduces 10/29 & 6/6 blocks | 10/29, 6/6 equal blocks, +0 tokens | Met |
| CG2 | `prompt_recall` > 10/29 | **29/29 (100%)** | Met |
| CG3 | Beats `CF` (`>16/29` corr, `>3/29` comp; ref bar `>=22/29`, `>=10/29`) | **26/29 (89.7%)** corr, **19/29 (65.5%)** comp | Met |
| CG4 | Faithfulness > frozen baseline (20/25 = 80.0%) | **29/30 (96.7%)**, +4 paired (4W/0L) | Met |
| CG5 | Evidence recorded per `found` field | Recorded & verified: 22/30 gold (73.3%), 19/22 unseen (86.4%); `CX7` enforcement rejected (drops 7 faithful vs 1 unfaithful) | Met (recording); enforcement rejected by C6 |
| CG6 | Latency budget | Moved to Block D (decision 2026-12-01); extraction mean 13.9 s/paper gold / 12.7 s/paper unseen | Moved to Block D |
| CG7 | 5 unseen papers + Sonnet confirmation >= 80% | Unseen **21/22 (95.5%)** faithful; Sonnet agreement **24/30 (80.0%)** on the final reference (baseline 18/25, 72.0%) | Met (Sonnet exactly at the bar) |
