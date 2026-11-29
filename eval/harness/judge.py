"""The judge step (`docs/designs/phase2b.md` S3 and A4).

`python -m eval.harness.judge <run_id>` judges a run's saved outputs with the selected judge;
`python -m eval.harness.judge --calibration --judge <judge_id>` scores one candidate judge against
the owner's labels. Judges are eval-only and are never reached through `get_llm`.
"""

import argparse
import asyncio
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, TypeAdapter

from eval.gold_build.files import read_json, write_json
from eval.harness.calibration import (
    agreement,
    judge_faithful,
    load_items,
    load_key,
    load_labels,
    owner_counts,
    paths_for,
    shortfall,
)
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
    prompt_sha,
    render_correctness_user,
    render_faithfulness_user,
)
from eval.harness.records import (
    CalibrationResult,
    ExtractionOutput,
    Judgment,
    JudgmentFlag,
    RetrievedChunk,
    RunProvenance,
)
from eval.harness.text import quote_on_page, rebuild_context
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
    judge_id: str, identity: str, paper_key: str, field: str, value: str, chunks: list[str]
) -> Call:
    """A faithfulness call; it carries the field, the value and the chunks, never the gold quote."""
    call_input = {"field": field, "value": value, "chunks": chunks}
    return Call(
        key=call_key(judge_id, identity, prompt_sha(), call_input),
        paper_key=paper_key,
        field=field,
        value=value,
        system=FAITHFULNESS_SYSTEM_PROMPT,
        user=render_faithfulness_user(field, value, chunks),
        schema=FaithfulnessVerdict,
        chunks=chunks,
    )


def correctness_call(
    judge_id: str, identity: str, paper_key: str, field: str, value: str, gold_quote: str
) -> Call:
    """A correctness call; it carries the field, the value and the gold quote, never the chunks."""
    call_input = {"field": field, "value": value, "gold_quote": gold_quote}
    return Call(
        key=call_key(judge_id, identity, prompt_sha(), call_input),
        paper_key=paper_key,
        field=field,
        value=value,
        system=CORRECTNESS_SYSTEM_PROMPT,
        user=render_correctness_user(field, value, gold_quote),
        schema=CorrectnessVerdict,
        chunks=[],
    )


def quote_in_chunks(quote: str, chunks: list[str]) -> bool:
    """Whether the quote is in one of the chunks, after whitespace normalization."""
    return any(quote_on_page(quote, chunk) for chunk in chunks)


def _flags(call: Call, verdict: BaseModel | None) -> list[JudgmentFlag]:
    if verdict is None:
        return ["format_failure"]
    if (
        isinstance(verdict, FaithfulnessVerdict)
        and verdict.verdict == "supported"
        and not quote_in_chunks(verdict.support_quote, call.chunks)
    ):
        return ["quote_not_in_context"]
    return []


async def run_calls(
    judge: Judge, calls: list[Call], stored: dict[str, Judgment], on_new: Any = None
) -> dict[str, Judgment]:
    """One judgment per call, in call order; a call whose key is stored is not made again."""
    judgments: dict[str, Judgment] = {}
    for call in calls:
        if call.key in stored:
            judgments[call.key] = stored[call.key]
            continue
        verdict = await judge.judge(call.system, call.user, call.schema)
        judgments[call.key] = Judgment(
            key=call.key,
            paper_key=call.paper_key,
            field=call.field,
            value=call.value,
            verdict=verdict,
            flags=_flags(call, verdict),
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


async def _judge_file(
    judge: Judge, calls: list[Call], path: Path, repeat_path: Path, repeat: bool
) -> dict[str, Judgment]:
    """Judge the calls into one file; `repeat` ignores stored verdicts and writes elsewhere."""
    target = repeat_path if repeat else path
    stored = {} if repeat else load_judgments(path)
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
) -> dict[str, int]:
    """Judge a run's found values for faithfulness and its gold-found values for correctness."""
    provenance = RunProvenance.model_validate_json(
        (run_dir / "provenance.json").read_text(encoding="utf-8")
    )
    check_judge_family(judge.tag, provenance.models.values())
    retrieval = TypeAdapter(dict[str, list[RetrievedChunk]]).validate_json(
        (run_dir / "retrieval.json").read_text(encoding="utf-8")
    )
    extraction = TypeAdapter(dict[str, ExtractionOutput]).validate_json(
        (run_dir / "extraction.json").read_text(encoding="utf-8")
    )
    faithfulness: list[Call] = []
    for paper_key, output in extraction.items():
        chunks = rebuild_context(retrieval[paper_key])
        faithfulness += [
            faithfulness_call(
                judge_id, judge.identity, paper_key, record.field, record.value, chunks
            )
            for record in output.fields
            if record.status == "found"
        ]
    correctness: list[Call] = []
    for gold in load_extraction_gold(gold_dir):
        reported = {r.field: r for r in extraction[gold.paper_key].fields if r.status == "found"}
        correctness += [
            correctness_call(
                judge_id,
                judge.identity,
                gold.paper_key,
                field.field,
                reported[field.field].value,
                field.quote,
            )
            for field in gold.fields
            if field.field in reported
        ]
    base = run_dir / JUDGMENTS_DIR / judge_id
    judged = {}
    for name, calls in ((FAITHFULNESS_FILE, faithfulness), (CORRECTNESS_FILE, correctness)):
        judged[name] = await _judge_file(
            judge, calls, base / name, base / REPEAT_DIR / name, repeat
        )
    return {
        "faithfulness": len(judged[FAITHFULNESS_FILE]),
        "correctness": len(judged[CORRECTNESS_FILE]),
        "format_failures": sum(
            "format_failure" in j.flags for file in judged.values() for j in file.values()
        ),
    }


