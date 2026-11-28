import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from eval.harness import compare as compare_module
from eval.harness.compare import (
    Comparison,
    Reference,
    compare,
    load_reference,
    main,
    render,
)
from eval.harness.scoring import score

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "eval"
GOLD_DIR = FIXTURES / "gold"
SEARCH_SIZE = 3
JUDGE = "j1"
# the fixture run's latency estimate: 30 + 25 * 2.5 + 10 * 10
ESTIMATE_S = 192.5
# the (paper, field) values the fixture run reports found, and the ones that are also in the gold
FOUND = [
    ("WA1", "method"),
    ("WA1", "dataset"),
    ("WA1", "main_findings"),
    ("WB1", "task"),
    ("WB1", "main_findings"),
]


@pytest.fixture
def base(tmp_path: Path) -> Path:
    shutil.copytree(FIXTURES / "runs" / "complete", tmp_path / "base")
    return tmp_path / "base"


@pytest.fixture
def cand(tmp_path: Path, base: Path) -> Path:
    shutil.copytree(base, tmp_path / "cand")
    return tmp_path / "cand"


@pytest.fixture
def reference_file(tmp_path: Path) -> Path:
    path = tmp_path / "reference.json"
    path.write_text(json.dumps({"reference_run": "base"}), encoding="utf-8")
    return path


