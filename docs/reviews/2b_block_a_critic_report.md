# Phase 2b Block A — Stage 7: Critic Review report

Target: `docs/designs/phase2b.md`, FeatureRange (lines 1..645). Date: 2026-11-28.
Reviewers, run in parallel in fresh contexts:
- `egm-design` (feature-spec standard). Verdict: Revise; 0 Blockers, 15 Majors, 5 Nits.
- `egm-structural` (feature-spec standard): 1 Blocker, 4 Majors, 7 Nits.
- `egm-style`: 0 Blockers, 11 Majors, 7 Nits.

Reading list: `docs/plan_v2.md`, `eval/reports/2a_baseline.md`, `docs/architecture.md`, `docs/decisions.md`,
`docs/reviews/2b_block_a_concepts_brief.md`.

Findings raised by more than one reviewer are merged. The source tags are D (design), St (structural) and Sy (style).
Cross-references to earlier stages are ZO/IC (Stage 5) and CO (Stage 6).

---

## Blocker

### CR-B1: rejection reasons are credited to the author with no link, and many give no trade-off [St1, D2, Sy-N6]
- Scope: every "Reason for Rejection" line in Alternatives Considered (464–606).
- Problem: the standard's Alternatives Rule says a rejection credited to a person needs a link, and every rationale
  needs a concrete trade-off.
  - Every entry says "Rejected by author", with no link.
  - D, E, H, I, N, O, Q, S and T only restate the chosen option.
  - M (546, "after the review") and P (565) give no reason at all.
  - R has no Pros or Cons, V has no Pros, and R bundles two alternatives.
- Change:
  - Rewrite each reason as the deciding trade-off, taken from that alternative's Cons line.
  - Link the matching `decisions.md` row (2026-11-28) or the brief's "Alternatives Weighed" and "Owner decisions"
    sections.
  - Name and link "the review".
  - Split R into R1 (paid API) and R2 (qwen as judge).
  - State once at the top that all entries were rejected by the owner unless marked otherwise.

## Major — design substance

### CR-M1: the guard relies on Ollama behaviour that was never tested on the cluster's version [D4, D3a; = IC-M6]
Lines 372–379, CUJ 3, G1. "Ollama reports the token count after cutting" was seen once, on the laptop, with Ollama
0.34.4, while the cluster runs an unpinned `ollama:latest`. Prompt-cache reuse may also make `prompt_tokens`
under-report. **Change:** add a live cluster check to G1: send a prompt of about 20k tokens twice (the second call
hits the cache), assert that the guard fires both times, and record the Ollama version. Add "count tokens before the
call" as an alternative, or as the main mechanism.

### CR-M2: the guard's margin ignores output tokens [D5]
Lines 115, 348–349, 374. `num_ctx` covers the prompt plus the output. A prompt of 16,000 tokens passes the 256
margin, and then the output (JSON plus reasoning) overflows the context silently. **Change:** set the margin from
the largest output seen in the baseline plus headroom, or check `prompt + completion` against `num_ctx`.

### CR-M3: a 32k default `num_ctx` is never weighed [D3b]
**Change:** add it as an alternative, trading KV-cache memory against headroom for Block C.

### CR-M4: losses pile up when each experiment is compared with the last accepted state [D7]
Lines 200–211, 501–506. Each kept change may lose up to 1 net on every guard. Over 12 to 16 experiments a guard
can fall by 10 or more against the baseline without any single comparison flagging it. The cons of Alternative G
claim the reverse. **Change:** `eval-compare` also checks guards against the frozen baseline and refuses `keep` when
any guard has `losses − wins ≥ 2` there. Fix Alternative G's text.

### CR-M5: judge error is left out of the decision rule [D8]
Lines 209–211, 223, 243–244. A judge allowed 4 errors in 30, re-judging almost every value in Block C, can produce
+2 on faithfulness from noise alone. The repeat-run link in eval.md was dropped without a reason. **Change:** when
faithfulness decides a `keep`, the owner checks the changed values by hand, or the threshold accounts for the judge's
measured disagreement. State why the eval.md link was dropped.

### CR-M6: the judge is selected on the same 30 labels it was tuned against [D9, Sy; = IC-M4, CO-M6]
Lines 303–305, 333–341, 443–445. Up to 8 attempts on one set. A judge with 80% agreement reaches 26/30 about a
quarter of the time. **Change:** check a revised prompt only on fresh items, kept back as a top-up or held-out set,
or on a dev set labelled by construction. Describe the revision loop step by step, and say whether there is one
prompt SHA or one per judge.

