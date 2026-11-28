# Phase 2b Block A — Stage 8: Intermediate Zoom Out report

Target: `docs/designs/phase2b.md`, full file (lines 1..870). The file is unedited; no fixes were applied between
stages. Date: 2026-11-28.
Reviewer: `egm-zoom-out` (Zoom-Out Standard), in a fresh context. It read the Stage 5, 6 and 7 reports and the
reading list. It spot-checked three code claims, all of which hold:
- `EXTRACTION_ERRORS` at `eval/harness/adapters/phase1.py:56`;
- `RetrievedChunk.rank` at `eval/harness/records.py:42`;
- `_noise` at `eval/harness/scoring.py:171`.

**Verdict: passes with changes, applied selectively.**
- Stages 5 to 7 hold about 75 findings. Applied as written, they would add an estimated 200 to 300 lines to a block
  that runs no experiment.
- About 10 of them pull Block B, C or D work into Block A.
- 6 contradict owner decisions recorded in `docs/decisions.md` on 2026-11-28.
- Five combined changes (Z8-2 to Z8-6) cover most of the substance.

---

### Z8-1 (Major): set a length budget for the fixes
The revision should come out about the same length. Pair every addition with one of these cuts:
- the settled list at 109–120 (ZO-N6);
- Alternatives K, P and V, which repeat the Non-Goals;
- the second "two parts" paragraph at 193–194 (CR-N4);
- the Instructor mechanics at 372–379, which move to Step 2 (ZO-N5);
- the Step 1 doc edits that have already landed (ZO-N7);
- `noise.py` (ZO-M1), the `Judge` protocol (ZO-N1), the general `families.py` taxonomy (ZO-N2), and the `top_k`
  change in `src/` (ZO-M3).

### Z8-2 (Major): one S1 note hands two extraction-rule flaws to Block C
Covers IC-M1, CR-M5 and CR-M12(b).
- These matter only for extraction and retrieval experiments, which are Block C's.
- The proposed fixes reverse owner decisions: Alternative J and owner decision 1, the fixed threshold of 2, and the
  plan's "recall@5" goal for Block C.

**Recommendation:** leave the S1 table as it is. Add a note: "Before its first extraction or retrieval experiment,
Block C settles, with a `decisions.md` row: (a) whether dropping an unfaithful guess counts as an `extraction_found`
loss; (b) how judge disagreement (the A4 repeat-run difference) affects a faithfulness win; (c) the recall depth if
top-k changes. Until then the rows apply as written." Add one line on why the eval.md faithfulness and repeat-run
link was dropped.

### Z8-3 (Major): one identity rule for models, used everywhere
Covers IC-M3, CR-M7, CR-M8 and ZO-N1.
- Identity is (base digest, Modelfile SHA), used in the cache key, `judge.json`, `models.txt` and `RunProvenance`.
  Keep the derived digest for information only.
- `eval-compare` gives one warning line when identity or `ollama_version` differs.
- Cut CR-M8's forced re-reference.
- Define identity for the Ollama judge only.

### Z8-4 (Major): one guard rewrite; drop the extra machinery
Covers ZO-M4, ZO-N5, IC-M6, IC-N2, CR-M1, CR-M2, CR-M10, CR-M11, CR-M17 and CR-M20.

**Keep:**
- Add `PromptTruncatedError` to `EXTRACTION_ERRORS`.
- The guard checks `prompt_tokens + completion_tokens`.
- The guard is off when `num_ctx` is unset or `MIN_CONTEXT_LENGTH=0`, and that setting is called a debug switch.
- Connection errors and timeouts mark the run `incomplete`, and compare already refuses those runs.
- One cluster probe: an oversized prompt sent twice, and the guard fires both times.
- `check_prompt_fits` lives in `src/llm/ollama.py` and is reused by the judge client.
- S3 states that a context over 16k cannot be judged; that is Block C's limit.
- Rewrite CUJ 3 as a configuration error.

**Cut or defer:**
- the pre-call token estimate;
- a per-role `min_context_length`;
- the stale-cache test, which becomes one clause;
- the 32k alternative, which gets one line at most.

**Conflict:** ZO-N5 (less mechanics) against CR-M17 and CR-M18 (exact numbers). Put the exact template and numbers
in A1 once, and have the CUJs quote them.

### Z8-5 (Major): one rule for judge selection, without a new dataset
Covers IC-M4, CR-M6, CO-M6 and ZO-N3. One paragraph in A4.5:
- one prompt SHA per judge, frozen before it sees the owner labels;
- the one revision is for format (JSON) failures only, checked on the swap items, not by re-scoring agreement;
- `--calibration --judge <id>` runs one judge at a time;
- the report states how many judges and prompts were tried.

