import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from eval.gold_build.files import write_json
from eval.harness.context import require_context
from eval.harness.judge import (
    check_revision_rule,
    correctness_call,
    faithfulness_call,
    flags_for,
    judge_run,
    load_judgments,
    quote_in_chunks,
    resolve_run_judge,
)
from eval.harness.judge import (
    main as judge_main,
)
from eval.harness.judge_prompts import (
    FIELD_DESCRIPTIONS,
    CorrectnessVerdict,
    FaithfulnessVerdict,
    correctness_prompt_sha,
    faithfulness_prompt_sha,
    prompt_sha,
)
from eval.harness.records import ContextBlock

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "eval"
GOLD_DIR = FIXTURES / "gold"
JUDGE_ID = "gpt-oss-20b-ctx16k"


class FakeJudge:
    """Answers every call with a fixed verdict and records the messages it was sent."""

    tag = "gpt-oss:20b-ctx16k"
    identity = "digest+modelfile"

    def __init__(self, quote: str = "") -> None:
        self.quote = quote
        self.calls: list[tuple[str, str, type[BaseModel]]] = []

    async def judge(self, system: str, user: str, schema: type[BaseModel]) -> BaseModel:
        self.calls.append((system, user, schema))
        if schema is FaithfulnessVerdict:
            return FaithfulnessVerdict(verdict="supported", support_quote=self.quote, reason="r")
        return CorrectnessVerdict(correct="yes", reason="r")


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    shutil.copytree(FIXTURES / "runs" / "complete", tmp_path / "complete")
    return tmp_path / "complete"


def run[T](coroutine: Any) -> T:
    return asyncio.run(coroutine)


def blocks(run_dir: Path, paper_key: str) -> list[ContextBlock]:
    return require_context(run_dir)[paper_key].blocks


def test_judge_reads_chunks_from_context_json_and_refuses_when_missing(run_dir: Path):
    (run_dir / "context.json").unlink()

    with pytest.raises(ValueError, match="has no context.json"):
        run(judge_run(run_dir, GOLD_DIR, FakeJudge(), JUDGE_ID))


def test_the_faithfulness_input_has_no_gold_and_the_correctness_input_has_gold_and_no_chunks(
    run_dir: Path, tmp_path: Path
):
    gold_dir = tmp_path / "gold"
    shutil.copytree(GOLD_DIR, gold_dir)
    gold = json.loads((gold_dir / "extraction.json").read_text("utf-8"))
    for paper in gold:
        for field in paper["fields"]:
            field["value"] = f"GOLDVAL-{paper['paper_key']}-{field['field']}"
            field["quote"] = f"GOLDMARK-{paper['paper_key']}-{field['field']}"
    (gold_dir / "extraction.json").write_text(json.dumps(gold), encoding="utf-8")
    chunk_texts = [b.text for key in ("WA1", "WB1") for b in blocks(run_dir, key)]
    judge = FakeJudge()

    run(judge_run(run_dir, gold_dir, judge, JUDGE_ID))

    faithfulness = [user for _, user, schema in judge.calls if schema is FaithfulnessVerdict]
    correctness = [user for _, user, schema in judge.calls if schema is CorrectnessVerdict]
    assert faithfulness and correctness
    assert not any("GOLDMARK" in user or "GOLDVAL" in user for user in faithfulness)
    assert all("GOLDMARK" in user and "GOLDVAL" in user for user in correctness)
    assert all(any(desc in user for desc in FIELD_DESCRIPTIONS.values()) for user in correctness)
    assert not any(text in user for user in correctness for text in chunk_texts)
    assert not any("CHUNK" in user for user in correctness)


def test_only_found_values_are_judged(run_dir: Path):
    counts = run(judge_run(run_dir, GOLD_DIR, FakeJudge(), JUDGE_ID))

    assert counts == {"faithfulness": 5, "correctness": 5, "format_failures": 0}
    judged = load_judgments(run_dir / "judgments" / JUDGE_ID / "faithfulness.json")
    assert sorted((j.paper_key, j.field) for j in judged.values()) == [
        ("WA1", "dataset"),
        ("WA1", "main_findings"),
        ("WA1", "method"),
        ("WB1", "main_findings"),
        ("WB1", "task"),
    ]


def test_a_supported_verdict_whose_quote_is_not_in_the_context_is_flagged(run_dir: Path):
    run(judge_run(run_dir, GOLD_DIR, FakeJudge(quote="a sentence that is nowhere"), JUDGE_ID))

    judged = load_judgments(run_dir / "judgments" / JUDGE_ID / "faithfulness.json")
    assert {tuple(j.flags) for j in judged.values()} == {("quote_not_in_context",)}