### CR-M7: identity is keyed on the derived-model digest, which changes on every pod restart [D10; = IC-M3]
Lines 308–309, 326–331, 111, 253–254. **Change:** identity is base digest + Modelfile SHA (+ Ollama version), used
in the cache key, `judge.json`, the `models.txt` checks and the compare warning. Keep the derived digest for
information only.

### CR-M8: a change of Ollama version is not caught [D11]
Lines 253–254, 381. `ollama_version` is recorded, but `eval-compare` warns only on digests. **Change:** refuse, or
warn loudly, when versions differ, and require a fresh reference run on the new version.

### CR-M9: other users of the shared Ollama can evict qwen during timed runs [D12, Sy-M7]
Lines 80–83, 416–422, 226–227, 264–274. With `OLLAMA_MAX_LOADED_MODELS=1`, a reload lands inside the timings.
"qwen plus gpt-oss should fit" is an estimate with no numbers, and it is beside the point since they never run
together. **Change:** record `load_duration` per call and mark a run invalid for latency (re-run it) if any call
reloaded. Replace the co-residence claim with a memory check (judge size plus 16k KV cache within free memory) and a
rule for when to stop waiting.

### CR-M10: the judges are not protected from truncation and can't handle the full-paper experiment [D13, Sy-M6]
Lines 278–296, 291–292, 308–309, CUJ 3.
- The judges bypass `get_llm` and its guard.
- `gpt-oss` reasoning on a 9–11k-token prompt can overflow 16k.
- A Block C full-paper context (about 40k tokens) cannot be judged at all.
- "No extraction prompt is cut (largest 8,860)" rests on one paper.

**Change:**
- Put the same guard in the judge client.
- Narrow the claim to the 6 gold papers at the current settings.
- State in S3 how a context over 16k is judged, or mark it as a limit of S3.
- Rewrite CUJ 3 (= IC-M6).

### CR-M11: infrastructure errors count as model failures, and the guard error's path is undefined [D14; = ZO-M4]
Line 226, CUJ 3, line 253. With 0 failed calls allowed, one port-forward drop rejects a good change. **Change:**
connection errors and timeouts make the run invalid and it is re-run; validation and truncation errors count toward
the gate. Say that a `PromptTruncatedError` is recorded per paper and the run stays `complete`, with a test.

### CR-M12: the decision rule has ambiguities [D15, Sy-M5; = CO-M4, CO-M5, IC-M5]
Lines 210, 216–227, 243–244, 252.
- (a) The scope of rule 2 is unclear: are the report-only `correctness` row and the gates included? "Guard" is never
  defined.
- (b) `retrieval_recall` is hard-coded to "top 5", which breaks for Block C experiments that change top-k.
- (c) There is no plan for the case where A3's noise is 2 or more.
- (d) `no change` and `reject` are not defined.

**Change:**
- Define "guard" and list the guard rows.
- Define recall as "gold quote in the chunks given to the extraction model".
- Add a pre-registered noise tripwire (a decisions.md row before Block B).
- Define all three verdicts as an exhaustive rule.

## Major — completeness, structure and wording

### CR-M13: there is no Risks and Mitigations section [St2, D1]
Risks are scattered across the document, and several have no mitigation:
- Groq limits not checked;
- guard false positives;
- qwen eviction;
- GPU contention;
- all four judges failing;
- digest drift;
- chunks leaving the cluster;
- the unpinned Ollama image;
- port-forward failures.

**Change:** add `## Risks and Mitigations` before the NFRs, as a Risk / Effect / Mitigation / Where table.

### CR-M14: G5 leaves out the hard-negative gate and misstates the "not baseline values" rule [St3, Sy-M1, D6; = CO-M1, CO-M2, ZO-M5]
Lines 74–76, 107, 333–338, 429–434. **Change:** G5 says "passes the S3 calibration gate (including at least 4 of 5
hard values)", and "no item pairs a baseline value with its own baseline context". Add a section pointer to each
goal (G1→A1, G3→S1/A2, and so on).

