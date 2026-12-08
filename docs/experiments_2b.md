# Phase 2b experiments

One row per experiment (`docs/plan_v2.md`, Phase 2b rules): one change, measured on the cluster and compared with the
reference run named in `eval/reference.json` (it starts as the cluster baseline `20261127T160606-phase1-e7f7169`). A
change is kept under the decision rule in [phase2b.md](designs/phase2b.md) S1. A kept row carries the `eval-compare`
block and a comparison against the frozen baseline, for information.

| ID | Date | Block | Change | Metric | Before | After | Other metrics | Decision | Commit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | 2026-11-28 | A | #38: derived 16k model as default; fix, no metric | none (fix) | n/a | n/a | cluster checks: no truncation at 8,860 tokens; guard raises on a 20k-token prompt | fix, no metric | see git log |
| CS | 2026-11-30 | C | Scaffolding (Steps 2a, 2b): context builder in `src`, `context.json`, `prompt_recall`, retrieval-only runs, S1 amendments a–i | none (fix) | n/a | n/a | CG1: `prompt_recall` 10/29 on reference, no other number changed, 0 new judge calls, retrieval-only run `20261130T214540-phase1-9c1f754` equal blocks 6/6 and +0 tokens on all 6 papers | fix, no metric | see git log |
| CF | 2026-12-01 | C | Evidence fix (Step 3): per-field schema (`status`, `value`, `block_id`, `quote`), `[Bn p.k]` block labels, agent-written `v2` evidence prompt, `has_evidence` matcher, adapter/scoring/UI updates (`20261201T070129-phase1-c071bef`) | none (`FIX=1`) | faith 20/25, corr 7/25, found 25/29, prompt_recall 10/29, evidence n/a | faith 25/28 (+2), corr 6/28 (-1), found 28/29 (+3), prompt_recall 10/29 (+0), evidence 21/28 (75.0%) | screening 0/0, 0 failed calls, 0 judge format failures; latency 200 s vs 174.48 s budget (ref screening time, report-only in Block C, decision 2026-12-01) | accept fix (new reference) | `c071bef` |
| CD1 | 2026-12-01 | C | Oracle diagnostic (Step 4): `ADAPTER=oracle` injects each missing gold chunk (or 2 consecutive same-page chunks) into rank 5 of its field section (`20261201T075035-oracle-1f23efa`) | diagnostic, not compared | corr 6/29 (6/28 judged), faith 25/28, found 28/29, prompt_recall 10/29, evidence 21/28 (75.0%) | corr 7/29 (+1 abs; paired 5W/4L, +1), faith 28/29 (paired 3W/1L, +2), found 29/29 (+1), prompt_recall 29/29 (+19), evidence 17/29 (58.6%) | 0 boundary misses (3 quotes spanned 2 same-page chunks, all swapped); 22/29 wrong with gold chunk present; screening 0/0, 0 failed calls, 0 judge format failures; latency 180 s (ref screening time, report-only) | diagnostic, not compared (ref unchanged; gain +1 < +2 -> CX2–CX5 drop to at most 2, owner picks; 0 boundary misses -> #32 stays out) | `1f23efa` |
| D-A | 2026-12-01 | C | Rank-1 oracle diagnostic (extra, eval-only): `ADAPTER=oracle-r1` places every gold chunk (or 2 consecutive same-page chunks) at rank 1 of its field section (`20261201T082026-oracle-r1-b4bb62e`) | diagnostic, not compared | ref: corr 6/29, faith 25/28; CD1: corr 7/29, faith 28/29 | corr 9/29 (+3 abs / +2 paired vs ref; +2 abs / +2 paired vs CD1), faith 26/29 (+0 paired vs ref; -2 paired vs CD1, 3 `quote_not_in_context`), found 29/29, prompt_recall 29/29, evidence 17/29 (58.6%) | gold chunk cited 19/29 (vs 10/29 in CD1); screening 0/0, 0 failed calls, 0 judge format failures; latency 195 s (ref screening time, report-only) | diagnostic, not compared (ref unchanged; D-A − CD1 = +2 < +3 bar -> position helps modestly, 20/29 still wrong at rank 1) | `b4bb62e` (dirty) |
| D-B | 2026-12-01 | C | 14B non-coder Qwen oracle diagnostic (extra, eval-only): `ADAPTER=oracle-nothink`, `EXTRACTION_MODEL=qwen3:14b-ctx16k` (thinking off via `reasoning_effort="none"`, 20 GB / 100% GPU), rank-5 CD1 context (`20261201T084937-oracle-nothink-b4bb62e`) | diagnostic, not compared | ref: corr 6/29, faith 25/28; CD1: corr 7/29, faith 28/29 | corr 7/29 (7/26 judged; +1 abs / +2 paired vs ref; +0 abs / +0 paired vs CD1), faith 21/26 (-2 paired vs ref; -4 paired vs CD1; 4 of 5 unfaithful are `quote_not_in_context` flags), found 26/29 (-2 vs ref, -3 vs CD1), prompt_recall 29/29, evidence 20/26 (76.9%) | gold chunk cited 17/26 (vs 10/29 in CD1); screening 0/0, 0 failed calls, 0 judge format failures; latency 293 s (ref screening time, report-only) | diagnostic, not compared (ref unchanged; D-B − CD1 = +0 < +4 bar; inspection reveals severe uncalibrated correctness-judge strictness against 1-sentence `gold_quote` on 6–8 accurate/richer 14B answers) | `b4bb62e` (dirty) |
| D-C | 2026-12-01 | C | 27B thinking oracle diagnostic (extra, eval-only): `ADAPTER=oracle-think`, `EXTRACTION_MODEL=qwen3.6:27b-ctx16k` (thinking ON, `max_tokens=6144`, 17 GB / 100% GPU), rank-5 CD1 context, 180 s/paper time guard (`20261201T220840-oracle-think-9f360a7`) | diagnostic, not compared | v3 ref: corr 16/28, comp 3/28, faith 25/28; CD1: corr 18/29, comp 3/29, faith 28/29 | v3 corr 18/20 (18/29 overall; paired +4 vs ref, +2 vs CD1, +0 vs D-A, +0 vs D-B), v3 comp 8/20 (8/29 overall; paired +7 vs ref, +6 vs CD1, +7 vs D-A, +4 vs D-B), faith 16/20 (3 `quote_not_in_context`), found 20/29, evidence 20/20 (100%), prompt_recall 29/29 | 2 failed calls (`W4405090304`, `W7127576860` tripped 16k `PromptTruncatedError` guard: `10,232+6,144` and `10,641+5,505 >= 16,128`); extraction 94.1–155.6 s/paper (mean 122.9 s, all < 180 s guard); 0 judge format failures; latency 1304 s (report-only) | diagnostic, not compared (ref unchanged; 18/20 = 90% corr and 8/20 = 40% comp on the 4 papers fitting 16k proves 7B model, not `v2` prompt/blocks, was the main bottleneck; thinking ON + 25 oracle blocks overflows 16k on 2/6 papers) | `9f360a7` (dirty) |
| D-D | 2026-12-01 | C | 27B thinking full-paper diagnostic (extra, eval-only): `ADAPTER=full-think`, `EXTRACTION_MODEL=qwen3.6:27b-ctx32k` (thinking ON, `max_tokens=6144`, 20.1 GB / 100% GPU), full paper where `chars/3 <= 28,000` (4/6 papers), fallback to normal `phase1` blocks for oversized papers (`W4414975314`, `W7127576860`), 180 s/paper time guard, correctness-only (`20261201T222717-full-think-9f360a7`) | diagnostic, not compared | v3 ref: corr 16/28, comp 3/28; CD1: 18/29, 3/29; D-A: 21/29, 2/29; D-B: 19/26, 5/26; D-C: 18/20, 8/20 | v3 corr 19/29 (65.5%; paired +2 vs ref, +1 vs CD1, -2 vs D-A, -2 vs D-B, -2 vs D-C), v3 comp 10/29 (34.5%; paired +6 vs ref, +7 vs CD1, +8 vs D-A, +3 vs D-B, -1 vs D-C), faith skipped, found 29/29, evidence 26/29 (89.7%), prompt_recall 21/29 | 4 full papers (19 fields): 15/19 corr, 7/19 comp (3 shared with D-C: 15/15 corr, 7/15 comp vs D-C 14/15, 5/15); 2 fallback papers (10 fields): 4/10 corr, 3/10 comp; 0 failed calls; extraction 104.3–156.6 s/paper (mean 125.9 s, all < 180 s guard); 0 judge format failures; latency 1331 s (report-only) | diagnostic, not compared (ref unchanged; highest `complete` 10/29 and 15/15 corr on 3 shared full papers, while 2 oversized fallback papers still lose 5/10 fields to retrieval misses) | `9f360a7` (dirty) |
| CR-R1 | 2026-12-03 | C | Offline retrieval screen (Step R2, CR3): `RETRIEVAL_EXCLUDE_REFERENCES=true` excludes `references` and `acknowledgements` in `rank_chunks` on `v2` chunks (`RETRIEVAL_ONLY=1`, run `20261203T073053-phase1-825cbf0`) | `prompt_recall` (offline) | prompt_recall 10/29; ref/ack blocks 26/150 (17.3%); total prompt tokens 50,625 | prompt_recall 10/29 (0W/0L, net +0); ref/ack blocks 0/150 (0.0%); total prompt tokens 46,946 (-3,679) | CPU retrieval 1.113 s/paper mean (max 2.670 s on 59p `W4414975314`, all ≤ 3 s/paper); `includes_text.py` Tier-3 rate 1/16 (6.2% < 15% gate) -> `CR-R2`/`CR-R3` not triggered (deferred to Phase 3 Library QA); `CR-R4` deferred to Block D | verified offline, enabled by default on Tier-3 fallback (ref unchanged; B3 gate preserved until `CX-M+FB`) | `3332bde` |
| D-E | 2026-12-03 | C | Fast 32k full-body diagnostic (Step R3, CR4): `CONTEXT_FULL_BODY=true` (3-tier subtractive 32k, `v2-full`, 5 Tier-1 `no_refs` + 1 Tier-2 `body_only`), `EXTRACTION_MODEL=qwen3.6:27b-ctx32k` (17.5 GB / 100% GPU), thinking OFF (`EXTRACTION_REASONING_EFFORT=none`, verified 0 reasoning tokens), 180 s/paper guard (`20261203T143625-phase1-3332bde`) | diagnostic, not compared | CF Ref (`16k` judge): corr 16/28, comp 3/28, faith 25/28, found 28/29, prompt_recall 10/29, ev 21/28 (75.0%) | `16k` corr-only: corr 24/29 (+7 paired, 8W/1L), comp 18/29 (+14, 15W/1L); `32k` judge: corr 25/29 (86.2%), comp 17/29 (58.6%), faith 24/30 (80.0%; 29/30 `supported`, 5 `quote_not_in_context`, 1 `partial`), found 29/29, prompt_recall 29/29, ev 22/30 (73.3%) | screening 0/0, 0 failed calls, 0 judge format failures; extraction 22.8–70.0 s/paper (mean 39.2 s, 3.2x faster than D-D); latency 480 s (ref screening time, report-only) | diagnostic, not compared (ref unchanged; Pareto #2 behind `D-F1`; 32k judge long-context `qnic` caveat noted for Step R4) | see git log |
| D-F1 | 2026-12-03 | C | Fast 32k full-body MoE diagnostic (Step R3, CR4): `CONTEXT_FULL_BODY=true` (3-tier subtractive 32k, `v2-full`), `EXTRACTION_MODEL=qwen3.6:35b-a3b-ctx32k` (22.2 GB / 100% GPU), thinking OFF (`EXTRACTION_REASONING_EFFORT=none`, verified 0 reasoning tokens), 180 s/paper guard (`20261203T144409-phase1-3332bde`) | diagnostic, not compared | CF Ref (`16k` judge): corr 16/28, comp 3/28, faith 25/28, found 28/29, prompt_recall 10/29, ev 21/28 (75.0%) | `16k` corr-only: corr 26/29 (+9 paired, 10W/1L), comp 19/29 (+15, 16W/1L); `32k` judge: corr 26/29 (89.7%), comp 19/29 (65.5%), faith 20/30 (66.7%; 29/30 `supported`, 9 `quote_not_in_context`, 1 `partial`), found 29/29, prompt_recall 29/29, ev 22/30 (73.3%) | screening 0/0, 0 failed calls, 0 judge format failures; 24/24 correct across 5 of 6 papers (all 3 `no` on `W7127576860`: 2 judge strictness + 1 alternate valid limitation); extraction 8.1–22.6 s/paper (mean 13.6 s, 9.2x faster than D-D); latency 223 s (ref screening time, report-only) | diagnostic, not compared (ref unchanged; clear Pareto winner on quality & speed, strictly dominating `D-E` and `D-D`; `D-G` not triggered; 9 long-context `qnic` flags by `gpt-oss-20b-ctx32k` flagged for Step R4) | see git log |
| D-F2 | 2026-12-03 | C | Capped thinking-ON MoE diagnostic (Step R3, CR4): `CONTEXT_FULL_BODY=true`, `EXTRACTION_MODEL=qwen3.6:35b-a3b-ctx32k`, thinking ON (default) with `EXTRACTION_MAX_TOKENS=3072`, 180 s/paper guard (`20261203T144923-phase1-3332bde`) | diagnostic, not compared | CF Ref: 0 failed calls, found 28/29 | 0/29 found, 6/6 extraction failures (5 `IncompleteOutputException` at `max_tokens=3072`, 1 `PromptTruncatedError` on `W7127576860` at `30,031 + 2,736` tokens) | prompt_recall 29/29; extraction 29.9–42.0 s/paper (mean 34.0 s) before failing; 0 judged fields | diagnostic, not compared (ref unchanged; thinking ON capped at 3,072 tokens is non-viable on `qwen3.6:35b-a3b`) | `8a13fd8` |
| CX-M+FB | 2026-12-03 | C | Paired promotion of CR4 winner (Step R4, CR5): `EXTRACTION_MODEL=qwen3.6:35b-a3b-ctx32k` (`EXTRACTION_REASONING_EFFORT=none`, thinking OFF, 22.2 GB / 100% GPU) + `CONTEXT_FULL_BODY=true` (3-tier subtractive 32k, `v2-full`, `[Bn p.k \| section]`, 5 Tier-1 `no_refs` + 1 Tier-2 `body_only`), judged by promoted `gpt-oss-20b-ctx32k` Prompt `v3` (`20261203T163148-phase1-8a13fd8`) | `correctness` (S1 amendment i) | CF Ref (`32k` v3 judge): corr 17/28, comp 3/28, faith 24/28 (0 `qnic`), found 28/29, prompt_recall 10/29, ev 21/28 (75.0%) | corr 26/29 (89.7%, paired +8: 9W/1L across 4 papers), comp 19/29 (65.5%, +15: 16W/1L), faith 29/30 (96.7%, +3: 3W/0L, 0 `qnic`), found 29/29 (+1), prompt_recall 29/29 (+19), ev 22/30 (73.3%) | screening 0/0, 0 failed calls, 0 judge format failures; vs frozen baseline (`32k` v3): corr +7 (7W/0L), comp +12 (12W/0L), faith +4 (4W/0L), found +4, prompt_recall +19; mean extraction 13.9 s/paper (8–23 s); latency 225 s (ref screening time, report-only) | **keep** (new reference + defaults promoted) | `e89e4de` |
| CD3 | 2026-12-03 | C | Non-destructive `full`-mode placebo (Step R4, CR5): `ADAPTER=placebo` relabels `[Bn]` → `[Pn]` and replaces `--- PAPER CHUNK ---` with `=== PASSAGE ===` while preserving exact reading order and text, on promoted `CX-M+FB` defaults (`20261203T171202-placebo-8a13fd8`) | diagnostic, not compared (`FIX=1`) | CX-M+FB Ref: corr 26/29, comp 19/29, faith 29/30 (0 `qnic`), found 29/29, prompt_recall 29/29, ev 22/30 | corr 23/29 (paired -3: 0W/3L, movement 3), comp 17/29 (paired -2: 2W/4L, movement 2), faith 29/30 (paired +0: 1W/1L, 1 `qnic`), found 29/29 (+0), prompt_recall 29/29 (+0), ev 22/30 (73.3%) | screening 0/0, 0 failed calls, 0 judge format failures; mean extraction 13.5 s/paper (9–23 s); latency 224 s (ref screening time, report-only); all 3 `correctness` losses are uncalibrated judge noise on nearly identical outputs (`W4414975314:dataset`, `W4405090304:dataset/main_findings`) | diagnostic, not compared (ref unchanged; `keep_threshold` raised to `4` in `eval/reference.json`; tripwire settled 2026-12-04) | `e89e4de` |
| CX-P3 | 2026-12-04 | C | Fuller-answer extraction Prompt `v3` (Step R4, CR5): `EXTRACTION_PROMPT_VERSION=v3` (`v3-full`, 1–3 sentence cross-block synthesis, single-block verbatim `quote` anchor, tighter `limitations` excluding prior-work gaps, matching `schemas.py` descriptions) on promoted `CX-M+FB` defaults (`20261204T144734-phase1-e89e4de`) | `complete` (S1 amendment i, `keep_threshold=4`) | CX-M+FB Ref: comp 19/29, corr 26/29, faith 29/30 (0 `qnic`), found 29/29, prompt_recall 29/29, ev 22/30 (73.3%) | comp 19/29 (65.5%, paired +0: 2W/2L), corr 26/29 (89.7%, +0: 0W/0L), faith 29/30 (96.7%, +0: 1W/1L, 1 `qnic`, 30/30 `supported`), found 29/29 (+0), prompt_recall 29/29 (+0), ev 24/30 (80.0%, +2) | screening 0/0, 0 failed calls, 0 judge format failures; mean extraction 15.2 s/paper (11–24 s); latency 242 s (ref screening time, report-only); `CX-PF` not triggered (`complete` 19/29 >= 10/29 and 0 cross-field synthesis misses) | **no change** (ref unchanged; unkept `v3` code reverted) | `1146c11` |
| CX7 | 2026-12-04 | C | Offline evidence enforcement (Step R5, C6): `eval/harness/enforce.py` turns `found` values without verified evidence (`evidence is None`) into `not_found` on `CX-M+FB` reference (`20261203T163148-phase1-8a13fd8-enforced`) | C6 rule + `FIX=1` | CX-M+FB Ref: found 29/29, faith 29/30, ev 22/30 (73.3%) | dropped_unfaithful 1 (1 paper: `W4414975314:limitations`), dropped_faithful 7 (3 papers), net -6 (vs C6 bar +3 across >=2 papers); `eval-compare FIX=1`: `extraction_found` -7 (0W/7L, worse) | `screening` 0/0, `prompt_recall` +0, `faithfulness` +0, `correctness` +0, 0 failed calls; `C8` Loop 2 not triggered (0 `not_found` on reference) | **reject** (ref unchanged; enforcement not enabled in `src/`) | see git log |
| B1 | 2026-12-05 | B | Step B1: S1 amendments, search judge (`gpt-oss-20b-ctx32k`, `reasoning_effort=low`, temp 0) and live-search scaffolding; validation on the 60 gold screening papers (judge identity `f38aa0c53da5+0ed83261d2eb`, prompt `593fb18e7982`, Ollama 0.40.14) | search-judge gate (S1 amendments, Part 4 B1) | gate bars: agree >= 48/60, 0 format failures, include bias <= 2, binary include >= 52/60 | agree 56/60, 0 format failures, judge includes 20 vs gold 22 (bias 2), binary include 58/60 | confusion (gold -> judge): include 20 inc / 2 exc; exclude 35 exc / 1 unc; uncertain 1 exc / 1 unc; 69,990 prompt + 18,343 completion tokens. **Include-bias bar passed at exactly the limit (20 vs 22): the judge leans conservative** (2 gold includes judged exclude: `W4220861150` read as a review, `W4414934022` read as method not evaluation); a one-paper drift on re-validation fails the bar | gate PASSED (no keep/reject: no system change) | see git log |
| B3 | 2026-12-05 | B | Step B3: ingestion fixes: #40 PDF fallback (ordered OpenAlex candidates, `%PDF-` check, `citation_pdf_url`), #34 skip a paper without `openalex_id`, #35 merge on upsert, one extraction per `paper_id`; run `20261205T133606-phase1-1dbfcd8` on the current settings, `eval-compare FIX=1` against `20261203T163148-phase1-8a13fd8` | BG3: retrievable gold-include PDFs (`check_pdfs`); `FIX=1` guards | 15/22 (2026-11-27, one attempt) | **17/22** (15 own URL, 1 other location, 1 `citation_pdf_url`; 5 fail: t1 4, t3 1; goal > 15 met). First `FIX=1`: `faithfulness` -2 (0W/2L), `correctness` -2 (0W/2L), `complete` 1W/2L, `extraction_found` +0 (29/29), `prompt_recall` +0, include gate pass, 0 failed calls | `context.json` and `extraction.json` are byte-identical to the reference, and the eval adapter never calls `fetch_pdf`, `upsert_paper` or `extraction_node`, so the run measures judge noise on identical input: 4 correctness verdict flips (`W4405090304` dataset/task/main_findings, `W7162423762` dataset), 1 faithfulness verdict flip (`W4405090304:dataset` supported to partial) and 1 `quote_not_in_context` flag (`W7127576860:dataset`, judge rewrote its quote). Latency 227 s (report-only). Reference unchanged | fix, no output change; `FIX=1` first printed reject on judge noise only. After backlog #59 (cross-run, content-addressed judge cache) the run was re-judged with 0 calls and re-scored: 0 wins and 0 losses on every metric, verdict accept fix. Owner: keep B3, no revert. Reference unchanged | see git log |
| BX-SC1 | 2026-12-05 | B | Step B4: screening prompt `v2` (numbered criteria, per-criterion checks before the reasoning, decision derived in Python) + `#37` (`uncertain` papers go downstream); run `20261205T210315-phase1-b9d8c11`, `SCREENING_PROMPT_VERSION=v2`, frozen search, `qwen2.5-coder:7b-ctx16k`; judged with `make eval-judge`, compared with `TARGET=screening_exclude` against `20261203T163148-phase1-8a13fd8` | `screening_exclude` (BG4: > 8/36, include gate) | `screening_exclude` 8/36; `screening_include` 22/22; 0 uncertain; 0 failed | `screening_exclude` 19/36 (12W/1L, **+11**); `screening_include` 10/22 (0W/**11L**); decisions 29 exclude, 21 include, 8 uncertain, 2 failed; **include gate FAIL** (11 gold includes excluded or failed, 1 uncertain); **failed-calls gate FAIL** (2 vs 0); every extraction guard +0 (judge cache hits, 0 format failures); latency 269 s (report-only) | **reject.** Of the 11 gold includes lost, 10 `exclude` + 1 `failed`; 9 of the 10 `exclude` come from one check, `I4` marked `not_met`: 6 times on a negated criterion (t1 `I4` "the sample is not clinical", evidence "not clinical": the model reads the negation as the failure) and 3 times with evidence "not stated in title/abstract", against the prompt's own rule that missing information is `unclear`. The 10th is `W4220861150`: `E5` triggered ("a review of previous research literature"), the paper the search judge also read as a review. The 11th: a failed call. Gold exclude -> `uncertain` 5 (not wins), the `uncertain` gold include is `W4414934022` (`I2`, `E2` unclear). 2 failed calls are `PaperScreeningResponseV2` validation errors (a `status` outside the three allowed words). The exclude gain is real (+11, 12W/1L) but is paid for with half of the gold includes | `v2` stays off (default `v1`, `eval/reference.json` and `golden_run.json` unchanged, plan box not ticked). `BX-SC2` (one prompt revision, decisions row 2026-12-05 rule 3) not run: owner decides | `b9d8c11` |
| BX-SC2 | 2026-12-05 | B | Step B4 (one allowed revision): prompt `v2` rewritten (negated criteria restated positively, missing information is `unclear`, separate status vocabularies) + Python safeguard (`not_met`/`triggered` with empty or "not stated" evidence counts as `unclear`); same 7B model; run `20261205T213021-phase1-ffe18e5`, `SCREENING_PROMPT_VERSION=v2`, frozen search, judged, compared with `TARGET=screening_exclude` against `20261203T163148-phase1-8a13fd8` | `screening_exclude` (BG4: > 8/36, include gate) | `screening_exclude` 8/36; `screening_include` 22/22; 0 uncertain; 0 failed | `screening_exclude` 15/36 (8W/1L, **+7**); `screening_include` 10/22 (0W/**7L**); decisions 23 exclude, 22 include, 14 uncertain, 1 failed; **include gate FAIL** (7 gold includes excluded, 5 uncertain > 3); **failed-calls gate FAIL** (1 vs 0); extraction guards +0; screening 189 s and 179 s per pass (report-only latency 271 s) | **reject.** Against `BX-SC1`: lost gold includes 11 -> 7 (+5 uncertain), failed 2 -> 1, `screening_exclude` +11 -> +7, 8 gold excludes became `uncertain` (not wins). The safeguard worked as built: 4 gold includes whose `I4` was `not_met` on "not stated in title/abstract` evidence (`W7202161519`, `W4416729275`, `W4284884960`, `W3088040135`) moved from `exclude` to `uncertain`. Rule (a) did not work: 6 gold includes (`W7116046191`, `W3115830797`, `W7162423762`, `W4393202030`, `W4403274833`, `W4393320957`) still got `I4` `not_met` with evidence "not clinical" (the 7B model restates the criterion, then marks the wrong status), and `W4220861150` is `exclude` through `E5` (a review). `W4414934022` is `uncertain` (`I2`, `E2` unclear). The failed call is `W6940620888`, a gold exclude | `v2` is not kept for the 7B model; default stays `v1`; reference, `golden_run.json` and plan box unchanged; no further prompt revision (decisions row, rule 2) | `ffe18e5` |
| BX-SC3 | 2026-12-05 | B | Step B4: the `BX-SC2` prompt `v2` and evidence safeguard with `SCREENING_MODEL=qwen3.6:35b-a3b-ctx32k` and `SCREENING_REASONING_EFFORT=none` (thinking off, as in `CX-M+FB`); run `20261205T213915-phase1-cb446f2`, frozen search, judged, compared with `TARGET=screening_exclude` against `20261203T163148-phase1-8a13fd8` (and printed against `BX-SC2` for the model effect) | `screening_exclude` (BG4: > 8/36, include gate) | `screening_exclude` 8/36; `screening_include` 22/22; 0 uncertain; 0 failed | `screening_exclude` 23/36 (16W/1L, **+15**); `screening_include` 13/22 (0W/**2L**); decisions 25 exclude, 17 include, 18 uncertain, 0 failed; **include gate FAIL** (2 gold includes excluded, 7 uncertain > 3); failed-calls gate pass (0 vs 0); extraction guards +0; screening 341 s and 338 s per pass (7B: about 180 s; latency 338 s, report-only). Against `BX-SC2`: `screening_include` +5/0, `screening_exclude` +8/1 | **reject**, by the include gate only, and with the best target of the three screening runs. Gold includes that changed (9 of 22; 13 stayed `include`): 2 `exclude` (`W4220861150`: `E5` triggered, "review of previous research literature", the same paper the 7B model and the search judge read as a review; `W4403274833`: `E5` triggered on the phrase "this survey research", the model read a survey method as a survey paper) and 7 `uncertain` (`W4284884960`, `W4414934022`, `W4402705039`, `W7125105280`, `W7137825607`, `W4386525601`, `W4221154976`), all with `I4`/`E4` or `I3`/`E3` `unclear` (4 of them "not stated in title/abstract"). The negated `I4` is no longer the cause (the 35B model reads it correctly). 10 gold excludes became `uncertain` (not wins); 3 gold excludes stayed `include`. The remaining failures are the model saying it cannot tell (7 includes, 10 excludes), not wrong exclusions | Not kept: default stays 7B, `v1`; reference, `golden_run.json` and plan box unchanged; finding F15 in `docs/findings.md` (decisions row, rule 2). Latency cost of the model: about 1.9x on screening | `cb446f2` |
| BX-SC3-adopt | 2026-12-08 | B | Owner adoption of `BX-SC3` as the default screening config (`qwen3.6:35b-a3b-ctx32k`, prompt `v2` + safeguard, thinking off); the reference becomes run `20261205T213915-phase1-cb446f2` (no new run) | none (owner decision) | reference `20261203T163148-phase1-8a13fd8` | the `BX-SC3` run, judged (`gpt-oss-20b-ctx32k`); numbers in row `BX-SC3` | Include gate amended post hoc (no `uncertain` cap); 2 lost gold includes are `E5` false triggers, `W4220861150` verified as a correct gold include; latency budget unchanged | keep (owner decision, 2026-12-08; the `BX-SC3` verdict `reject` stands) | `ac70255` |

## Comparison blocks

### CF — `20261201T070129-phase1-c071bef` vs reference / frozen baseline `20261127T160606-phase1-e7f7169`

**eval-compare** candidate `20261201T070129-phase1-c071bef` against reference `20261127T160606-phase1-e7f7169`

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `search_precision` | not measured | | | not measured until Block B |
| `retrieval_recall` (report only) | 0 | 0 | +0 | no |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 3 | 0 | +3 | no |
| `faithfulness` | 4 | 2 | +2 | no |
| `correctness` | 3 | 4 | -1 | no |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | pass | 0 gold includes newly missed (0 allowed) |
| failed-calls gate | pass | candidate 0, reference 0 |
| latency gate | report only | candidate 200 s, budget 174 s (ref screening time) |

Verdict: **accept fix** (fix)

Warning: runs differ in Ollama version unrecorded vs 0.40.14

### CD1 — `20261201T075035-oracle-1f23efa` vs reference `20261201T070129-phase1-c071bef` (diagnostic, not compared)

Diagnostic run; verdict is not used and `eval/reference.json` does not move. Paired table shown for information beside the absolute counts (`docs/decisions.md`, 2026-12-01):

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `search_precision` | not measured | | | not measured until Block B |
| `retrieval_recall` (report only) | 0 | 0 | +0 | no |
| `prompt_recall` | 19 | 0 | +19 | no |
| `extraction_found` | 1 | 0 | +1 | no |
| `faithfulness` | 3 | 1 | +2 | no |
| `correctness` | 5 | 4 | +1 | no |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | pass | 0 gold includes newly missed (0 allowed) |
| failed-calls gate | pass | candidate 0, reference 0 |
| latency gate | report only | candidate 180 s, budget 174 s (ref screening time) |

Reading-rule outcome:
- **Correctness headroom:** 7/29 oracle vs 6/29 reference = **+1** absolute (paired 5 wins, 4 losses, net +1). Because +1 < +2, retrieval candidates CX2–CX5 drop to at most two, which the owner picks after CD2 and CD3.
- **Boundary misses:** 0/29 (0 page-crossing misses; 3 quotes spanned two consecutive 1,200-char chunks on one page — `W4405090304:dataset`, `W4405090304:task`, `W4414975314:method` — and all 3 were swapped as 2 chunks). Token chunking with overlap (backlog #32) stays out.
- **Extraction errors with gold chunk present (22/29):** 15/22 cited a non-gold block (mostly rank 1–2 or another section instead of the injected rank-5 gold chunk), 4/22 cited the gold chunk but over-summarized or picked another sentence, and 3/22 (`W4393202030:main_findings`, `W4393202030:limitations`, `W7162423762:dataset`) matched or included the gold value/quote while the uncalibrated correctness judge penalized extra context not in the one-sentence gold quote. 21/22 wrong fields were still judged faithful (`supported`).

### D-A — `20261201T082026-oracle-r1-b4bb62e` vs reference and CD1 (diagnostic, not compared)

Diagnostic run (`ADAPTER=oracle-r1`, gold chunk placed at rank 1 of each field section, `qwen2.5-coder:7b-ctx16k`); verdict is not used and `eval/reference.json` does not move.

Against reference `20261201T070129-phase1-c071bef`:

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `prompt_recall` | 19 | 0 | +19 | no |
| `extraction_found` | 1 | 0 | +1 | no |
| `faithfulness` | 2 | 2 | +0 | no |
| `correctness` | 5 | 3 | +2 | no |

Against CD1 `20261201T075035-oracle-1f23efa`:

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 0 | 0 | +0 | no |
| `faithfulness` | 1 | 3 | -2 | yes |
| `correctness` | 2 | 0 | +2 | no |

Reading-rule outcome (`docs/decisions.md`, 2026-12-01): absolute correctness 9/29 (`+3` vs ref 6/29, `+2` vs CD1 7/29; `< +3` bar). Placing the gold chunk at rank 1 lifted gold-chunk citation from 10/29 to 19/29 and gave a clean 2W/0L correctness gain over CD1, but 20/29 fields remain wrong. All 3 unfaithful items in D-A (`26/29`) were judged `supported` and flipped only by `quote_not_in_context`.

### D-B — `20261201T084937-oracle-nothink-b4bb62e` vs reference and CD1 (diagnostic, not compared)

Diagnostic run (`ADAPTER=oracle-nothink`, `EXTRACTION_MODEL=qwen3:14b-ctx16k` with `reasoning_effort="none"`, rank-5 CD1 oracle context, screening unchanged on `qwen2.5-coder:7b-ctx16k`); verdict is not used and `eval/reference.json` does not move.

Against reference `20261201T070129-phase1-c071bef`:

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `prompt_recall` | 19 | 0 | +19 | no |
| `extraction_found` | 0 | 2 | -2 | yes |
| `faithfulness` | 2 | 4 | -2 | yes |
| `correctness` | 5 | 3 | +2 | no |

Against CD1 `20261201T075035-oracle-1f23efa`:

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 0 | 3 | -3 | yes |
| `faithfulness` | 0 | 4 | -4 | yes |
| `correctness` | 4 | 4 | +0 | no |

Reading-rule outcome (`docs/decisions.md`, 2026-12-01): absolute correctness 7/29 (7/26 judged; `+1` vs ref, `+0` vs CD1; `< +4` bar); faithfulness 21/26 (`-2` paired vs ref, `-4` paired vs CD1). Per-field inspection reveals that `qwen3:14b-ctx16k` actually cited the rank-5 gold chunk on 17/26 found fields (vs 10/29 in CD1) and achieved 76.9% verified evidence (vs 58.6% in CD1), but (a) the uncalibrated correctness judge penalized 6–8 accurate or fuller 14B answers for adding true paper details beyond the 1-sentence `gold_quote` or paraphrasing (`W4414975314:task/main_findings`, `W4416729275:method/dataset/main_findings/limitations`, `W7162423762:method/limitations`), (b) 4 of 5 faithfulness losses were `supported` verdicts flipped only by `quote_not_in_context` (only 1 of 26 was judged `partial`), and (c) 2 of 3 `not_found` drops were on protocol paper `W4393202030` (`dataset`, `main_findings`).

### Correctness judge `v3` re-judging (2026-12-01; no extraction re-runs, reference unchanged)

Re-judged Ref, CD1, D-A, and D-B with correctness prompt `v3` (`gold_value` primary, `gold_quote` and field description as context; `correctness` = `yes` + `partial`, `complete` = `yes` only; `docs/decisions.md` 2026-12-01). Faithfulness judgments were served 100% from cache and did not change; 0 format failures; all 10 owner validation checks passed.

| Run | Run ID | v1 `correctness` (`yes+partial` / old `yes`) | v1 `complete` (`yes`) | v3 `correctness` (`yes+partial`) | v3 `complete` (`yes`) | v3 paired vs Ref (`correctness` / `complete`) |
| --- | --- | --- | --- | --- | --- | --- |
| Reference (CF) | `20261201T070129-phase1-c071bef` | 10/28 (old 6/28) | 6/28 | 16/28 (57.1%) | 3/28 (10.7%) | — |
| CD1 (oracle rank-5, 7B) | `20261201T075035-oracle-1f23efa` | 11/29 (old 7/29) | 7/29 | 18/29 (62.1%) | 3/29 (10.3%) | +1 (6W/5L) / -1 (1W/2L) |
| D-A (oracle rank-1, 7B) | `20261201T082026-oracle-r1-b4bb62e` | 12/29 (old 9/29) | 9/29 | 21/29 (72.4%) | 2/29 (6.9%) | +4 (6W/2L) / -1 (1W/2L) |
| D-B (oracle rank-5, 14B) | `20261201T084937-oracle-nothink-b4bb62e` | 14/26 (old 7/26) | 7/26 | 19/26 (73.1%) | 5/26 (19.2%) | +4 (6W/2L) / +2 (3W/1L) |

Paired against CD1 under `v3`: D-A `correctness` +3 (4W/1L), `complete` -1 (1W/2L); D-B `correctness` +3 (5W/2L), `complete` +3 (4W/1L).

### D-C & D-D — `qwen3.6:27b` thinking diagnostics (`20261201T220840-oracle-think-9f360a7` and `20261201T222717-full-think-9f360a7`, diagnostic, not compared)

Both runs are eval-only (`eval/reference.json` unchanged), scored with correctness judge `v3` (`gpt-oss-20b-ctx16k`, 0 format failures) with a 180 s per-paper extraction time guard. Model: `qwen3.6:27b` (base digest `bcbdbd4bcf86`, 17 GB on disk, 100% GPU on the 40 GB A100 MIG slice — `qwen3.6:27b-ctx32k` uses `20,118 MiB / 40,192 MiB`), thinking ON (boolean default) capped at `max_tokens=6144` (an initial `4096`-token D-C attempt hit `IncompleteOutputException` on all 6 papers at ~102 s because `W4393202030` needed 4,412 completion tokens).

#### Correctness and complete across all runs (judge `v3`)

| Run | Run ID | `found` | `evidence` | `faithfulness` | `correctness` (`yes+partial`) | `complete` (`yes`) | 4 full-mode papers (19 fields) | 2 fallback papers (10 fields) | 3 shared D-C/D-D full papers (15 fields) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Reference (CF) | `20261201T070129-phase1-c071bef` | 28/29 | 21/28 (75.0%) | 25/28 | 16/28 (16/29, 55.2%) | 3/28 (3/29, 10.3%) | 11/18 corr, 0/18 comp | 5/10 corr, 3/10 comp | 11/15 corr, 0/15 comp |
| CD1 (7B oracle r5) | `20261201T075035-oracle-1f23efa` | 29/29 | 17/29 (58.6%) | 28/29 | 18/29 (62.1%) | 3/29 (10.3%) | 14/19 corr, 2/19 comp | 4/10 corr, 1/10 comp | 14/15 corr, 2/15 comp |
| D-A (7B oracle r1) | `20261201T082026-oracle-r1-b4bb62e` | 29/29 | 21/29 (72.4%) | 26/29 | 21/29 (72.4%) | 2/29 (6.9%) | 16/19 corr, 0/19 comp | 5/10 corr, 2/10 comp | 15/15 corr, 0/15 comp |
| D-B (14B nothink r5) | `20261201T084937-oracle-nothink-b4bb62e` | 26/29 | 20/26 (76.9%) | 21/26 | 19/26 (19/29, 65.5%) | 5/26 (5/29, 17.2%) | 14/17 corr, 2/17 comp | 5/9 corr, 3/9 comp | 12/15 corr, 1/15 comp |
| **D-C (27B think r5, 16k)** | `20261201T220840-oracle-think-9f360a7` | 20/29 | 20/20 (100%) | 16/20 | 18/20 (18/29, 62.1%) | 8/20 (8/29, 27.6%) | 14/15 corr, 5/15 comp | 4/5 corr, 3/5 comp | 14/15 corr, 5/15 comp |
| **D-D (27B think full, 32k)** | `20261201T222717-full-think-9f360a7` | 29/29 | 26/29 (89.7%) | skipped | 19/29 (65.5%) | 10/29 (34.5%) | 15/19 corr, 7/19 comp | 4/10 corr, 3/10 comp | 15/15 corr, 7/15 comp |

#### Paired S1 nets (`correctness` / `complete`)

| Candidate | vs Reference (CF) | vs CD1 | vs D-A | vs D-B | vs D-C |
| --- | --- | --- | --- | --- | --- |
| **D-C** (20 judged fields) | `+4` (5W/1L) / `+7` (7W/0L) | `+2` (3W/1L) / `+6` (7W/1L) | `+0` (1W/1L) / `+7` (7W/0L) | `+0` (1W/1L) / `+4` (5W/1L) | — |
| **D-D** (29 judged fields) | `+2` (5W/3L) / `+6` (7W/1L) | `+1` (2W/1L) / `+7` (8W/1L) | `-2` (1W/3L) / `+8` (9W/1L) | `-2` (2W/4L) / `+3` (5W/2L) | `-2` (1W/3L) / `-1` (4W/5L) |

*(Every D-D loss against D-C — `W4414975314:task/main_findings/limitations` — occurred on the 59-page fallback paper where D-C had oracle chunks and D-D had `0/5` normal-retrieval recall.)*

#### Extraction time per paper (180 s guard — 0 trips)

| Paper | D-D Mode (prompt tokens) | Ref | CD1 | D-A | D-B | D-C (16k) | D-D (32k) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `W4393202030` | `full` (4,543 tok) | 10.7 s | 10.2 s | 10.6 s | 21.6 s | 102.1 s | 121.8 s |
| `W4405090304` | `full` (12,929 tok) | 10.2 s | 10.3 s | 10.1 s | 18.0 s | 155.6 s (guard err) | 136.6 s |
| `W4414975314` | `fields` fallback (7,617 tok; ~45.7k full) | 11.7 s | 11.0 s | 11.2 s | 18.7 s | 129.4 s | 104.3 s |
| `W4416729275` | `full` (15,250 tok) | 10.7 s | 9.8 s | 10.7 s | 23.2 s | 123.2 s | 156.6 s |
| `W7127576860` | `fields` fallback (9,469 tok; ~33.3k full) | 12.2 s | 11.5 s | 11.4 s | 20.9 s | 133.1 s (guard err) | 115.1 s |
| `W7162423762` | `full` (13,169 tok) | 11.0 s | 10.7 s | 12.0 s | 21.1 s | 94.1 s | 121.1 s |
| **Mean** | — | **11.1 s** | **10.6 s** | **11.0 s** | **20.6 s** | **122.9 s** | **125.9 s** |

#### 5-cause error table (all non-correct fields out of 29)

| # | Error cause | D-C count | D-C fields | D-D count | D-D fields |
| --- | --- | --- | --- | --- | --- |
| 1 | **16k context/prompt-guard failure** (`PromptTruncatedError`: prompt + thinking ≥ `num_ctx - 256`) | **9** | `W4405090304` (4 fields), `W7127576860` (5 fields) | **0** | — |
| 2 | **Retrieval miss** (gold quote absent on fallback papers) | **0** | — | **5** | `W4414975314` (`dataset`, `task`, `main_findings`, `limitations`), `W7127576860` (`limitations`) |
| 3 | **Multi-aspect / different valid paper fact** (gold-selection ambiguity; paper contains multiple valid datasets/experiments) | **1** | `W4414975314:dataset` (`BAD-ACTS` 937 vs `BAD-ACTS-CORE` 238) | **1** | `W4405090304:main_findings` (Exp 1 GPT-4o win rates vs Exp 2 prompt-injection drop) |
| 4 | **Generic or cross-field synthesis** (key detail placed in another field, leaving target field generic) | **0** | — | **1** | `W4405090304:task` (generic task; specific capabilities placed under `method`) |
| 5 | **Judge `v3` over-strictness** (extracted value matches/partially matches gold but judged `no`) | **1** | `W4416729275:main_findings` (all 5 outcomes + stronger for girls; softened boys nuance) | **3** | `W4405090304:method` (Who is Spy evaluation), `W4405090304:dataset` (verbatim gold quote; 10 models repeated rounds), `W7127576860:dataset` (named `GSM8K, CSQA, MATH` + `MemoryAgentBench`) |
| | **Total non-correct / 29** | **11** | *(18/20 correct on non-failed papers)* | **10** | *(19/29 correct; 15/19 on full papers, 4/10 on fallback)* |

Reading-rule outcomes (`docs/decisions.md`, 2026-12-01):
- **D-C:** Overall `18/29` correct and `8/29` complete fell short of the `24/29` / `10/29` overall bar solely because 2 papers (9 fields) overflowed `16,384` under thinking ON. On the 20 fields fitting 16k, D-C reached `18/20` (90.0%) `correctness`, `8/20` (40.0%) `complete`, and `20/20` (100%) verified evidence (vs CD1's `10.3%` complete), proving the 7B model — not prompt `v2` or rank-5 oracle blocks — was the main extraction bottleneck once the gold chunk is retrieved.
- **D-D:** Full paper at 32k eliminated all context-guard failures (`0/6`), reached the highest `complete` score of any run (`10/29`, paired `+6` vs Ref, `+7` vs CD1, `+8` vs D-A, `+3` vs D-B), and achieved `15/15` (100%) `correctness` and `7/15` (46.7%) `complete` on the 3 full papers D-C also completed (`+1` corr / `+2` comp over D-C's 27B oracle; `15/19` corr and `7/19` comp across all 4 full papers, with 2 of the 4 misses on `W4405090304` being judge strictness). Meanwhile, the 2 oversized fallback papers (`W4414975314`, `W7127576860`) still lost 5/10 fields to normal retrieval misses, showing that full-paper context raises the ceiling on papers that fit while retrieval remains essential for oversized papers.

### D-E, D-F1, D-F2 — Fast 32k full-body diagnostics (Step R3, diagnostic, not compared)

All three runs are eval-only (`eval/reference.json` unchanged), running `ADAPTER=phase1` with `CONTEXT_FULL_BODY=true` (3-tier subtractive 32k context: `5` Tier 1 `no_refs` + `1` Tier 2 `body_only` on `W4414975314`, `0` Tier 3 `fields`, `v2-full`, `prompt_recall` = `29/29`), screening unchanged on `qwen2.5-coder:7b-ctx16k`, and `--max-extraction-s 180`. Both models fit **100% GPU** on the 40 GB A100 MIG slice (`qwen3.6:27b-ctx32k` 17.5 GB, `qwen3.6:35b-a3b-ctx32k` 22.2 GB, `gpt-oss:20b-ctx32k` 13.4 GB), and a 1-call smoke check verified `EXTRACTION_REASONING_EFFORT=none` yields **0 reasoning tokens** on Ollama `0.40.14` (whereas `/v1` ignores `extra_body={"think": False}`).

`gpt-oss-20b-ctx32k` was calibrated on `calibration_v1` with `NO_SELECT=1`: initial score was `25/30` agree (14/16 unfaithful, 10/12 hard, 0 format failures) because `i04` (owner `supported`) appended a trailing `.` to an otherwise identical verbatim quote (`completed study surveys.` vs `completed study surveys and 564...`). Per owner decision (2026-12-03), `quote_in_chunks` strips outer span punctuation (` .,:;"'`) and `--rescore` passed `gpt-oss-20b-ctx32k` at **26/30 agree, 14/16 unfaithful, 10/12 hard, 0 format failures** (`eval/calibration/calibration_v1/gpt-oss-20b-ctx32k/14f181ae...json`; 0 flips on Baseline, CF Ref, and `16k` calibration).

#### Absolute metrics and extraction speed

| Run | Run ID | `prompt_recall` | `found` | `evidence` | `16k` corr / comp (`--correctness-only`) | `32k` corr / comp (`gpt-oss-20b-ctx32k`) | `32k` faithfulness (`supported` / `qnic` / `partial`) | Mean extraction time (range) | Latency est. (ref screen) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Reference (CF) | `20261201T070129-phase1-c071bef` | 10/29 | 28/29 | 21/28 (75.0%) | 16/28 (57.1%) / 3/28 (10.7%) | *(judged in Step R4)* | `16k`: 25/28 (89.3%) | 11.1 s (10.2–12.2 s) | 200 s |
| D-D (27B think) | `20261201T222717-full-think-9f360a7` | 21/29 | 29/29 | 26/29 (89.7%) | 19/29 (65.5%) / 10/29 (34.5%) | — | skipped | 125.9 s (104.3–156.6 s) | 1331 s |
| **D-E (27B nothink)** | `20261203T143625-phase1-3332bde` | **29/29** | **29/29** | 22/30 (73.3%) | **24/29** (82.8%) / **18/29** (62.1%) | **25/29** (86.2%) / **17/29** (58.6%) | **24/30** (80.0%: 29 `supported`, **5 `qnic`**, 1 `partial`) | 39.2 s (22.8–70.0 s) | 480 s |
| **D-F1 (35B-A3B nothink)** | `20261203T144409-phase1-3332bde` | **29/29** | **29/29** | 22/30 (73.3%) | **26/29** (89.7%) / **19/29** (65.5%) | **26/29** (89.7%) / **19/29** (65.5%) | **20/30** (66.7%: 29 `supported`, **9 `qnic`**, 1 `partial`) | **13.6 s** (8.1–22.6 s) | **223 s** |
| **D-F2 (35B-A3B think 3072)** | `20261203T144923-phase1-3332bde` | 29/29 | 0/29 | n/a | 0/0 (6/6 failed) | — | — | 34.0 s (29.9–42.0 s) | 429 s |

#### Per-paper extraction times and context tiers

| Paper | Tier (`prompt_tokens`) | D-E (27B nothink) | D-F1 (35B-A3B nothink) | D-F2 (35B-A3B think 3072) |
| --- | --- | --- | --- | --- |
| `W4393202030` | `no_refs` (3,806) | 22.8 s | 8.1 s | 29.9 s (`IncompleteOutputException`) |
| `W4405090304` | `no_refs` (9,566) | 32.9 s | 12.6 s | 33.4 s (`IncompleteOutputException`) |
| `W4414975314` | `body_only` (12,036) | 41.5 s | 13.9 s | 34.0 s (`IncompleteOutputException`) |
| `W4416729275` | `no_refs` (10,177) | 35.6 s | 13.3 s | 32.7 s (`IncompleteOutputException`) |
| `W7127576860` | `no_refs` (28,052) | 70.0 s | 22.6 s | 42.0 s (`PromptTruncatedError`: `30,031+2,736`) |
| `W7162423762` | `no_refs` (7,497) | 32.6 s | 11.2 s | 31.8 s (`IncompleteOutputException`) |
| **Mean** | — | **39.2 s** | **13.6 s** | **34.0 s** (6/6 failed) |

#### Paired comparisons and reading-rule outcomes (`docs/decisions.md`, 2026-12-03)

- **Paired vs Reference (CF, `gpt-oss-20b-ctx16k --correctness-only`):**
  - **D-E:** `prompt_recall` `+19` (19W/0L), `extraction_found` `+1` (1W/0L), `correctness` **`+7`** (8W/1L across 4 papers), `complete` **`+14`** (15W/1L).
  - **D-F1:** `prompt_recall` `+19` (19W/0L), `extraction_found` `+1` (1W/0L), `correctness` **`+9`** (10W/1L across 4 papers), `complete` **`+15`** (16W/1L).
- **Paired D-F1 vs D-E (`gpt-oss-20b-ctx32k`):** `correctness` `+1` (2W/1L), `complete` `+2` (2W/0L), `faithfulness` `-4` (1W/5L — driven entirely by `quote_not_in_context` flags: 9 on D-F1 vs 5 on D-E).
- **Pareto winner (`D-F1`):** `qwen3.6:35b-a3b-ctx32k` thinking OFF strictly dominates `D-E` and `D-D` on correctness (`26/29` = 89.7%; `24/24` across 5 of 6 papers, with all 3 `no` verdicts on `W7127576860` being 2 judge-strictness cases on `dataset`/`task` and 1 alternate valid limitation), completeness (`19/29` = 65.5%), and speed (`13.6 s/paper`, 9.2x faster than `D-D`, latency estimate 223 s). `D-F2` failed 6/6 papers at `max_tokens=3072`; `D-G` is not triggered.
- **Short-context calibration caveat observed on 32k faithfulness (important for Step R4):** `gpt-oss-20b-ctx32k` judged **29/30 (96.7%) `supported`** on BOTH `D-F1` and `D-E` (0 `unsupported`, 1 `partial` each), with **0 format failures** and **0 `PromptTruncatedError`** even at 28k tokens — yet on 10k–28k full-paper contexts the judge frequently paraphrased or summarized its `support_quote` (e.g., copying the extracted value on 28k-token `W7127576860`), triggering **9 `quote_not_in_context` flags on D-F1** (`20/30` faithful) and **5 on D-E** (`24/30` faithful). Because `calibration_v1` contains only short contexts (`phase2b.md` Risk Table), this judge quoting behaviour at 10k–28k tokens risks causing a false `faithfulness` guard reject in Step R4 (`CX-M+FB`) and must be reviewed with the owner before running `CX-M+FB`.
- **Evidence share (22/30 = 73.3% on both D-E and D-F1):** All 8 unverified evidence entries cite real `block_id`s and real paper facts, failing `has_evidence` mostly because the model spliced multi-block quotes with `...` across 3+ blocks or cited an adjacent block (`B2` vs `B1`).

### CX-M+FB — `20261203T163148-phase1-8a13fd8` vs CF reference `20261201T070129-phase1-c071bef` and frozen baseline `20261127T160606-phase1-e7f7169`

Before `CX-M+FB`, the faithfulness judge prompt was revised to **Prompt `v3`** (SHA `d725892e…`, attempt 2 of 2 allowed by S3 for `gpt-oss-20b-ctx32k`, enforcing verbatim character-for-character copying) and `quote_in_chunks` was updated per owner decisions (2026-12-03) to ignore case (`.lower()`) and accept multi-span spliced quotes when all spans match verbatim or `>= 50%` of non-empty spans match verbatim with at least one matched span `>= 20` squashed chars (single-span quotes stay 100% strict; 0 flips on `calibration_v1` `16k`/`32k` and `CF` Ref). `gpt-oss-20b-ctx32k` (`v3`) passed `calibration_v1` (`26/30` agree, `14/16` caught, `10/12` hard, `0` format failures; `REPEAT=1` gave `27/30` agree and `repeat_diff = 1`) and was promoted to `eval/judge.json`. Re-judging with `gpt-oss-20b-ctx32k` (`v3`, 0 format failures): `CF` Ref (`20261201T070129-phase1-c071bef`) = `faithfulness` 24/28 (0 `qnic`), `correctness` 17/28, `complete` 3/28; frozen baseline (`20261127T160606-phase1-e7f7169`) = `faithfulness` 20/25 (1 `qnic`), `correctness` 16/25, `complete` 5/25.

**eval-compare** candidate `20261203T163148-phase1-8a13fd8` against reference `20261201T070129-phase1-c071bef`

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `search_precision` | not measured | | | not measured until Block B |
| `retrieval_recall` (report only) | 0 | 6 | -6 | yes |
| `prompt_recall` | 19 | 0 | +19 | no |
| `extraction_found` | 1 | 0 | +1 | no |
| `faithfulness` | 3 | 0 | +3 | no |
| `correctness` (target) | 9 | 1 | +8 | no |
| `complete` (report only) | 16 | 1 | +15 | no |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | pass | 0 gold includes newly missed (0 allowed) |
| failed-calls gate | pass | candidate 0, reference 0 |
| latency gate | report only | candidate 225 s, budget 174 s (ref screening time) |

Verdict: **keep** (target `correctness`)
Target win papers: W4393202030, W4405090304, W4414975314, W7162423762
Correctness flipped fields (owner review): wins=W4393202030:dataset, W4405090304:dataset, W4405090304:main_findings, W4405090304:method, W4405090304:task, W4414975314:method, W4414975314:task, W7162423762:dataset, W7162423762:limitations; losses=W7127576860:dataset

Warning: runs differ in extraction model identity dae161e27b0e+b3273d3b96d4 vs a7eb95c53bcf+bf1786df5947

For information, **eval-compare** candidate `20261203T163148-phase1-8a13fd8` against frozen baseline `20261127T160606-phase1-e7f7169`:

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `search_precision` | not measured | | | not measured until Block B |
| `retrieval_recall` (report only) | 0 | 6 | -6 | yes |
| `prompt_recall` | 19 | 0 | +19 | no |
| `extraction_found` | 4 | 0 | +4 | no |
| `faithfulness` | 4 | 0 | +4 | no |
| `correctness` (target) | 7 | 0 | +7 | no |
| `complete` (report only) | 12 | 0 | +12 | no |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | pass | 0 gold includes newly missed (0 allowed) |
| failed-calls gate | pass | candidate 0, reference 0 |
| latency gate | report only | candidate 240 s, budget 174 s (ref screening time) |

Verdict: **keep** (target `correctness`)
Target win papers: W4405090304, W4414975314, W7162423762
Correctness flipped fields (owner review): wins=W4405090304:dataset, W4405090304:main_findings, W4405090304:task, W4414975314:limitations, W4414975314:main_findings, W7162423762:dataset, W7162423762:main_findings; losses=none

### CD3 — Non-destructive `full`-mode placebo (`20261203T171202-placebo-8a13fd8` vs `CX-M+FB` reference `20261203T163148-phase1-8a13fd8`, diagnostic, not compared)

Diagnostic run (`ADAPTER=placebo`, `[Bn]` → `[Pn]` and `--- PAPER CHUNK ---` → `=== PASSAGE ===`, preserving exact reading order and chunk text, on promoted `CX-M+FB` defaults); verdict is not used and `eval/reference.json` pointer does not move.

**eval-compare** candidate `20261203T171202-placebo-8a13fd8` against reference `20261203T163148-phase1-8a13fd8`

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `search_precision` | not measured | | | not measured until Block B |
| `retrieval_recall` (report only) | 0 | 0 | +0 | no |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 0 | 0 | +0 | no |
| `faithfulness` | 1 | 1 | +0 | no |
| `correctness` | 0 | 3 | -3 | yes |
| `complete` (report only) | 2 | 4 | -2 | yes |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | pass | 0 gold includes newly missed (0 allowed) |
| failed-calls gate | pass | candidate 0, reference 0 |
| latency gate | report only | candidate 224 s, budget 174 s (ref screening time) |

Verdict: **reject** (fix — diagnostic, not used)
Correctness flipped fields (owner review): wins=none; losses=W4405090304:dataset, W4405090304:main_findings, W4414975314:dataset

Reading-rule outcome (`docs/decisions.md`, 2026-12-03):
- **Stability of non-correctness guards:** `prompt_recall` (`+0`), `extraction_found` (`+0`), `faithfulness` (`+0`, 1W/1L, `29/30` = 96.7%, 1 `qnic`), and `evidence` (`22/30` = 73.3%) all showed **0 net movement** under relabelling.
- **Movement & `keep_threshold`:** `correctness` movement = `3` (`0W/3L`), `complete` movement = `2` (`2W/4L`, 6 total flips: `yes` gains on `W4393202030:task`, `W4405090304:task`; drops on `W4405090304:dataset`, `W4405090304:main_findings`, `W4414975314:dataset`, `W7162423762:limitations`). Per the pre-registered reading rule (`max_movement + 1`), `keep_threshold` in `eval/reference.json` is set to `4`.
- **Guard tripwire (`correctness` `|W − L| = 3 >= 2`):** Inspection of all 3 `correctness` losses confirms they are **uncalibrated correctness-judge noise** on nearly identical extractions (`W4414975314:dataset` differed by 2 words; `W4405090304:main_findings` and `W4405090304:dataset` carried the same core facts as `CX-M+FB`). Settled by owner decision (2026-12-04): keep `keep_threshold = 4` in `eval/reference.json` and keep amendment g (owner review if `correctness` decides a reject).

### CX-P3 — Fuller-answer Prompt `v3` (`20261204T144734-phase1-e89e4de` vs `CX-M+FB` reference `20261203T163148-phase1-8a13fd8`)

**eval-compare** candidate `20261204T144734-phase1-e89e4de` against reference `20261203T163148-phase1-8a13fd8`

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `search_precision` | not measured | | | not measured until Block B |
| `retrieval_recall` (report only) | 0 | 0 | +0 | no |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 0 | 0 | +0 | no |
| `faithfulness` | 1 | 1 | +0 | no |
| `correctness` | 0 | 0 | +0 | no |
| `complete` (target) | 2 | 2 | +0 | no |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | pass | 0 gold includes newly missed (0 allowed) |
| failed-calls gate | pass | candidate 0, reference 0 |
| latency gate | report only | candidate 242 s, budget 174 s (ref screening time) |

Verdict: **no change** (target `complete`)
Target win papers: W4393202030, W7162423762
Complete flipped fields (owner review): wins=W4393202030:task, W7162423762:dataset; losses=W4405090304:main_findings, W4405090304:method

Notes & `CX-PF` trigger check:
- **Faithfulness & `quote_not_in_context`:** `CX-P3` reached **30/30 `supported`** (upgrading `W4414975314:limitations` from `partial` → `supported`) with only `1` `quote_not_in_context` flag (`W4414975314:dataset`, where the judge paraphrased 2 of 3 spliced sentences), keeping pooled faithfulness at `29/30` (96.7%, `1W/1L = +0`). Single-block verbatim quote anchoring improved verified `evidence` from `22/30` (73.3%) to `24/30` (80.0%).
- **Why `no change`:** `CX-M+FB` (`v2-full`) already sits at `26/29` (89.7%) `correctness` and `19/29` (65.5%) `complete`. Prompt `v3` genuinely enriched `W4393202030:task` and `W7162423762:dataset` (`partial → yes`), while `W4405090304:method` and `W4405090304:main_findings` dropped `yes → partial` on secondary details ("same prompt", specific attack metrics), netting `+0` vs `keep_threshold = 4`. Unkept `v3` prompt/schema changes were reverted; `eval/reference.json` remains `20261203T163148-phase1-8a13fd8`.
- **Conditional `CX-PF` NOT triggered (`docs/designs/phase2b.md` CR5):** `complete` is `19/29` (well above `< 10/29`) and inspection of all 10 non-`yes` fields shows **0 cross-field synthesis misses** (7 `partial` missing one secondary detail, plus 3 on `W7127576860`: 2 judge-strictness + 1 alternate valid limitation). Step R4 closes cleanly.

### CX7 — Offline evidence enforcement (`20261203T163148-phase1-8a13fd8-enforced` vs `CX-M+FB` reference `20261203T163148-phase1-8a13fd8`)

Offline check (`python -m eval.harness.enforce 20261203T163148-phase1-8a13fd8`, judge `gpt-oss-20b-ctx32k`, `repeat_diff = 1`):
- Dropped unfaithful: **1** (`W4414975314:limitations`, 1 paper)
- Dropped faithful: **7** (`W4405090304:dataset, task`; `W4416729275:method, limitations`; `W7127576860:dataset, main_findings, limitations`)
- Net: **-6** vs C6 bar `+3` across ≥ 2 papers → **FAIL**

**eval-compare** candidate `20261203T163148-phase1-8a13fd8-enforced` against reference `20261203T163148-phase1-8a13fd8`

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 0 | +0 | no |
| `screening_exclude` | 0 | 0 | +0 | no |
| `search_precision` | not measured | | | not measured until Block B |
| `retrieval_recall` (report only) | 0 | 0 | +0 | no |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 0 | 7 | -7 | yes |
| `faithfulness` | 0 | 0 | +0 | no |
| `correctness` | 0 | 0 | +0 | no |
| `complete` (report only) | 0 | 0 | +0 | no |

Verdict: **reject** (fix). Enforcement is not enabled in `src/`; `eval/reference.json` remains `20261203T163148-phase1-8a13fd8`.

### Block C Closing Checks — Unseen 5-paper run (`20261204T152950-phase1-1146c11`) & Sonnet Confirmation

- **`C8` Loop 2 check:** Not triggered (`extraction_found` = 29/29, 0 `not_found` fields).
- **`PAPERS=unseen` (`20261204T152950-phase1-1146c11`):** 5 unseen open-access gold includes (`3` Tier 1 `no_refs`, `1` Tier 2 `body_only`, `1` Tier 3 `fields`), 0 failed calls, 0 judge format failures, mean extraction **12.7 s/paper** (9.4–17.2 s): `found` **22/25 (88.0%)**, verified `evidence` **19/22 (86.4%)**, `faithfulness` (`gpt-oss-20b-ctx32k` Prompt `v3`) **21/22 (95.5%, 0 `qnic`)**.
- **Claude Sonnet confirmation (`eval/harness/confirm.py`):** Built and tested (`make eval-confirm RUN=<id>`), owner-approved, blocked on 2026-12-04 by Claude CLI HTTP 403 (`oauth_not_allowed_for_organization` — billing past due / requires Anthropic API key). Ready to run once billing/auth is restored.

### BX-SC1 — `20261205T210315-phase1-b9d8c11`

**eval-compare** candidate `20261205T210315-phase1-b9d8c11` against reference `20261203T163148-phase1-8a13fd8`

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 11 | -11 | yes |
| `screening_exclude` (target) | 12 | 1 | +11 | no |
| `search_precision` | not measured | | | no live search.json |
| `retrieval_recall` (report only) | 0 | 0 | +0 | no |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 0 | 0 | +0 | no |
| `faithfulness` | 0 | 0 | +0 | no |
| `correctness` (report only) | 0 | 0 | +0 | no |
| `complete` (report only) | 0 | 0 | +0 | no |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | FAIL | 11 gold includes newly excluded or failed (0 allowed); 1 gold includes uncertain (<= 3 allowed) |
| failed-calls gate | FAIL | candidate 2, reference 0 |
| latency gate | report only | candidate 269 s, budget 174 s |

Verdict: **reject** (target `screening_exclude`)
Target win papers: W3024025420, W4281859680, W4287003077, W4390415551, W4395075462, W4401201041, W4404588758, W4409319509, W4411281317, W4416298449, W6940620888, W7138999203

### BX-SC2 — `20261205T213021-phase1-ffe18e5`

**eval-compare** candidate `20261205T213021-phase1-ffe18e5` against reference `20261203T163148-phase1-8a13fd8`

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 7 | -7 | yes |
| `screening_exclude` (target) | 8 | 1 | +7 | no |
| `search_precision` | not measured | | | no live search.json |
| `retrieval_recall` (report only) | 0 | 0 | +0 | no |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 0 | 0 | +0 | no |
| `faithfulness` | 0 | 0 | +0 | no |
| `correctness` (report only) | 0 | 0 | +0 | no |
| `complete` (report only) | 0 | 0 | +0 | no |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | FAIL | 7 gold includes newly excluded or failed (0 allowed); 5 gold includes uncertain (<= 3 allowed) |
| failed-calls gate | FAIL | candidate 1, reference 0 |
| latency gate | report only | candidate 271 s, budget 174 s |

Verdict: **reject** (target `screening_exclude`)
Target win papers: W3024025420, W4281859680, W4390415551, W4395075462, W4404588758, W4409319509, W4411281317, W4416298449

### BX-SC3 — `20261205T213915-phase1-cb446f2`

**eval-compare** candidate `20261205T213915-phase1-cb446f2` against reference `20261203T163148-phase1-8a13fd8`

| Metric | Wins | Losses | Net | Worse |
| --- | --- | --- | --- | --- |
| `screening_include` | 0 | 2 | -2 | yes |
| `screening_exclude` (target) | 16 | 1 | +15 | no |
| `search_precision` | not measured | | | no live search.json |
| `retrieval_recall` (report only) | 0 | 0 | +0 | no |
| `prompt_recall` | 0 | 0 | +0 | no |
| `extraction_found` | 0 | 0 | +0 | no |
| `faithfulness` | 0 | 0 | +0 | no |
| `correctness` | 0 | 0 | +0 | no |
| `complete` (report only) | 0 | 0 | +0 | no |

| Gate | Result | Detail |
| --- | --- | --- |
| include gate | FAIL | 2 gold includes newly excluded or failed (0 allowed); 7 gold includes uncertain (<= 3 allowed) |
| failed-calls gate | pass | candidate 0, reference 0 |
| latency gate | report only | candidate 338 s, budget 174 s |

Verdict: **reject** (target `screening_exclude`)
Target win papers: W3024025420, W3186986914, W4281859680, W4285093376, W4390415551, W4395075462, W4396854085, W4398230001, W4404588758, W4407806725, W4409319509, W4411281317, W4416298449, W7138999203, W7165146517, W7214071725

Warning: runs differ in screening model identity dae161e27b0e+b3273d3b96d4 vs a7eb95c53bcf+bf1786df5947