def check_revision_rule(attempts_dir: Path, sha: str) -> None:
    """Refuse a third prompt for a judge, or a second one when the first had no format failures."""
    previous = {path.stem: read_json(path) for path in attempts_dir.glob("*.json")}
    if sha in previous or not previous:
        return
    if len(previous) >= MAX_PROMPTS_PER_JUDGE:
        raise ValueError(
            f"{attempts_dir.name} already has {len(previous)} prompt attempts; no third is allowed"
        )
    if not any(attempt["format_failures"] for attempt in previous.values()):
        raise ValueError(
            f"{attempts_dir.name}'s first attempt had no format failures; its prompt may not change"
        )


def count_attempts(calibration_dir: Path) -> int:
    """The judge and prompt attempts recorded so far, over all judges."""
    return len(list(calibration_dir.glob("*/*.json")))


async def calibrate(
    judge: Judge,
    judge_id: str,
    data_root: Path,
    *,
    repeat: bool = False,
    calibration_dir: Path = CALIBRATION_DIR,
    judge_file: Path = JUDGE_FILE,
) -> CalibrationResult:
    """Score one judge on the owner-labelled calibration set; a pass writes `eval/judge.json`.

    With `repeat`, the selected judge judges the set again and the number of items whose faithful or
    unfaithful outcome changed is added to `eval/judge.json`.
    """
    paths = paths_for(data_root)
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
        check_revision_rule(calibration_dir / judge_id, sha)
    calls = [
        faithfulness_call(judge_id, judge.identity, i.item_id, i.field, i.value, i.chunks)
        for i in load_items(paths.items)
    ]
    first_path = paths.judgments / judge_id / f"{sha}.json"
    repeat_path = paths.judgments / judge_id / REPEAT_DIR / f"{sha}.json"
    judged = await _judge_file(judge, calls, first_path, repeat_path, repeat)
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
        calibration_dir / judge_id / f"{sha}.json",
        {
            "judge_id": judge_id,
            "model": judge.tag,
            "identity": judge.identity,
            "prompt_version": PROMPT_VERSION,
            **result.model_dump(mode="json"),
        },
    )
    if result.passed:
        write_json(
            judge_file,
            {
                "judge_id": judge_id,
                "model": judge.tag,
                "identity": judge.identity,
                "ollama_version": judge.ollama_version,
                "prompt_version": PROMPT_VERSION,
                "prompt_sha": sha,
                "calibration": result.model_dump(mode="json")
                | {"attempts": count_attempts(calibration_dir)},
            },
        )
    return result


def _selected_judge(judge_file: Path) -> dict[str, Any]:
    if not judge_file.is_file():
        raise ValueError(f"{judge_file.name} does not exist; no judge has passed calibration yet")
    return read_json(judge_file)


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
    args = parser.parse_args(argv)
    try:
        if args.calibration:
            if not args.judge or args.judge not in CLUSTER_JUDGES:
                parser.error(f"--calibration needs --judge, one of {sorted(CLUSTER_JUDGES)}")
            judge = _ready_judge(CLUSTER_JUDGES[args.judge])
            result = asyncio.run(calibrate(judge, args.judge, data_dir(), repeat=args.repeat))
            print(result.model_dump_json(indent=2))
            print("PASSED" if result.passed else "FAILED")
        else:
            if not args.run_id:
                parser.error("a run id is needed")
            selected = _selected_judge(JUDGE_FILE)
            judge = _ready_judge(selected["model"])
            if (judge.identity, prompt_sha()) != (selected["identity"], selected["prompt_sha"]):
                raise ValueError(
                    "the judge model or prompt changed since calibration; re-calibrate"
                )
            counts = asyncio.run(
                judge_run(
                    outputs_dir(data_dir(), args.run_id),
                    DEFAULT_GOLD_DIR,
                    judge,
                    selected["judge_id"],
                    repeat=args.repeat,
                )
            )
            print(counts)
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print("Now back up the data folder: make eval-sync")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
