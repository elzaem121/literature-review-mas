"""The judge step (`docs/designs/phase2b.md` S3 and A4).

`python -m eval.harness.judge <run_id>` judges a run's saved outputs with the selected judge;
`python -m eval.harness.judge --calibration --judge <judge_id>` scores one candidate judge against
the owner's labels. Judges are eval-only and are never reached through `get_llm`.
"""

import argparse
import asyncio
import hashlib
import json
import re
from dataclasses import dataclass
from itertools import permutations
from pathlib import Path
from typing import Any

from pydantic import BaseModel, TypeAdapter

from eval.gold_build.files import read_json, write_json
from eval.harness.calibration import (
    SPECS,
    CalibrationPaths,
    agreement,
    judge_faithful,
    load_items,
    load_key,
    load_labels,
    owner_counts,
    paths_for,
    shortfall,
)
from eval.harness.context import require_context
from eval.harness.data_dir import data_dir, outputs_dir
from eval.harness.families import check_judge_family
from eval.harness.gold import DEFAULT_GOLD_DIR, load_extraction_gold
from eval.harness.judge_clients import CLUSTER_JUDGES, Judge, OllamaJudge
from eval.harness.judge_prompts import (
    CORRECTNESS_SYSTEM_PROMPT,
    FAITHFULNESS_SYSTEM_PROMPT,
    PROMPT_VERSION,
    CorrectnessVerdict,
    FaithfulnessVerdict,
    correctness_prompt_sha,
    faithfulness_prompt_sha,
    prompt_sha,
    render_correctness_user,
    render_faithfulness_user,
)
from eval.harness.records import (
    CalibrationResult,
    ExtractionOutput,
    Judgment,
    JudgmentFlag,
    RunProvenance,
)
from eval.harness.text import squash
from src.llm.settings import get_settings

REPO_ROOT = Path(__file__).resolve().parents[2]
JUDGE_FILE = REPO_ROOT / "eval" / "judge.json"
CALIBRATION_DIR = REPO_ROOT / "eval" / "calibration"
JUDGMENTS_DIR = "judgments"
REPEAT_DIR = "repeat"
FAITHFULNESS_FILE = "faithfulness.json"
CORRECTNESS_FILE = "correctness.json"
MAX_PROMPTS_PER_JUDGE = 2
JUDGMENTS_TYPE = TypeAdapter(dict[str, Judgment])


@dataclass(frozen=True)
class Call:
    """One judge call: the cache key, what it is about, its messages and its answer schema."""

    key: str
    paper_key: str
    field: str
    value: str
    system: str
    user: str
    schema: type[BaseModel]
    chunks: list[str]


