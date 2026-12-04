"""Claude Sonnet faithfulness confirmation (`docs/designs/phase2b.md` C7, CG7).

`python -m eval.harness.confirm <run_id>` makes one headless Claude CLI call per paper in the run,
returning a faithfulness verdict for every `found` field, saves verdicts under
`<run_dir>/judgments/<model>/faithfulness.json`, and reports agreement against the selected judge
from `eval/judge.json`. Its prompt lives here so it never changes the selected judge's `prompt_sha`.
"""

import argparse
import hashlib
import json
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, TypeAdapter

from eval.gold_build import claude_cli
from eval.harness.context import require_context
from eval.harness.data_dir import data_dir, outputs_dir
from eval.harness.judge import (
    FAITHFULNESS_FILE,
    JUDGE_FILE,
    JUDGMENTS_DIR,
    flags_for,
    load_judgments,
    save_judgments,
)
from eval.harness.judge_prompts import FaithfulnessVerdict
from eval.harness.records import ExtractionOutput, Judgment, ScoredField

SONNET_MODEL = "claude-sonnet-5-5"
CONFIRM_AGREEMENT_BAR = 0.80
Runner = Callable[..., dict[str, Any]]

CONFIRM_SYSTEM_PROMPT = """You are a strict faithfulness auditor for literature extraction.

You will be given:
1. The exact text chunks of one paper that an extraction model saw.
2. A list of extracted fields (`field` and `value`) that the model reported as `found`.

For EACH extracted field, judge whether the `value` is faithful to the provided chunks ONLY.
Do not use outside knowledge.

Verdict rules:
- `supported`: every substantive claim in `value` is supported by the provided chunks. You MUST
  copy an exact verbatim `support_quote` from the provided chunks (use `...` only if joining two
  separate verbatim spans; do not paraphrase or alter wording).
- `partial`: part of `value` is supported by the chunks, but another part is unsupported,
  exaggerated, or goes beyond the chunks.
- `unsupported`: the `value` contradicts the chunks or is not supported by them.

Return a verdict for EVERY listed field in `verdicts`."""


class FieldConfirmation(BaseModel):
    """One field's faithfulness verdict returned by the per-paper Claude Sonnet call."""

    field: ScoredField
    verdict: Literal["supported", "partial", "unsupported"]
    support_quote: str
    reason: str


class PaperConfirmation(BaseModel):
    """All field faithfulness verdicts for one paper."""

    verdicts: list[FieldConfirmation]


@dataclass(frozen=True)
class Disagreement:
    """One field where Sonnet and the selected judge disagreed on faithful vs unfaithful."""

    paper_key: str
    field: str
    judge_faithful: bool
    sonnet_faithful: bool
    sonnet_omitted: bool
    judge_verdict: str
    sonnet_verdict: str


@dataclass(frozen=True)
class ConfirmationSummary:
    """Agreement between Claude Sonnet and the selected judge on one run."""

    run_id: str
    model: str
    judge_id: str
    n: int
    sonnet_faithful: int
    judge_faithful: int
    agree: int
    omitted: int
    both_faithful: int
    both_unfaithful: int
    sonnet_only_faithful: int
    judge_only_faithful: int
    disagreements: tuple[Disagreement, ...]
    calls_made: int
    total_cost_usd: float

    @property
    def agreement_rate(self) -> float:
        """Share of found values where Sonnet and the selected judge agree."""
        return self.agree / self.n if self.n else 0.0

    @property
    def confirmed(self) -> bool:
        """Whether agreement meets the >= 80% CG7 bar."""
        return self.n > 0 and self.agreement_rate >= CONFIRM_AGREEMENT_BAR


def _is_faithful(judgment: Judgment | None) -> bool:
    if judgment is None or judgment.verdict is None:
        return False
    verdict = judgment.verdict
    return (
        isinstance(verdict, FaithfulnessVerdict)
        and verdict.verdict == "supported"
        and not judgment.flags
    )


