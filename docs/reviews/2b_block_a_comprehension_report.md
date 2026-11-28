# Phase 2b Block A — Stage 6: Comprehension Test report

Target: `docs/designs/phase2b.md`. FeatureRange is lines 1..645, DetailedRange is lines 646..870. Date: 2026-11-28.
Reviewer: `egm-comprehension`, in a fresh context. It read the document alone, with no reading list and no standard.
Result: the reviewer could paraphrase every section. 0 Blockers, 9 Majors, 11 Nits.

### What this proposes

Phase 2b improves a literature-review pipeline in four blocks. Block A builds the shared base that later experiments
need; it runs no experiments itself. Its parts:

- **Context fix.** The default model becomes a 16k-context version of `qwen2.5-coder:7b`, and a make target re-creates
  that model after a cluster pod restart. Runs stop before any LLM call if a model's context is too small, and a
  per-call guard raises when a prompt was cut.
- **Decision rule.** One written rule says, per metric, what a win and a loss are. A change is kept when its target
  metric nets at least +2, no other metric nets -2 or worse, and the include, failed-calls and latency gates all pass.
  A comparison tool checks this against a reference run named in `eval/reference.json`.
- **Latency budget.** 1.2 times the slowest of three baseline runs.
- **Judges.** An eval-only faithfulness judge (is the value supported by the chunks the model saw?) is calibrated
  against about 30 blind owner labels. Judges are tried in order: two cluster models, then Groq, then the Claude CLI.
  A correctness judge (does the value match the gold quote?) is reported without calibration.
- **Baseline numbers.** The kept judge scores the reference baseline run, so Block C has numbers to beat.

### How the existing system works, per this document

- The pipeline runs search, screening, retrieval and extraction through `get_llm` with per-role models, served by
  Ollama on a shared university cluster. Ollama silently keeps only about the last 2,050 tokens of a prompt unless the
  model sets `num_ctx`.
- An eval harness runs the pipeline on gold-labelled papers (`make eval-run`), writes outputs per run ID, and scores
  them (`make eval-score`). It uses a latency formula and an existing model-selection rule (G10 in `eval.md`).
- The 22/22 screening-include score cannot improve under that rule, and the G10 rule is being replaced.
- Phase 2a's error analysis suggests many `found` values were guessed, and nothing measures that today.
- Derived models are lost whenever the cluster pod restarts.

---

## Findings

### CO-M1 (Major): G5 leaves out the hard-negative pass condition
Lines 74–76 vs Q6 (107) and the S3 gate (333–338). G5 lists only 26/30 and 7/8. It leaves out "at least 4 of 5 hard
unfaithful values caught". **Change:** add that condition, or have G5 say "passes the S3 calibration gate".

### CO-M2 (Major): "none of them baseline values" contradicts A4 step 3
Line 75 and Alternative L (539) vs 429–434: three of the four item kinds are built from baseline values.
**Change:** state the real constraint, for example "no item is a baseline value with its real context", and why the
altered items don't leak into A5. Same issue as ZO-M5.

### CO-M3 (Major): `latency_budget_s` means two things
Lines 227 and 258–267: it is both each run's harness-formula time and the stored budget (1.2 × max). The formula
reads as circular. **Change:** rename the per-run value, for example `latency_estimate_s`.

### CO-M4 (Major): only one of the three verdicts is defined
Line 252, test 769, verification 861: `keep`, `reject` and `no change` exist, but only `keep` is defined. A target net
of +1 with no worse metric has no defined outcome. **Change:** define all three as an exhaustive rule, and say what
each means for the experiment row and the reference pointer.

### CO-M5 (Major): rule 2's scope is unclear
Line 210: "every other metric in the table" seems to include the report-only `correctness`. It also doesn't say what
happens when `faithfulness` is "not judged". **Change:** list which rows rule 2 covers.

### CO-M6 (Major): prompt freezing and prompt revision don't fit together
Lines 303–304, 315, 340–341, 444. It is unclear:
- whether a revision is re-scored on the same 30 labels;
- whether a revision is allowed only for JSON failures;
- whether there is one prompt SHA or one per judge, since `judge.json` stores one.

**Change:** describe the revision loop step by step. Same issue as IC-M4.

### CO-M7 (Major): Blocks B, C and D are never described
Line 13 onwards: the reader has to infer what each block covers. **Change:** add one sentence per block to the
Overview, and link `docs/plan_v2.md` the first time "the plan" appears (line 41).

### CO-M8 (Major): the `test` and `local` profiles are undefined
Item 11 (705) and line 364: the guard runs "on the `local` profile", but all runs are on the cluster, and `WHERE=local`
is a separate idea. **Change:** define the profiles, and say that cluster eval runs use `local`.

### CO-M9 (Major): the data repository and `<data>` are never explained
Lines 181, 282, 427, 449–450. **Change:** say what `<data>` is, where the data repository lives and how to sync it,
or link `eval/README.md`.

### CO-N1 (Nit): "gold" terms are undefined
Lines 44–47, 102, 218–224: the gold set, fields (29), the gold quote and `gold_version`. Add a short glossary or a
link.

### CO-N2 (Nit): `screening_1.json` and "pass 1" are unexplained
Lines 214 and 411. Say why there are several screening passes.

### CO-N3 (Nit): Q1 and A4 step 2 use different terms
Lines 102 and 424: "2 retrieved chunks per field" vs "top-k of 2 per query". Use one term, and say why fewer chunks
produce unfaithful values.

### CO-N4 (Nit): "guard" is never defined
Lines 218–224. Define it under the rule.

### CO-N5 (Nit): "owner" and "author" both appear
Say they are the same person.

### CO-N6 (Nit): several references are unexplained
"after the review" (546, 573), `run_claude`'s pinned-model check (311), `truncation_check` (63, 377) and the
`incomplete` status (253).

### CO-N7 (Nit): the latency formula's weights are unexplained
Line 266: 25× and 10×. Say what they stand for, or point to `eval.md`.

### CO-N8 (Nit): CUJ 1 assumes an open port-forward
Line 132. Link `deploy/NOTES.md`.

### CO-N9 (Nit): `eval-calibrate` has no command
Item 46 (818). Give its command, and use one form in CUJ 5.

### CO-N10 (Nit): project conventions are not glossed
Item 52 and line 648: "drift check", `phase2b_explanations.md` and "Definition of Done".

### CO-N11 (Nit): verification step 5 leaves its premise implicit
Line 861: `CAND=<baseline>` gives `no change` only because the reference is the baseline. Say "compare the baseline
with itself".