def test_a_supported_verdict_with_a_quote_from_the_chunks_is_not_flagged(run_dir: Path):
    quote = "We used a qualitative study design"
    run(judge_run(run_dir, GOLD_DIR, FakeJudge(quote=quote), JUDGE_ID))

    judged = load_judgments(run_dir / "judgments" / JUDGE_ID / "faithfulness.json")
    assert {j.field: j.flags for j in judged.values() if j.paper_key == "WA1"}["method"] == []


def test_stored_keys_are_skipped_and_repeat_ignores_them(run_dir: Path):
    run(judge_run(run_dir, GOLD_DIR, FakeJudge(), JUDGE_ID))
    second = FakeJudge()
    run(judge_run(run_dir, GOLD_DIR, second, JUDGE_ID))
    third = FakeJudge()
    run(judge_run(run_dir, GOLD_DIR, third, JUDGE_ID, repeat=True))

    assert second.calls == []
    assert len(third.calls) == 10
    repeat = run_dir / "judgments" / JUDGE_ID / "repeat"
    assert (repeat / "faithfulness.json").is_file() and (repeat / "correctness.json").is_file()


def test_a_new_prompt_sha_or_identity_changes_every_key():
    base = faithfulness_call(JUDGE_ID, "id-a", "P", "method", "v", ["c"])
    same = faithfulness_call(JUDGE_ID, "id-a", "P", "method", "v", ["c"])
    other_identity = faithfulness_call(JUDGE_ID, "id-b", "P", "method", "v", ["c"])
    other_chunks = faithfulness_call(JUDGE_ID, "id-a", "P", "method", "v", ["c", "d"])
    corr = correctness_call(JUDGE_ID, "id-a", "P", "method", "v", "gv", "q")
    other_gold = correctness_call(JUDGE_ID, "id-a", "P", "method", "v", "gv2", "q")

    assert base.key == same.key
    assert len({base.key, other_identity.key, other_chunks.key}) == 3
    assert corr.key != base.key
    assert corr.key != other_gold.key
    assert len(prompt_sha()) == 64
    assert prompt_sha() == faithfulness_prompt_sha()
    assert len(correctness_prompt_sha()) == 64
    assert correctness_prompt_sha() != faithfulness_prompt_sha()


def test_a_family_clash_is_refused_before_any_call(run_dir: Path):
    judge = FakeJudge()
    judge.tag = "qwen2.5:7b"

    with pytest.raises(ValueError, match="barred family"):
        run(judge_run(run_dir, GOLD_DIR, judge, JUDGE_ID))
    assert judge.calls == []


def test_the_revision_rule_allows_one_second_prompt_and_refuses_a_third(tmp_path: Path):
    attempts = tmp_path / JUDGE_ID
    check_revision_rule(attempts, "sha1")

    write_json(attempts / "sha1.json", {"format_failures": 0})
    check_revision_rule(attempts, "sha1")
    check_revision_rule(attempts, "sha2")

    write_json(attempts / "sha2.json", {"format_failures": 0})
    check_revision_rule(attempts, "sha2")
    with pytest.raises(ValueError, match="no third is allowed"):
        check_revision_rule(attempts, "sha3")


def test_the_judgment_files_are_json_objects_of_key_to_judgment(run_dir: Path):
    run(judge_run(run_dir, GOLD_DIR, FakeJudge(), JUDGE_ID))

    data = json.loads((run_dir / "judgments" / JUDGE_ID / "correctness.json").read_text("utf-8"))
    assert all(key == value["key"] for key, value in data.items())


@pytest.mark.parametrize(
    ("quote", "text", "found"),
    [
        ("capabil- ities of models", "the capabil-\nities of models", True),
        ("capabilities of models", "the capabil-\nities of models", True),
        ("long-term effects", "long-\nterm   effects", True),
        ("two   spaces", "two spaces", True),
        ("completed study surveys.", "completed study surveys and 564 of them", True),
        ("age was positively correlated", "Age was positively correlated with outcomes", True),
        ("We evaluate the robustness", "In this paper, we evaluate the robustness", True),
        (".", "anything with a period.", False),
        ("", "anything", False),
        ("not there", "something else", False),
    ],
)
def test_the_judge_quote_check_ignores_whitespace_and_line_break_hyphenation(
    quote: str, text: str, found: bool
):
    assert quote_in_chunks(quote, [text]) is found


def test_a_quote_may_run_from_one_chunk_into_another_in_either_order():
    chunks = ["unrelated", "ends with the first half of a", "sentence that continues here"]

    assert quote_in_chunks("first half of a sentence that continues", chunks)
    assert quote_in_chunks("first half of a sentence that continues", chunks[::-1])