def edit(path: Path, change: Callable[[Any], None]) -> None:
    data = json.loads(path.read_text("utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def decide(run_dir: Path, decisions: dict[str, str]) -> None:
    def change(records: list[dict]) -> None:
        for record in records:
            record["decision"] = decisions.get(record["paper_key"], record["decision"])

    edit(run_dir / "screening_1.json", change)


def set_status(run_dir: Path, paper_key: str, field: str, status: str) -> None:
    def change(extraction: dict) -> None:
        for record in extraction[paper_key]["fields"]:
            if record["field"] == field:
                record["status"] = status

    edit(run_dir / "extraction.json", change)


def judge(
    run_dir: Path,
    name: str,
    verdicts: dict[tuple[str, str], str | None],
    flags: dict[tuple[str, str], list[str]] | None = None,
) -> None:
    """Write a judgments file; a verdict of None is a format failure."""
    flags = flags or {}
    key = "verdict" if name == "faithfulness" else "correct"

    def entry(pair: tuple[str, str], verdict: str | None) -> dict:
        return {
            "paper_key": pair[0],
            "field": pair[1],
            "verdict": None if verdict is None else {key: verdict, "reason": ""},
            "flags": flags.get(pair, []),
        }

    path = run_dir / "judgments" / JUDGE / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    stored = {f"key{number}": entry(pair, v) for number, (pair, v) in enumerate(verdicts.items())}
    path.write_text(json.dumps(stored), encoding="utf-8")


def all_found(verdict: str) -> dict[tuple[str, str], str | None]:
    return dict.fromkeys(FOUND, verdict)


def run_compare(
    base: Path,
    cand: Path,
    reference_file: Path,
    target: str = "extraction_found",
    *,
    judge_id: str | None = None,
    budget_s: float | None = None,
) -> Comparison:
    if budget_s is not None:
        reference_file.write_text(
            json.dumps({"reference_run": "base", "latency_budget_s": budget_s}), encoding="utf-8"
        )
    return compare(
        base,
        cand,
        GOLD_DIR,
        target,
        judge_id,
        reference_file=reference_file,
        search_size=SEARCH_SIZE,
    )


def net(result: Comparison, metric: str) -> tuple[int, int]:
    return result.metrics[metric].wins, result.metrics[metric].losses


def test_comparing_a_run_with_itself_gives_no_change_and_passes_every_gate(
    base: Path, reference_file: Path
):
    result = run_compare(base, base, reference_file)

    assert result.verdict == "no change"
    assert all(gate.passed for gate in result.gates.values())
    assert all(m.wins == m.losses == 0 for m in result.metrics.values() if m.measured)
    assert result.warnings == []


def test_screening_include_counts_gold_includes_the_reference_missed_as_wins(
    base: Path, cand: Path, reference_file: Path
):
    # reference hits WA1, WB1, WB5; it missed WA2 (uncertain), WA6 (failed) and WB4 (exclude)
    decide(cand, {"WA2": "include", "WA6": "include", "WB4": "include"})

    result = run_compare(base, cand, reference_file, "screening_include")

    assert net(result, "screening_include") == (3, 0)
    assert result.verdict == "keep"


def test_screening_exclude_counts_gold_excludes_in_both_directions(
    base: Path, cand: Path, reference_file: Path
):
    # reference hits WA4 and WB3; it missed WB2 (include)
    decide(cand, {"WB2": "exclude", "WA4": "include"})

    result = run_compare(base, cand, reference_file, "screening_exclude")

    assert net(result, "screening_exclude") == (1, 1)


def test_a_model_uncertain_is_neither_an_include_nor_an_exclude(
    base: Path, cand: Path, reference_file: Path
):
    # WB3 is a gold exclude the reference excluded; WA1 a gold include it included
    decide(cand, {"WB3": "uncertain", "WA1": "uncertain"})

    result = run_compare(base, cand, reference_file, "screening_exclude")

    assert net(result, "screening_exclude") == (0, 1)
    assert net(result, "screening_include") == (0, 1)


def test_gold_uncertain_papers_are_left_out_of_both_screening_metrics(
    base: Path, cand: Path, reference_file: Path
):
    # WA5 is gold uncertain; the reference said include
    decide(cand, {"WA5": "exclude"})

    result = run_compare(base, cand, reference_file)

    assert net(result, "screening_include") == (0, 0)
    assert net(result, "screening_exclude") == (0, 0)


def test_the_include_gate_fails_on_one_newly_missed_include_even_when_everything_else_gains(
    base: Path, cand: Path, reference_file: Path
):
    decide(cand, {"WA1": "exclude", "WA2": "include", "WA6": "include", "WB4": "include"})
    decide(cand, {"WB2": "exclude"})
    set_status(cand, "WA1", "limitations", "found")
    set_status(cand, "WB1", "limitations", "found")

    result = run_compare(base, cand, reference_file, "screening_include")

    assert net(result, "screening_include") == (3, 1)
    assert net(result, "screening_exclude") == (1, 0)
    assert net(result, "extraction_found") == (2, 0)
    assert not result.gates["include gate"].passed
    assert result.verdict == "reject"


def test_the_failed_calls_gate_rejects_when_the_candidate_has_more_and_passes_when_equal(
    base: Path, cand: Path, reference_file: Path
):
    # the reference has one failed screening call (WA6)
    decide(cand, {"WA4": "failed"})
    more = run_compare(base, cand, reference_file)

    decide(cand, {"WA6": "include"})
    equal = run_compare(base, cand, reference_file)

    assert not more.gates["failed-calls gate"].passed
    assert more.verdict == "reject"
    assert equal.gates["failed-calls gate"].passed


def test_an_extraction_error_counts_as_a_failed_call(base: Path, cand: Path, reference_file: Path):
    def fail(extraction: dict) -> None:
        extraction["WB1"] = {"fields": [], "raw": None, "error": "Validation failed"}

    edit(cand / "extraction.json", fail)

    result = run_compare(base, cand, reference_file)

    assert not result.gates["failed-calls gate"].passed


def test_the_latency_gate_rejects_above_the_budget_and_passes_at_it(
    base: Path, reference_file: Path
):
    above = run_compare(base, base, reference_file, budget_s=ESTIMATE_S - 1)
    at = run_compare(base, base, reference_file, budget_s=ESTIMATE_S)

    assert not above.gates["latency gate"].passed
    assert above.verdict == "reject"
    assert at.gates["latency gate"].passed


def test_without_a_budget_the_latency_gate_prints_no_budget_and_passes(
    base: Path, reference_file: Path
):
    gate = run_compare(base, base, reference_file).gates["latency gate"]

    assert gate.passed
    assert "no budget" in gate.detail


def test_retrieval_recall_counts_the_gold_quote_in_the_top_five(
    base: Path, cand: Path, reference_file: Path
):
    def change(retrieval: dict) -> None:
        retrieval["WA1"][0]["rank"] = 6  # the method quote falls out of the top 5: a loss
        retrieval["WA1"].append(  # the dataset quote now appears at rank 2: a win
            {
                "paper_key": "WA1",
                "field": "dataset",
                "rank": 2,
                "page": 2,
                "ordinal": 9,
                "text": "Data source: interview recordings, transcribed and analysed "
                "with thematic coding.",
            }
        )

    edit(cand / "retrieval.json", change)

    result = run_compare(base, cand, reference_file, "retrieval_recall")

    assert net(result, "retrieval_recall") == (1, 1)


def test_extraction_found_counts_status_changes_in_both_directions(
    base: Path, cand: Path, reference_file: Path
):
    set_status(cand, "WA1", "limitations", "found")
    set_status(cand, "WB1", "limitations", "found")
    set_status(cand, "WA1", "method", "not_found")

    result = run_compare(base, cand, reference_file)

    assert net(result, "extraction_found") == (2, 1)


def test_a_net_of_exactly_two_keeps_and_a_net_of_one_is_no_change(
    base: Path, cand: Path, reference_file: Path
):
    decide(cand, {"WA2": "include"})
    one = run_compare(base, cand, reference_file, "screening_include")
    decide(cand, {"WA6": "include"})
    two = run_compare(base, cand, reference_file, "screening_include")

    assert (one.verdict, two.verdict) == ("no change", "keep")


def test_a_guard_that_is_worse_by_exactly_two_rejects_and_by_one_does_not(
    base: Path, cand: Path, reference_file: Path
):
    decide(cand, {"WA4": "include"})
    one = run_compare(base, cand, reference_file)
    decide(cand, {"WB3": "include"})
    two = run_compare(base, cand, reference_file)

    assert not one.metrics["screening_exclude"].worse
    assert one.verdict == "no change"
    assert two.metrics["screening_exclude"].worse
    assert two.verdict == "reject"


def test_a_worse_target_alone_does_not_reject(base: Path, cand: Path, reference_file: Path):
    decide(cand, {"WA4": "include", "WB3": "include"})

    result = run_compare(base, cand, reference_file, "screening_exclude")

    assert result.metrics["screening_exclude"].worse
    assert result.verdict == "no change"


def test_faithfulness_counts_only_values_both_runs_report_found(
    base: Path, cand: Path, reference_file: Path
):
    set_status(cand, "WA1", "dataset", "not_found")
    judge(base, "faithfulness", {**all_found("supported"), ("WA1", "method"): "unsupported"})
    cand_verdicts = all_found("supported")
    del cand_verdicts[("WA1", "dataset")]  # not found, so not judged
    judge(cand, "faithfulness", cand_verdicts)

    result = run_compare(base, cand, reference_file, "faithfulness", judge_id=JUDGE)

    assert net(result, "faithfulness") == (1, 0)


def test_partial_and_a_quote_outside_the_context_count_as_unfaithful(
    base: Path, cand: Path, reference_file: Path
):
    judge(base, "faithfulness", {**all_found("supported"), ("WA1", "method"): "partial"})
    judge(
        cand,
        "faithfulness",
        all_found("supported"),
        flags={("WA1", "dataset"): ["quote_not_in_context"]},
    )

    result = run_compare(base, cand, reference_file, "faithfulness", judge_id=JUDGE)

    # method: partial -> supported is a win; dataset: supported -> flagged is a loss
    assert net(result, "faithfulness") == (1, 1)


def test_a_format_failure_is_skipped_and_reported(base: Path, cand: Path, reference_file: Path):
    judge(base, "faithfulness", {**all_found("supported"), ("WA1", "method"): None})
    judge(cand, "faithfulness", all_found("supported"))

    result = run_compare(base, cand, reference_file, "faithfulness", judge_id=JUDGE)

    assert net(result, "faithfulness") == (0, 0)
    assert any("1 values skipped" in warning for warning in result.warnings)


def test_a_found_value_without_a_judgment_is_an_error(base: Path, cand: Path, reference_file: Path):
    verdicts = all_found("supported")
    del verdicts[("WB1", "task")]
    judge(base, "faithfulness", verdicts)
    judge(cand, "faithfulness", all_found("supported"))

    with pytest.raises(ValueError, match="run base has no faithfulness judgment for WB1 task"):
        run_compare(base, cand, reference_file, "faithfulness", judge_id=JUDGE)


def test_a_faithfulness_loss_worse_by_two_rejects_when_it_is_a_guard(
    base: Path, cand: Path, reference_file: Path
):
    judge(base, "faithfulness", all_found("supported"))
    judge(
        cand,
        "faithfulness",
        {**all_found("supported"), ("WA1", "method"): "unsupported", ("WB1", "task"): "partial"},
    )

    result = run_compare(base, cand, reference_file, judge_id=JUDGE)

    assert net(result, "faithfulness") == (0, 2)
    assert result.verdict == "reject"


def test_a_correctness_loss_of_two_alone_does_not_reject(
    base: Path, cand: Path, reference_file: Path
):
    judge(base, "correctness", all_found("yes"))
    judge(
        cand,
        "correctness",
        {**all_found("yes"), ("WA1", "method"): "no", ("WA1", "dataset"): "partial"},
    )

    result = run_compare(base, cand, reference_file, judge_id=JUDGE)

    assert net(result, "correctness") == (0, 2)
    assert result.metrics["correctness"].worse
    assert result.verdict == "no change"


def test_metrics_without_judgments_are_not_measured_and_skipped_as_guards(
    base: Path, cand: Path, reference_file: Path
):
    without_judge = run_compare(base, cand, reference_file)
    without_files = run_compare(base, cand, reference_file, judge_id=JUDGE)

    for result in (without_judge, without_files):
        assert not result.metrics["faithfulness"].measured
        assert not result.metrics["correctness"].measured
        assert not result.metrics["search_precision"].measured
        assert result.verdict == "no change"


def test_a_target_that_is_not_measured_is_refused(base: Path, cand: Path, reference_file: Path):
    with pytest.raises(ValueError, match="target faithfulness is not measured: no judge selected"):
        run_compare(base, cand, reference_file, "faithfulness")


@pytest.mark.parametrize("target", ["search_precision", "correctness", "latency", ""])
def test_only_a_guard_capable_metric_can_be_the_target(
    base: Path, cand: Path, reference_file: Path, target: str
):
    with pytest.raises(ValueError, match="target"):
        run_compare(base, cand, reference_file, target)


def test_search_precision_as_a_target_is_not_measured_until_block_b(
    base: Path, cand: Path, reference_file: Path
):
    with pytest.raises(ValueError, match="not measured until Block B"):
        run_compare(base, cand, reference_file, "search_precision")


def test_runs_with_different_gold_versions_are_refused(
    base: Path, cand: Path, reference_file: Path
):
    edit(cand / "provenance.json", lambda provenance: provenance.update(gold_version="v1"))

    with pytest.raises(ValueError, match="gold_version differs: base has v0, cand has v1"):
        run_compare(base, cand, reference_file)


def test_an_incomplete_run_is_refused(base: Path, reference_file: Path):
    incomplete = FIXTURES / "runs" / "incomplete"

    with pytest.raises(ValueError, match="run incomplete is incomplete .*re-run it"):
        run_compare(base, incomplete, reference_file)


def test_a_model_identity_or_ollama_version_difference_warns_once(
    base: Path, cand: Path, reference_file: Path
):
    edit(
        cand / "provenance.json",
        lambda provenance: provenance.update(
            model_identities={"m": "other-identity"}, ollama_version="0.40.14"
        ),
    )

    warnings = run_compare(base, cand, reference_file).warnings

    assert len(warnings) == 1
    assert "model identity sha256:0000 (assumed) vs other-identity" in warnings[0]
    assert "Ollama version unrecorded vs 0.40.14" in warnings[0]


def test_a_recorded_identity_equal_to_the_assumed_one_does_not_warn(
    base: Path, cand: Path, reference_file: Path
):
    edit(
        cand / "provenance.json",
        lambda provenance: provenance.update(model_identities={"m": "sha256:0000"}),
    )

    assert run_compare(base, cand, reference_file).warnings == []


def test_the_rendered_block_names_the_target_gates_and_verdict(
    base: Path, cand: Path, reference_file: Path
):
    decide(cand, {"WA2": "include", "WA6": "include"})

    text = render(run_compare(base, cand, reference_file, "screening_include"))

    assert "candidate `cand` against reference `base`" in text
    assert "| `screening_include` (target) | 2 | 0 | +2 | no |" in text
    assert "| `search_precision` | not measured | | | not measured until Block B |" in text
    assert "| `correctness` (report only) | not measured" in text
    assert "| include gate | pass |" in text
    assert "Verdict: **keep** (target `screening_include`)" in text


def test_the_reference_file_holds_the_run_and_later_the_budget(tmp_path: Path):
    path = tmp_path / "reference.json"
    path.write_text(
        json.dumps({"reference_run": "r1", "latency_budget_s": 200.0, "latency_runs": ["a", "b"]}),
        encoding="utf-8",
    )

    assert load_reference(path) == Reference(
        reference_run="r1", latency_budget_s=200.0, latency_runs=["a", "b"]
    )


def test_a_missing_or_misspelled_reference_file_is_an_error(tmp_path: Path):
    with pytest.raises(ValueError, match="does not exist"):
        load_reference(tmp_path / "missing.json")
    path = tmp_path / "reference.json"
    path.write_text(json.dumps({"reference_run": "r1", "latency_budget": 1}), encoding="utf-8")
    with pytest.raises(ValueError, match="latency_budget"):
        load_reference(path)


def test_the_committed_reference_names_the_cluster_baseline():
    assert load_reference().reference_run == "20261127T160606-phase1-e7f7169"


@pytest.fixture
def cli(
    tmp_path: Path, base: Path, cand: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[..., int]:
    """Run `main` on the fixture runs, with the reference file naming the run `base`."""
    root = tmp_path / "data"
    (root / "outputs").mkdir(parents=True)
    shutil.move(base, root / "outputs" / "base")
    shutil.move(cand, root / "outputs" / "cand")
    monkeypatch.setattr(compare_module, "data_dir", lambda: root)
    monkeypatch.setattr(compare_module, "DEFAULT_GOLD_DIR", GOLD_DIR)
    monkeypatch.setattr(
        compare_module, "load_reference", lambda *_: Reference(reference_run="base")
    )
    monkeypatch.setattr(compare_module, "_selected_judge_id", lambda: None)
    monkeypatch.setattr(
        compare_module, "score", lambda run_dir, gold, **_: score(run_dir, gold, search_size=3)
    )
    return main


def test_base_defaults_to_the_run_in_the_reference_file(
    cli: Callable[..., int], capsys: pytest.CaptureFixture[str]
):
    assert cli(["--cand", "cand", "--target", "extraction_found"]) == 0

    assert "against reference `base`" in capsys.readouterr().out


def test_base_can_be_given_on_the_command_line(
    cli: Callable[..., int], capsys: pytest.CaptureFixture[str]
):
    assert cli(["--cand", "base", "--base", "cand", "--target", "extraction_found"]) == 0

    assert "candidate `base` against reference `cand`" in capsys.readouterr().out


def test_a_missing_run_ends_with_an_error_message(cli: Callable[..., int]):
    with pytest.raises(SystemExit, match="error: .*provenance.json"):
        cli(["--cand", "nope", "--target", "extraction_found"])


def test_the_selected_judge_comes_from_the_judge_file(tmp_path: Path):
    path = tmp_path / "judge.json"

    assert compare_module._selected_judge_id(path) is None

    path.write_text(json.dumps({"judge_id": "gpt-oss-20b-ctx16k"}), encoding="utf-8")

    assert compare_module._selected_judge_id(path) == "gpt-oss-20b-ctx16k"