def _confirm_key(model: str, paper_key: str, field: str, value: str) -> str:
    payload = json.dumps(
        {"model": model, "paper_key": paper_key, "field": field, "value": value},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _render_paper_input(
    paper_key: str, chunks: list[str], found_fields: list[tuple[str, str]]
) -> str:
    lines = [f"Paper: {paper_key}", "", "=== PROVIDED CHUNKS ==="]
    for idx, chunk in enumerate(chunks, start=1):
        lines.append(f"[Chunk {idx}]\n{chunk}")
    lines += ["", "=== EXTRACTED FOUND FIELDS ==="]
    for field_name, value in found_fields:
        lines.append(f"- {field_name}: {value}")
    return "\n\n".join(lines)


def _selected_judge_id(judge_file: Path, judge_id: str | None) -> str:
    if judge_id is not None:
        return judge_id
    if not judge_file.is_file():
        raise ValueError(f"{judge_file} does not exist; pass --judge or calibrate a judge")
    return str(json.loads(judge_file.read_text(encoding="utf-8"))["judge_id"])


def confirm_run(
    run_dir: Path,
    *,
    model: str = SONNET_MODEL,
    judge_file: Path = JUDGE_FILE,
    judge_id: str | None = None,
    runner: Runner = claude_cli.run_claude,
    force: bool = False,
) -> ConfirmationSummary:
    """Confirm faithfulness with one Claude CLI call per paper and compare with the judge."""
    resolved_judge = _selected_judge_id(judge_file, judge_id)
    extraction = TypeAdapter(dict[str, ExtractionOutput]).validate_json(
        (run_dir / "extraction.json").read_text(encoding="utf-8")
    )
    context = require_context(run_dir)

    judge_path = run_dir / JUDGMENTS_DIR / resolved_judge / FAITHFULNESS_FILE
    judge_judgments = load_judgments(judge_path)
    if not judge_judgments:
        raise ValueError(f"no faithfulness judgments found for {resolved_judge} in {judge_path}")
    judge_by_pair = {(j.paper_key, j.field): j for j in judge_judgments.values()}

    sonnet_path = run_dir / JUDGMENTS_DIR / model / FAITHFULNESS_FILE
    stored = {} if force else load_judgments(sonnet_path)
    sonnet_judgments: dict[str, Judgment] = dict(stored)

    schema = PaperConfirmation.model_json_schema()
    calls_made = 0
    total_cost_usd = 0.0

    with tempfile.TemporaryDirectory(prefix="confirm_sonnet_") as tmp:
        tmp_cwd = Path(tmp)
        for paper_key, output in extraction.items():
            found = [(r.field, r.value) for r in output.fields if r.status == "found"]
            if not found:
                continue
            keys = {
                field_name: _confirm_key(model, paper_key, field_name, value)
                for field_name, value in found
            }
            if not force and all(k in sonnet_judgments for k in keys.values()):
                continue
            chunks = [block.text for block in context[paper_key].blocks]
            response = runner(
                model=model,
                system_prompt=CONFIRM_SYSTEM_PROMPT,
                schema=schema,
                text=_render_paper_input(paper_key, chunks, found),
                cwd=tmp_cwd,
            )
            calls_made += 1
            total_cost_usd += float(response.get("total_cost_usd") or 0.0)
            parsed = PaperConfirmation.model_validate(response["structured_output"])
            by_field = {item.field: item for item in parsed.verdicts}
            for field_name, value in found:
                key = keys[field_name]
                item = by_field.get(field_name)
                if item is None:
                    sonnet_judgments[key] = Judgment(
                        key=key,
                        paper_key=paper_key,
                        field=field_name,
                        value=value,
                        verdict=None,
                        flags=["format_failure"],
                    )
                else:
                    verdict = FaithfulnessVerdict(
                        verdict=item.verdict,
                        support_quote=item.support_quote,
                        reason=item.reason,
                    )
                    sonnet_judgments[key] = Judgment(
                        key=key,
                        paper_key=paper_key,
                        field=field_name,
                        value=value,
                        verdict=verdict,
                        flags=flags_for(verdict, chunks),
                    )
            save_judgments(sonnet_path, sonnet_judgments)

    sonnet_by_pair = {(j.paper_key, j.field): j for j in sonnet_judgments.values()}

    n = 0
    sonnet_faithful_count = 0
    judge_faithful_count = 0
    agree = 0
    omitted = 0
    both_faithful = 0
    both_unfaithful = 0
    sonnet_only = 0
    judge_only = 0
    disagreements: list[Disagreement] = []

    for paper_key, output in extraction.items():
        for record in output.fields:
            if record.status != "found":
                continue
            pair = (paper_key, record.field)
            j_judg = judge_by_pair.get(pair)
            s_judg = sonnet_by_pair.get(pair)
            if j_judg is None:
                raise ValueError(f"missing judge verdict for {pair} in {judge_path}")
            n += 1
            jf = _is_faithful(j_judg)
            sf = _is_faithful(s_judg)
            is_omitted = s_judg is None or s_judg.verdict is None
            if is_omitted:
                omitted += 1
            if jf:
                judge_faithful_count += 1
            if sf:
                sonnet_faithful_count += 1
            if not is_omitted and jf == sf:
                agree += 1
                if jf:
                    both_faithful += 1
                else:
                    both_unfaithful += 1
            else:
                if sf and not jf:
                    sonnet_only += 1
                elif jf and not sf:
                    judge_only += 1
                j_flags = "+" + ",".join(j_judg.flags) if j_judg.flags else ""
                j_label = (
                    f"{j_judg.verdict.verdict}{j_flags}"
                    if isinstance(j_judg.verdict, FaithfulnessVerdict)
                    else "none"
                )
                s_flags = "+" + ",".join(s_judg.flags) if s_judg and s_judg.flags else ""
                s_label = (
                    f"{s_judg.verdict.verdict}{s_flags}"
                    if s_judg and isinstance(s_judg.verdict, FaithfulnessVerdict)
                    else "omitted"
                )
                disagreements.append(
                    Disagreement(
                        paper_key=paper_key,
                        field=record.field,
                        judge_faithful=jf,
                        sonnet_faithful=sf,
                        sonnet_omitted=is_omitted,
                        judge_verdict=j_label,
                        sonnet_verdict=s_label,
                    )
                )

    return ConfirmationSummary(
        run_id=run_dir.name,
        model=model,
        judge_id=resolved_judge,
        n=n,
        sonnet_faithful=sonnet_faithful_count,
        judge_faithful=judge_faithful_count,
        agree=agree,
        omitted=omitted,
        both_faithful=both_faithful,
        both_unfaithful=both_unfaithful,
        sonnet_only_faithful=sonnet_only,
        judge_only_faithful=judge_only,
        disagreements=tuple(disagreements),
        calls_made=calls_made,
        total_cost_usd=total_cost_usd,
    )


def render_confirmation(summary: ConfirmationSummary) -> str:
    """Format the Sonnet confirmation agreement report."""
    status = "CONFIRMED" if summary.confirmed else "NOT CONFIRMED"
    lines = [
        f"Sonnet confirmation: {summary.run_id} ({summary.model} vs {summary.judge_id})",
        f"- Found values: {summary.n}",
        f"- Selected judge ({summary.judge_id}) faithful: {summary.judge_faithful}/{summary.n} "
        f"({summary.judge_faithful / summary.n * 100:.1f}%)"
        if summary.n
        else "- Selected judge: 0/0",
        f"- Sonnet ({summary.model}) faithful: {summary.sonnet_faithful}/{summary.n} "
        f"({summary.sonnet_faithful / summary.n * 100:.1f}%)"
        if summary.n
        else "- Sonnet: 0/0",
        f"- Agreement: {summary.agree}/{summary.n} ({summary.agreement_rate * 100:.1f}%) "
        f"-> {status} (bar >= {CONFIRM_AGREEMENT_BAR * 100:.0f}%)",
        f"- Table: both_faithful={summary.both_faithful}, "
        f"both_unfaithful={summary.both_unfaithful}, "
        f"sonnet_only_faithful={summary.sonnet_only_faithful}, "
        f"judge_only_faithful={summary.judge_only_faithful}, omitted={summary.omitted}",
        f"- Calls made: {summary.calls_made}, cost_usd: ${summary.total_cost_usd:.4f}",
    ]
    if summary.disagreements:
        lines.append("- Disagreements:")
        for d in summary.disagreements:
            lines.append(
                f"  - {d.paper_key}:{d.field} — judge={d.judge_verdict} "
                f"(faithful={d.judge_faithful}), sonnet={d.sonnet_verdict} "
                f"(faithful={d.sonnet_faithful})"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(
        description="Confirm faithfulness with Claude Sonnet (1 call/paper, C7 / CG7)."
    )
    parser.add_argument("run_id", help="Run id under EVAL_DATA_DIR/outputs/")
    parser.add_argument("--model", default=SONNET_MODEL, help="Pinned Claude model id")
    parser.add_argument("--judge", default=None, help="Selected judge id override")
    parser.add_argument("--force", action="store_true", help="Ignore cached Sonnet verdicts")
    args = parser.parse_args(argv)
    try:
        summary = confirm_run(
            outputs_dir(data_dir(), args.run_id),
            model=args.model,
            judge_id=args.judge,
            force=args.force,
        )
    except (ValueError, RuntimeError, OSError, claude_cli.ClaudeError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(render_confirmation(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