def test_a_quote_made_of_verbatim_spans_is_found_when_spliced_at_sentences_or_ellipses():
    chunks = ["The study had 20 children. Many details follow here. The study ended."]

    assert quote_in_chunks("The study had 20 children. The study ended.", chunks)
    assert quote_in_chunks("The study had 20 children ... The study ended.", chunks)
    assert quote_in_chunks("The study had 20 children\u2026 The study ended.", chunks)
    assert quote_in_chunks("The study had 20 children [...] The study ended.", chunks)
    assert quote_in_chunks("The study had 20 children [ \u2026 ] The study ended.", chunks)


def test_multi_span_quote_requires_majority_verbatim_and_substantive_anchor():
    chunks = ["The study had 20 children in the cohort. Many details follow here."]

    # 1 of 2 spans (>= 50%) with >= 20 squashed chars matches.
    assert quote_in_chunks(
        "The study had 20 children in the cohort. Paraphrased second sentence.", chunks
    )
    # Below 50% verbatim (1 of 3) fails.
    assert not quote_in_chunks(
        "The study had 20 children in the cohort. First invented claim. Second invented claim.",
        chunks,
    )
    # Matched span shorter than 20 squashed chars ("Many details" = 11 chars) fails.
    assert not quote_in_chunks("Many details ... Nothing like this in the text.", chunks)
    # Single non-matching span still fails.
    assert not quote_in_chunks("The study had 20 children in the cohort and ended.", chunks)


def test_flags_are_derived_from_the_verdict_and_the_chunks():
    ok = FaithfulnessVerdict(verdict="supported", support_quote="capabil- ities", reason="r")
    partial = FaithfulnessVerdict(verdict="partial", support_quote="nowhere", reason="r")

    assert flags_for(ok, ["more capabil-\nities"]) == []
    assert flags_for(ok, ["something else"]) == ["quote_not_in_context"]
    assert flags_for(partial, ["something else"]) == []
    assert flags_for(None, []) == ["format_failure"]


def test_a_stored_verdict_gets_its_flags_derived_again_without_a_call(run_dir: Path):
    quote = "We used a qualitative study design"
    run(judge_run(run_dir, GOLD_DIR, FakeJudge(quote=quote), JUDGE_ID))
    path = run_dir / "judgments" / JUDGE_ID / "faithfulness.json"
    stale = json.loads(path.read_text("utf-8"))
    for judgment in stale.values():
        judgment["flags"] = ["quote_not_in_context"]
    path.write_text(json.dumps(stale), encoding="utf-8")
    second = FakeJudge()

    run(judge_run(run_dir, GOLD_DIR, second, JUDGE_ID))

    assert second.calls == []
    flags = {j.field: j.flags for j in load_judgments(path).values() if j.paper_key == "WA1"}
    assert flags["method"] == []


CALIBRATION_FLAGS = [["--calibration", "--judge", JUDGE_ID], ["--rescore", "abc"]]


@pytest.mark.parametrize("flags", CALIBRATION_FLAGS)
def test_calibration_and_rescore_need_a_set(flags: list[str], capsys):
    with pytest.raises(SystemExit):
        judge_main(flags)

    assert "need --set" in capsys.readouterr().err


def test_correctness_only_skips_faithfulness_and_does_not_need_context(run_dir: Path):
    (run_dir / "context.json").unlink()
    judge = FakeJudge()

    counts = run(judge_run(run_dir, GOLD_DIR, judge, JUDGE_ID, correctness_only=True))

    assert counts == {"faithfulness": 0, "correctness": 5, "format_failures": 0}
    base = run_dir / "judgments" / JUDGE_ID
    assert not (base / "faithfulness.json").exists()
    assert (base / "correctness.json").is_file()
    assert all(schema is CorrectnessVerdict for _, _, schema in judge.calls)