### CR-M15: Open Questions mostly holds settled decisions [St5, Sy-N3; = ZO-N6]
Lines 96–126. Only Q7 is open. Lines 109–120 pack about 15 decisions into unnumbered bullets, and they point forward
to sections not yet read. **Change:** rename to "Decisions and Open Questions", give each decision an ID and a
"Where" link, and keep "Open" for Q7.

### CR-M16: Additional Resources and Future Improvements sit under the NFR heading [St4]
**Change:** promote both to H2, or put them under an Appendix.

### CR-M17: the CUJ 2 error message differs from the A1 template, and CUJ 3 is vague [St12, Sy-M2, Sy-M3]
Lines 142–143 vs 358, and line 149. **Change:** write one exact template with separate wording for the unset case
and the too-low case, and quote it word for word. CUJ 3 should say "`prompt_tokens` ≥ 16128 (16384 − 256)".

### CR-M18: terms drift [Sy-M4, Sy-M9; = CO-M3, CO-N4, CO-N5]
- truncation, cut and cutting → "truncated";
- extraction, cluster and kept judge → "faithfulness judge" and "correctness judge". Also state which model judges
  correctness if the Claude CLI wins the faithfulness slot;
- "kept" is used for both experiments and judges → use "selected judge" for judges;
- author and owner → say they are the same person;
- `latency_budget_s` → split the per-run estimate from the budget;
- the `create_with_completion` "unguarded" sentence → "the guard wraps `create` only; direct callers such as
  `truncation_check` bypass it".

### CR-M19: the set's makeup in A4 step 3 is hard to read [Sy-M8]
Lines 426–434. **Change:** give a count per kind (16 natural, up to 6 leave-one-out, 4 swaps, perturbations to reach
30), and replace "first sheet" with "first labeling round".

### CR-M20: the Rollback and Cost NFRs overstate [Sy-M10, Sy-M11, D16; = ZO-N5]
Lines 623–624 and 620. The guard's behaviour when `num_ctx` is unset is not stated, and "restores the old behaviour"
is not supported. "No money" ignores the Claude CLI subscription. **Change:** state that the guard is off when
`num_ctx` is unset and `min_context_length` is 0, and add a test. Call the setting a debug switch. Reword Cost.

## Nits

- **CR-N1** [St6]: R and V are missing Pros and Cons. Folded into CR-B1.
- **CR-N2** [St7]: link style is inconsistent. Make cross-doc references, backlog `#nn` numbers and "Where" cells into
  links.
- **CR-N3** [St8, Sy-N5]: the "How the pieces fit" box has no right border on lines 175–177.
- **CR-N4** [St9, Sy-N5]: the "two parts" are described twice (28–29 and 193–194). Keep one.
- **CR-N5** [St10]: horizontal rules are placed inconsistently.
- **CR-N6** [St11]: rename to "Problem Statement" and "Proposed Architecture" to match the standard.
- **CR-N7** [Sy-N1]: loose wording at 13–14, 17, 33 and 53–54 ("measurably helps", "untrustworthy", "a good change").
- **CR-N8** [Sy-N2]: "about 2,050 tokens" was one laptop measurement. Cite it.
- **CR-N9** [Sy-N4; = CO-N1..N3]: terms used before they are defined: `phase1-k2`, natural and hard, flip, "edge at
  exactly 2", "the configured minimum", "three sites".
- **CR-N10** [Sy-N7]: line 317 "which the plan allows" should state the consequence. Line 340 "Its prompt SHA" has an
  unclear antecedent. A5 slips into the imperative. Line 612 should be narrowed to "paper chunks and extracted
  values". Line 242 should say "wins and losses are both 0".
- **CR-N11** [D17]: add the per-call guard unit test to G1.
- **CR-N12** [D18; = IC-M2]: the rebuilt judge context can drift from `render_user_prompt`. Expose the context through
  the adapter.
- **CR-N13** [D19]: the latency retry is asymmetric. Say whether the per-experiment gate also gets one retry.
- **CR-N14** [D20]: paper text goes unescaped into the judge prompt. Put chunks in delimited blocks and add a line to
  the Privacy NFR.

## What the reviewers flagged as sound
- The double latency margin is stated openly with the owner's reason (270).
- The known false failure under a server-wide `OLLAMA_CONTEXT_LENGTH` is stated (360).
- The Groq limits are marked "assumed, not checked" (572).
- The determinism caveat is tied to the repeat pass (621–622).
- The heading levels have no gaps, and the tables are well formed.