def call_key(judge_id: str, identity: str, sha: str, call_input: dict[str, Any]) -> str:
    """The cache key: SHA-256 of the canonical JSON of the judge, its prompts and the input."""
    canonical = json.dumps(
        {"judge_id": judge_id, "identity": identity, "prompt_sha": sha, "input": call_input},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def faithfulness_call(
    judge_id: str,
    identity: str,
    paper_key: str,
    field: str,
    value: str,
    chunks: list[str],
    sha: str | None = None,
) -> Call:
    """A faithfulness call; it carries the field, the value and the chunks, never the gold quote.

    `sha` is the prompt SHA the key is made with: the current one unless a stored call is looked up.
    """
    call_input = {"field": field, "value": value, "chunks": chunks}
    return Call(
        key=call_key(judge_id, identity, sha or prompt_sha(), call_input),
        paper_key=paper_key,
        field=field,
        value=value,
        system=FAITHFULNESS_SYSTEM_PROMPT,
        user=render_faithfulness_user(field, value, chunks),
        schema=FaithfulnessVerdict,
        chunks=chunks,
    )


def correctness_call(
    judge_id: str,
    identity: str,
    paper_key: str,
    field: str,
    value: str,
    gold_value: str,
    gold_quote: str,
) -> Call:
    """A correctness call; it carries the field, value, gold value and gold quote, never chunks."""
    call_input = {
        "field": field,
        "value": value,
        "gold_value": gold_value,
        "gold_quote": gold_quote,
    }
    return Call(
        key=call_key(judge_id, identity, correctness_prompt_sha(), call_input),
        paper_key=paper_key,
        field=field,
        value=value,
        system=CORRECTNESS_SYSTEM_PROMPT,
        user=render_correctness_user(field, value, gold_value, gold_quote),
        schema=CorrectnessVerdict,
        chunks=[],
    )


# Matches `src/pipeline/extraction/evidence.py`'s ellipsis break (`[...]`, `[…]`, `...`, `…`)
# plus sentence ends (owner decisions 2026-11-29 and 2026-12-01).
QUOTE_SPAN_BREAK = re.compile(r"\[\s*(?:\.\.\.|\u2026)\s*\]|\.\.\.|\u2026|(?<=[.!?])\s+(?=[A-Z])")
# Outer punctuation stripped from each verbatim span (owner decision 2026-12-03: trailing `.` on a
# partial-sentence quote must not trigger a false `quote_not_in_context` flag).
SPAN_EDGE_PUNCTUATION = " .,:;\"'"
# Minimum squashed length for a verbatim span to anchor a multi-span spliced quote (owner decision
# 2026-12-03: prevents short trivial phrases from carrying a majority-span match).
MIN_VERBATIM_SPAN_CHARS = 20


def _span_in_chunks(span: str, squashed_chunks: list[str]) -> bool:
    """Whether one span is in a squashed chunk, or runs from one chunk into another."""
    needle = squash(span.strip(SPAN_EDGE_PUNCTUATION)).lower()
    if not needle:
        return True
    if any(needle in chunk for chunk in squashed_chunks):
        return True
    return any(needle in first + second for first, second in permutations(squashed_chunks, 2))


def quote_in_chunks(quote: str, chunks: list[str]) -> bool:
    """Whether the quote is anchored by verbatim spans copied from the chunks.

    The quote is split at ellipses and at sentence ends (owner decision 2026-11-29); each span is
    checked against one chunk or a pair of chunks, ignoring whitespace, line-break hyphenation,
    case and outer span punctuation. Single-span quotes must match verbatim; multi-span spliced
    quotes pass when at least half of non-empty spans match verbatim and at least one matched span
    is at least `MIN_VERBATIM_SPAN_CHARS` squashed characters (owner decision 2026-12-03). A quote
    with no text never matches.
    """
    if not squash(quote.strip(SPAN_EDGE_PUNCTUATION)):
        return False
    squashed = [squash(chunk).lower() for chunk in chunks]
    needles = [
        needle
        for span in QUOTE_SPAN_BREAK.split(quote)
        if (needle := squash(span.strip(SPAN_EDGE_PUNCTUATION)).lower())
    ]
    if not needles:
        return False
    if len(needles) == 1:
        return _span_in_chunks(needles[0], squashed)
    matched_lengths = [len(needle) for needle in needles if _span_in_chunks(needle, squashed)]
    if len(matched_lengths) == len(needles):
        return True
    return (
        len(matched_lengths) * 2 >= len(needles)
        and max(matched_lengths, default=0) >= MIN_VERBATIM_SPAN_CHARS
    )


def flags_for(verdict: BaseModel | None, chunks: list[str]) -> list[JudgmentFlag]:
    """The flags of a verdict: a format failure, or a `supported` quote not in the chunks."""
    if verdict is None:
        return ["format_failure"]
    if (
        isinstance(verdict, FaithfulnessVerdict)
        and verdict.verdict == "supported"
        and not quote_in_chunks(verdict.support_quote, chunks)
    ):
        return ["quote_not_in_context"]
    return []


def _reflagged(judgment: Judgment, chunks: list[str]) -> Judgment:
    """The stored judgment with its flags derived again (the quote check may have changed)."""
    return judgment.model_copy(update={"flags": flags_for(judgment.verdict, chunks)})


async def run_calls(
    judge: Judge, calls: list[Call], stored: dict[str, Judgment], on_new: Any = None
) -> dict[str, Judgment]:
    """One judgment per call, in call order; a call whose key is stored is not made again."""
    judgments: dict[str, Judgment] = {}
    for call in calls:
        if call.key in stored:
            # Content-addressed key: the verdict is reused, the labels are this call's
            judgments[call.key] = _reflagged(stored[call.key], call.chunks).model_copy(
                update={"paper_key": call.paper_key, "field": call.field, "value": call.value}
            )
            continue
        verdict = await judge.judge(call.system, call.user, call.schema)
        judgments[call.key] = Judgment(
            key=call.key,
            paper_key=call.paper_key,
            field=call.field,
            value=call.value,
            verdict=verdict,
            flags=flags_for(verdict, call.chunks),
        )
        if on_new:
            on_new(judgments)
    return judgments


def load_judgments(path: Path) -> dict[str, Judgment]:
    """The stored judgments of one file; an absent file holds none."""
    if not path.is_file():
        return {}
    return JUDGMENTS_TYPE.validate_json(path.read_text(encoding="utf-8"))


def save_judgments(path: Path, judgments: dict[str, Judgment]) -> None:
    """Write judgments as a JSON object of key to judgment."""
    write_json(path, JUDGMENTS_TYPE.dump_python(judgments, mode="json"))


def earlier_judgments(runs_dir: Path, judge_id: str, file_name: str) -> dict[str, Judgment]:
    """Every stored judgment of one judge and kind across all runs; the earliest run's verdict wins.

    Keys hold the judge identity, prompt SHA, field, value and the exact context (or gold), so a
    byte-identical input in a later run reuses the verdict of the first run that judged it.
    """
    found: dict[str, Judgment] = {}
    for run_path in sorted(runs_dir.iterdir()) if runs_dir.is_dir() else []:
        for key, judgment in load_judgments(
            run_path / JUDGMENTS_DIR / judge_id / file_name
        ).items():
            found.setdefault(key, judgment)
    return found


async def _judge_file(
    judge: Judge,
    calls: list[Call],
    path: Path,
    repeat_path: Path,
    repeat: bool,
    stored: dict[str, Judgment],
) -> dict[str, Judgment]:
    """Judge the calls into one file; `repeat` ignores stored verdicts and writes elsewhere."""
    target = repeat_path if repeat else path
    stored = {} if repeat else stored
    judgments = await run_calls(judge, calls, stored, lambda done: save_judgments(target, done))
    save_judgments(target, judgments)
    return judgments


async def judge_run(
    run_dir: Path,
    gold_dir: Path,
    judge: Judge,
    judge_id: str,
    *,
    repeat: bool = False,
    faithfulness_sha: str | None = None,
    correctness_only: bool = False,
) -> dict[str, int]:
    """Judge a run's found values for faithfulness and its gold-found values for correctness."""
    provenance = RunProvenance.model_validate_json(
        (run_dir / "provenance.json").read_text(encoding="utf-8")
    )
    check_judge_family(judge.tag, provenance.models.values())
    extraction = TypeAdapter(dict[str, ExtractionOutput]).validate_json(
        (run_dir / "extraction.json").read_text(encoding="utf-8")
    )
    faithfulness: list[Call] = []
    if not correctness_only:
        context = require_context(run_dir)
        for paper_key, output in extraction.items():
            chunks = [block.text for block in context[paper_key].blocks]
            faithfulness += [
                faithfulness_call(
                    judge_id,
                    judge.identity,
                    paper_key,
                    record.field,
                    record.value,
                    chunks,
                    sha=faithfulness_sha,
                )
                for record in output.fields
                if record.status == "found"
            ]
    correctness: list[Call] = []
    for gold in load_extraction_gold(gold_dir):
        if gold.paper_key not in extraction:
            continue
        reported = {r.field: r for r in extraction[gold.paper_key].fields if r.status == "found"}
        correctness += [
            correctness_call(
                judge_id,
                judge.identity,
                gold.paper_key,
                field.field,
                reported[field.field].value,
                field.value,
                field.quote,
            )
            for field in gold.fields
            if field.field in reported
        ]
    base = run_dir / JUDGMENTS_DIR / judge_id
    targets: list[tuple[str, list[Call]]] = []
    if not correctness_only:
        targets.append((FAITHFULNESS_FILE, faithfulness))
    if correctness or correctness_only:
        targets.append((CORRECTNESS_FILE, correctness))
    judged = {}
    for name, calls in targets:
        judged[name] = await _judge_file(
            judge,
            calls,
            base / name,
            base / REPEAT_DIR / name,
            repeat,
            earlier_judgments(run_dir.parent, judge_id, name),
        )
    return {
        "faithfulness": len(judged.get(FAITHFULNESS_FILE, {})),
        "correctness": len(judged.get(CORRECTNESS_FILE, {})),
        "format_failures": sum(
            "format_failure" in j.flags for file in judged.values() for j in file.values()
        ),
    }


def check_revision_rule(attempts_dir: Path, sha: str) -> None:
    """Refuse a third prompt for a judge on a set (the owner allows one revision, 2026-11-29)."""
    previous = {path.stem for path in attempts_dir.glob("*.json")}
    if sha not in previous and len(previous) >= MAX_PROMPTS_PER_JUDGE:
        raise ValueError(
            f"{attempts_dir.name} already has {len(previous)} prompt attempts; no third is allowed"
        )


def count_attempts(calibration_dir: Path) -> int:
    """The judge and prompt attempts recorded so far, over all judges."""
    return len(list(calibration_dir.glob("*/*/*.json")))


async def calibrate(
    judge: Judge,
    judge_id: str,
    data_root: Path,
    *,
    repeat: bool = False,
    no_select: bool = False,
    set_name: str,
    calibration_dir: Path = CALIBRATION_DIR,
    judge_file: Path = JUDGE_FILE,
) -> CalibrationResult:
    """Score one judge on an owner-labelled calibration set; a pass writes `eval/judge.json`.

    With `no_select`, the attempt is recorded without changing `eval/judge.json`.
    With `repeat`, the selected judge judges the set again and the number of items whose faithful or
    unfaithful outcome changed is added to `eval/judge.json`.
    """
    if repeat and no_select:
        raise ValueError("--repeat cannot be combined with --no-select")
    paths = paths_for(data_root, set_name)
    attempts_dir = calibration_dir / set_name / judge_id
    labels = load_labels(paths.labels)
    key = load_key(paths.key)
    missing = shortfall(owner_counts(labels, key))
    if missing:
        raise ValueError(f"the labelled set is too small: {missing}")
    sha = prompt_sha()
    selected = read_json(judge_file) if judge_file.is_file() else None
    if repeat:
        if not selected or selected["judge_id"] != judge_id or selected["prompt_sha"] != sha:
            raise ValueError(
                f"--repeat needs {judge_file.name} to name {judge_id} with this prompt"
            )
    else:
        check_revision_rule(attempts_dir, sha)
    calls = [
        faithfulness_call(judge_id, judge.identity, i.item_id, i.field, i.value, i.chunks, sha)
        for i in load_items(paths.items)
    ]
    first_path = _judgments_file(paths, judge_id, sha)
    repeat_path = first_path.parent / REPEAT_DIR / first_path.name
    judged = await _judge_file(
        judge, calls, first_path, repeat_path, repeat, load_judgments(first_path)
    )
    result = agreement(labels, {call.paper_key: judged[call.key] for call in calls}, key)
    if repeat:
        stored = load_judgments(first_path)
        first = {call.paper_key: stored[call.key] for call in calls}
        again = {call.paper_key: judged[call.key] for call in calls}
        result.repeat_diff = sum(
            judge_faithful(first[item_id]) != judge_faithful(again[item_id]) for item_id in first
        )
        selected["calibration"]["repeat_diff"] = result.repeat_diff
        write_json(judge_file, selected)
        return result
    write_json(
        _attempt_file(calibration_dir, set_name, judge_id, sha),
        {
            "set": set_name,
            "judge_id": judge_id,
            "model": judge.tag,
            "identity": judge.identity,
            "prompt_version": PROMPT_VERSION,
            **result.model_dump(mode="json"),
        },
    )
    if result.passed and not no_select:
        write_json(
            judge_file,
            {
                "judge_id": judge_id,
                "model": judge.tag,
                "identity": judge.identity,
                "ollama_version": judge.ollama_version,
                "prompt_version": PROMPT_VERSION,
                "prompt_sha": sha,
                "faithfulness_prompt_sha": sha,
                "calibration": result.model_dump(mode="json")
                | {"attempts": count_attempts(calibration_dir)},
            },
        )
    return result


def _judgments_file(paths: CalibrationPaths, judge_id: str, sha: str) -> Path:
    """Where a judge's verdicts on a set are stored for one prompt."""
    return paths.judgments / judge_id / f"{sha}.json"


def _attempt_file(calibration_dir: Path, set_name: str, judge_id: str, sha: str) -> Path:
    """The committed record of one judge and prompt attempt on a set."""
    return calibration_dir / set_name / judge_id / f"{sha}.json"


def rescore(
    judge_id: str,
    data_root: Path,
    set_name: str,
    sha: str,
    *,
    calibration_dir: Path = CALIBRATION_DIR,
) -> tuple[CalibrationResult, dict[str, Judgment]]:
    """Score a judge's stored calibration verdicts again, with no model call.

    The flags are derived again from each verdict and the item's chunks (the quote check), and the
    agreement is computed against the set's `labels.csv`.
    """
    paths = paths_for(data_root, set_name)
    labels = load_labels(paths.labels)
    stored = load_judgments(_judgments_file(paths, judge_id, sha))
    identity = read_json(_attempt_file(calibration_dir, set_name, judge_id, sha))["identity"]
    again: dict[str, Judgment] = {}
    for item in load_items(paths.items):
        call = faithfulness_call(
            judge_id, identity, item.item_id, item.field, item.value, item.chunks, sha
        )
        again[item.item_id] = _reflagged(stored[call.key], item.chunks)
    return agreement(labels, again, load_key(paths.key)), {j.key: j for j in again.values()}


def _write_rescore(
    judge_id: str,
    data_root: Path,
    set_name: str,
    sha: str,
    calibration_dir: Path,
) -> CalibrationResult:
    """Re-score against the set's labels and write the verdict flags and the attempt record."""
    result, judgments = rescore(judge_id, data_root, set_name, sha, calibration_dir=calibration_dir)
    paths = paths_for(data_root, set_name)
    save_judgments(_judgments_file(paths, judge_id, sha), judgments)
    attempt = _attempt_file(calibration_dir, set_name, judge_id, sha)
    write_json(attempt, read_json(attempt) | result.model_dump(mode="json") | {"rescored": True})
    return result


@dataclass(frozen=True)
class RunJudgeSpec:
    """Resolved judge config for judging a run (selected or explicit calibrated `--judge`)."""

    judge_id: str
    model: str
    identity: str
    expected_faith_sha: str
    cache_faith_sha: str


def _selected_judge(judge_file: Path) -> dict[str, Any]:
    if not judge_file.is_file():
        raise ValueError(f"{judge_file.name} does not exist; no judge has passed calibration yet")
    return read_json(judge_file)


def resolve_run_judge(
    judge_id: str | None,
    *,
    judge_file: Path = JUDGE_FILE,
    calibration_dir: Path = CALIBRATION_DIR,
) -> RunJudgeSpec:
    """Resolve the judge to run: `eval/judge.json` by default, or a passed calibration record."""
    if judge_id is None:
        selected = _selected_judge(judge_file)
        return RunJudgeSpec(
            judge_id=selected["judge_id"],
            model=selected["model"],
            identity=selected["identity"],
            expected_faith_sha=selected.get("faithfulness_prompt_sha", selected["prompt_sha"]),
            cache_faith_sha=selected["prompt_sha"],
        )
    if judge_file.is_file():
        selected = read_json(judge_file)
        if selected.get("judge_id") == judge_id:
            return RunJudgeSpec(
                judge_id=selected["judge_id"],
                model=selected["model"],
                identity=selected["identity"],
                expected_faith_sha=selected.get("faithfulness_prompt_sha", selected["prompt_sha"]),
                cache_faith_sha=selected["prompt_sha"],
            )
    if judge_id not in CLUSTER_JUDGES:
        raise ValueError(f"unknown judge '{judge_id}', expected one of {sorted(CLUSTER_JUDGES)}")
    sha = faithfulness_prompt_sha()
    attempt_path = _attempt_file(calibration_dir, "calibration_v1", judge_id, sha)
    if not attempt_path.is_file():
        raise ValueError(
            f"judge '{judge_id}' has no passed calibration record for the current prompt at "
            f"{attempt_path}; calibrate it first"
        )
    attempt = read_json(attempt_path)
    if not attempt.get("passed"):
        raise ValueError(f"judge '{judge_id}' did not pass calibration on calibration_v1")
    return RunJudgeSpec(
        judge_id=judge_id,
        model=attempt["model"],
        identity=attempt["identity"],
        expected_faith_sha=sha,
        cache_faith_sha=sha,
    )


def _ready_judge(tag: str) -> OllamaJudge:
    judge = OllamaJudge(tag, get_settings().ollama_base_url)
    judge.check()
    return judge


def main(argv: list[str] | None = None) -> int:
    """Command line entry point: judge a run, or calibrate one candidate judge."""
    parser = argparse.ArgumentParser(
        description="Judge a run's saved outputs, or calibrate a judge."
    )
    parser.add_argument("run_id", nargs="?")
    parser.add_argument("--calibration", action="store_true")
    parser.add_argument("--judge")
    parser.add_argument("--repeat", action="store_true")
    parser.add_argument("--no-select", action="store_true")
    parser.add_argument("--correctness-only", action="store_true")
    parser.add_argument("--set", choices=sorted(SPECS), dest="set_name")
    parser.add_argument(
        "--rescore", metavar="PROMPT_SHA", help="re-score stored verdicts, no calls"
    )
    args = parser.parse_args(argv)
    if (args.rescore or args.calibration) and not args.set_name:
        parser.error("--calibration and --rescore need --set")
    try:
        if args.rescore:
            if not args.judge:
                parser.error("--rescore needs --judge")
            result = _write_rescore(
                args.judge, data_dir(), args.set_name, args.rescore, CALIBRATION_DIR
            )
            print(result.model_dump_json(indent=2))
        elif args.calibration:
            if not args.judge or args.judge not in CLUSTER_JUDGES:
                parser.error(f"--calibration needs --judge, one of {sorted(CLUSTER_JUDGES)}")
            judge = _ready_judge(CLUSTER_JUDGES[args.judge])
            result = asyncio.run(
                calibrate(
                    judge,
                    args.judge,
                    data_dir(),
                    repeat=args.repeat,
                    no_select=args.no_select,
                    set_name=args.set_name,
                )
            )
            print(result.model_dump_json(indent=2))
            print("PASSED" if result.passed else "FAILED")
        else:
            if not args.run_id:
                parser.error("a run id is needed")
            spec = resolve_run_judge(
                args.judge, judge_file=JUDGE_FILE, calibration_dir=CALIBRATION_DIR
            )
            judge = _ready_judge(spec.model)
            if (judge.identity, faithfulness_prompt_sha()) != (
                spec.identity,
                spec.expected_faith_sha,
            ):
                raise ValueError(
                    "the judge model or prompt changed since calibration; re-calibrate"
                )
            counts = asyncio.run(
                judge_run(
                    outputs_dir(data_dir(), args.run_id),
                    DEFAULT_GOLD_DIR,
                    judge,
                    spec.judge_id,
                    repeat=args.repeat,
                    faithfulness_sha=spec.cache_faith_sha,
                    correctness_only=args.correctness_only,
                )
            )
            print(counts)
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print("Now back up the data folder: make eval-sync")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