def test_resolve_run_judge_preserves_legacy_selected_sha_and_validates_explicit_judge(
    tmp_path: Path,
):
    judge_file = tmp_path / "judge.json"
    cal_dir = tmp_path / "calibration"
    faith_sha = faithfulness_prompt_sha()
    write_json(
        judge_file,
        {
            "judge_id": "gpt-oss-20b-ctx16k",
            "model": "gpt-oss:20b-ctx16k",
            "identity": "id16",
            "prompt_sha": "legacy-combined-sha",
            "faithfulness_prompt_sha": faith_sha,
        },
    )

    # Default and explicit selected judge both preserve legacy `prompt_sha` as cache key.
    default_spec = resolve_run_judge(None, judge_file=judge_file, calibration_dir=cal_dir)
    explicit_sel = resolve_run_judge(
        "gpt-oss-20b-ctx16k", judge_file=judge_file, calibration_dir=cal_dir
    )
    assert default_spec == explicit_sel
    assert default_spec.cache_faith_sha == "legacy-combined-sha"
    assert default_spec.expected_faith_sha == faith_sha

    # Explicit unselected judge without a calibration record is refused.
    with pytest.raises(ValueError, match="no passed calibration record"):
        resolve_run_judge("gpt-oss-20b-ctx32k", judge_file=judge_file, calibration_dir=cal_dir)

    # Failed calibration record is refused.
    attempt_path = cal_dir / "calibration_v1" / "gpt-oss-20b-ctx32k" / f"{faith_sha}.json"
    write_json(
        attempt_path,
        {"model": "gpt-oss:20b-ctx32k", "identity": "id32", "passed": False},
    )
    with pytest.raises(ValueError, match="did not pass calibration"):
        resolve_run_judge("gpt-oss-20b-ctx32k", judge_file=judge_file, calibration_dir=cal_dir)

    # Passed calibration record resolves to the 32k judge with the current faithfulness SHA.
    write_json(
        attempt_path,
        {"model": "gpt-oss:20b-ctx32k", "identity": "id32", "passed": True},
    )
    spec32 = resolve_run_judge("gpt-oss-20b-ctx32k", judge_file=judge_file, calibration_dir=cal_dir)
    assert (spec32.judge_id, spec32.model, spec32.identity) == (
        "gpt-oss-20b-ctx32k",
        "gpt-oss:20b-ctx32k",
        "id32",
    )
    assert spec32.expected_faith_sha == faith_sha
    assert spec32.cache_faith_sha == faith_sha

    with pytest.raises(ValueError, match="unknown judge"):
        resolve_run_judge("bogus-judge", judge_file=judge_file, calibration_dir=cal_dir)


def _second_run(run_dir: Path, name: str) -> Path:
    """A copy of the fixture run under a later id in the same outputs folder, with no judgments."""
    later = run_dir.parent / name
    shutil.copytree(FIXTURES / "runs" / "complete", later)
    return later


def test_a_later_run_with_identical_outputs_reuses_the_earlier_verdicts_without_calls(
    run_dir: Path,
):
    run(judge_run(run_dir, GOLD_DIR, FakeJudge(quote="x"), JUDGE_ID))
    later = _second_run(run_dir, "zzz-later")
    judge = FakeJudge()

    counts = run(judge_run(later, GOLD_DIR, judge, JUDGE_ID))

    assert judge.calls == []
    assert counts["faithfulness"] == 5
    for name in ("faithfulness.json", "correctness.json"):
        first = load_judgments(run_dir / "judgments" / JUDGE_ID / name)
        copied = load_judgments(later / "judgments" / JUDGE_ID / name)
        assert {k: j.verdict for k, j in copied.items()} == {k: j.verdict for k, j in first.items()}


def test_the_earliest_verdict_wins_over_a_later_run_that_judged_the_same_input_again(
    run_dir: Path,
):
    run(judge_run(run_dir, GOLD_DIR, FakeJudge(quote="first"), JUDGE_ID))
    later = _second_run(run_dir, "zzz-later")
    isolated = run_dir.parent / "elsewhere" / "zzz-later"
    shutil.copytree(later, isolated)
    run(judge_run(isolated, GOLD_DIR, FakeJudge(quote="rolled again"), JUDGE_ID))
    shutil.copytree(isolated / "judgments", later / "judgments")

    run(judge_run(later, GOLD_DIR, FakeJudge(quote="third"), JUDGE_ID))

    kept = load_judgments(later / "judgments" / JUDGE_ID / "faithfulness.json")
    assert {j.verdict.support_quote for j in kept.values()} == {"first"}


def test_a_changed_value_or_context_or_identity_is_judged_again_and_labels_follow_the_call(
    run_dir: Path,
):
    run(judge_run(run_dir, GOLD_DIR, FakeJudge(), JUDGE_ID))
    later = _second_run(run_dir, "zzz-later")
    context = json.loads((later / "context.json").read_text(encoding="utf-8"))
    first_paper = next(iter(context))
    context[first_paper]["blocks"][0]["text"] += " changed"
    (later / "context.json").write_text(json.dumps(context), encoding="utf-8")
    judge = FakeJudge()

    run(judge_run(later, GOLD_DIR, judge, JUDGE_ID))
    other_identity = FakeJudge()
    other_identity.identity = "another"
    run(judge_run(later, GOLD_DIR, other_identity, JUDGE_ID, repeat=True))

    changed = [c for c in judge.calls if c[2] is FaithfulnessVerdict]
    assert 0 < len(changed) < 5
    assert len(other_identity.calls) == 10