Don't build a dev set. If top-up items exist anyway, report the selected judge's agreement on them as a
confirmation.

### Z8-6 (Major): the Risks section is the home for operational mitigations, instead of new mechanisms
Covers CR-M13, CR-M9, CR-N13, IC-M5, IC-M7 and CR-M4. Add a table of 6 to 8 rows that point to the existing
sections. Only these add text:
- (a) The S2 one-retry rule also applies to the per-experiment latency gate. This covers qwen eviction, GPU
  contention and CR-N13.
- (b) Noise tripwire: any gold-include flip, or 2 or more flips on any metric, in A3 means Block A does not close
  until a `decisions.md` row sets the response.
- (c) Each kept row also records `make eval-compare BASE=<frozen baseline>` for information. Fix the Cons of
  Alternative G.
- (d) Groq limits, all judges failing, and chunks leaving the cluster: point to the existing sections.

**Cut:** IC-M7 (backlog, next to line 641), `load_duration` (`/v1` doesn't return it), and CR-M4 as a gate.

### Z8-7 (Major): the decision-rule definitions S1 still lacks
Covers CO-M4, CO-M5, CR-M12(a, d), CO-N4 and CR-M18. About 5 lines:
- "Guard" means every Target-or-guard row except the target.
- `correctness` and the gates are outside rule 2.
- A guard that is not judged is skipped; a target that is not judged is refused.
- `keep` is all three conditions met; `reject` is any gate failing or any guard worse; `no change` is otherwise.
  Only `keep` moves the pointer.

This matters at the design level: Block B candidates are not judged for faithfulness, so without these lines the
rule can't be applied in the next block. Add no extra tables or tests beyond 762–772.

### Z8-8 (Major): conflicts between the reports and with owner decisions
1. ZO-N6 vs CR-M15: take ZO-N6. Keep the Q1–Q7 table, and fold the unnumbered decisions into their sections and
   `decisions.md`.
2. Renaming `latency_budget_s`: rename in prose only ("the run's latency estimate, stored as `latency_budget_s`").
   A code rename would break the results schema and the re-score check at item 16.
3. CR-B1, the cheap way: one header line linking the 2026-11-28 `decisions.md` rows and the brief's "Alternatives
   Weighed"; each reason promoted from its Cons line; delete K, P and V; split R.
4. IC-M2 and CR-N12 (the adapter writes `extraction_context.json`): defer to Block C, with one S3 sentence.
5. The co-residence claim: delete 417–418, since A4.1 already has the memory check.

### Z8-9 (Nit): Stage 5 changes to keep
Keep ZO-M1 to M5 (with one G5 rewrite covering CO-M1 and CR-M14), ZO-N1 to N4 and ZO-N7. Cut IC-N1.

### Z8-10 (Nit): comprehension and style items, capped
- **One line or link each:** CO-M7, CO-M8, CO-M9, CO-N8, CO-N9, CO-N11, CR-M16, CR-M19, CR-N3, CR-N4, CR-N8.
- **Link instead of a glossary:** CO-N1, CO-N2, CO-N6, CO-N7, CO-N10 and CR-N9.
- **Cut:** CR-N6 (heading renames).
- **Keep only the Privacy line:** CR-N14.
- **Apply opportunistically:** CR-N10 and CR-N7.

### Z8-11 (Nit): an open question at the design level
The guard, the probe, the judge guard and the full-paper limit all exist for Block C's full-paper case, which
nothing in Block A or B can hit. Keep the guard (Q2), but stop it growing. Add a Non-Goal: "judging or guarding
contexts over 16k; Block C".

---

## Disposition summary

| Disposition | Findings |
| --- | --- |
| Apply in Block A | Z8-3, the Z8-4 keep list, Z8-5, Z8-6 (a)–(d), Z8-7, ZO-M1 to M5, ZO-N1 to N4, ZO-N7, the G5 rewrite, CR-B1 the cheap way, CO-M7, CO-M8 and CO-M9 as links |
| Defer to Block C, with an S1 or S3 note | IC-M1, CR-M5, CR-M12(b), IC-M2, CR-N12, the pre-call token estimate, per-role `min_context_length`, CR-M3 |
| Cut, or backlog | IC-M7, the CR-M4 gate, CR-M8's re-reference, `load_duration`, IC-M5's pre-designed response, IC-N1, IC-N2 as a test, the IC-M4 dev set, the glossary, the heading renames |
| Needs the owner's decision (contradicts a 2026-11-28 decision) | IC-M1, IC-M7, CR-M4 as a gate, CR-M5's threshold, CR-M12(b) |
