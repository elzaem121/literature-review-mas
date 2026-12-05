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

    def entry(number: int, pair: tuple[str, str], verdict: str | None) -> dict:
        if verdict is None:
            payload = None
        elif name == "faithfulness":
            payload = {key: verdict, "support_quote": "", "reason": ""}
        else:
            payload = {key: verdict, "reason": ""}
        return {
            "key": f"key{number}",
            "paper_key": pair[0],
            "field": pair[1],
            "value": "v",
            "verdict": payload,
            "flags": flags.get(pair, []),
        }

    path = run_dir / "judgments" / JUDGE / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    stored = {
        f"key{number}": entry(number, pair, v) for number, (pair, v) in enumerate(verdicts.items())
    }
    path.write_text(json.dumps(stored), encoding="utf-8")


def all_found(verdict: str) -> dict[tuple[str, str], str | None]:
    return dict.fromkeys(FOUND, verdict)


def run_compare(
    base: Path,
    cand: Path,
    reference_file: Path,
    target: str | None = "extraction_found",
    *,
    fix: bool = False,
    judge_id: str | None = None,
    judge_file: Path | None = None,
    budget_s: float | None = None,
    keep_threshold: int | None = None,
) -> Comparison:
    if budget_s is not None or keep_threshold is not None:
        payload: dict[str, Any] = {"reference_run": "base"}
        if budget_s is not None:
            payload["latency_budget_s"] = budget_s
        if keep_threshold is not None:
            payload["keep_threshold"] = keep_threshold
        reference_file.write_text(json.dumps(payload), encoding="utf-8")
    kwargs: dict[str, Any] = {
        "fix": fix,
        "reference_file": reference_file,
        "search_size": SEARCH_SIZE,
    }
    if judge_file is not None:
        kwargs["judge_file"] = judge_file
    return compare(base, cand, GOLD_DIR, target, judge_id, **kwargs)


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
    # reference hits WA1, WB1, WB5; it missed WA6 (failed) and WB4 (exclude); its uncertain on
    # WA2 is not a loss, so including WA2 is not a win
    decide(cand, {"WA2": "include", "WA6": "include", "WB4": "include"})

    result = run_compare(base, cand, reference_file, "screening_include")

    assert net(result, "screening_include") == (2, 0)
    assert result.verdict == "keep"


def test_screening_exclude_counts_gold_excludes_in_both_directions(
    base: Path, cand: Path, reference_file: Path
):
    # reference hits WA4 and WB3; it missed WB2 (include)
    decide(cand, {"WB2": "exclude", "WA4": "include"})

    result = run_compare(base, cand, reference_file, "screening_exclude")

    assert net(result, "screening_exclude") == (1, 1)


def test_a_model_uncertain_is_not_a_loss_on_a_gold_include_and_not_a_win_on_a_gold_exclude(
    base: Path, cand: Path, reference_file: Path
):
    # WB3 is a gold exclude the reference excluded; WA1 a gold include it included
    decide(cand, {"WB3": "uncertain", "WA1": "uncertain"})

    result = run_compare(base, cand, reference_file, "screening_exclude")

    assert net(result, "screening_exclude") == (0, 1)
    assert net(result, "screening_include") == (0, 0)
    assert result.gates["include gate"].passed


def test_an_uncertain_reference_include_that_the_candidate_excludes_is_newly_missed(
    base: Path, cand: Path, reference_file: Path
):
    decide(cand, {"WA2": "exclude"})

    result = run_compare(base, cand, reference_file, "screening_exclude")

    assert net(result, "screening_include") == (0, 1)
    assert not result.gates["include gate"].passed
    assert result.verdict == "reject"


def test_an_include_the_reference_already_missed_is_not_newly_missed(
    base: Path, cand: Path, reference_file: Path
):
    decide(base, {"WA6": "exclude"})
    decide(cand, {"WA6": "failed"})

    result = run_compare(base, cand, reference_file, "screening_exclude")

    assert result.gates["include gate"].passed


def test_the_include_gate_allows_three_uncertain_gold_includes_and_fails_on_four(
    base: Path, cand: Path, reference_file: Path
):
    decide(cand, {"WA1": "uncertain", "WA2": "uncertain", "WA6": "uncertain"})
    three = run_compare(base, cand, reference_file, "screening_exclude")
    decide(cand, {"WB1": "uncertain"})
    four = run_compare(base, cand, reference_file, "screening_exclude")

    assert three.gates["include gate"].passed
    assert not four.gates["include gate"].passed
    assert "4 gold includes uncertain" in four.gates["include gate"].detail
    assert four.verdict == "reject"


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

    assert net(result, "screening_include") == (2, 1)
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


def test_latency_is_report_only_and_never_rejects_above_the_budget(
    base: Path, reference_file: Path
):
    above = run_compare(base, base, reference_file, budget_s=ESTIMATE_S - 1)
    at = run_compare(base, base, reference_file, budget_s=ESTIMATE_S)

    assert above.gates["latency gate"].report_only
    assert above.gates["latency gate"].passed
    assert above.verdict == "no change"
    assert "| latency gate | report only |" in render(above)
    assert at.gates["latency gate"].report_only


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

    result = run_compare(base, cand, reference_file, "extraction_found")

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
    decide(cand, {"WA6": "include"})
    one = run_compare(base, cand, reference_file, "screening_include")
    decide(cand, {"WB4": "include"})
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


def test_a_correctness_loss_of_two_rejects_as_a_guard_and_lists_flipped_fields(
    base: Path, cand: Path, reference_file: Path
):
    judge(base, "correctness", all_found("yes"))
    judge(
        cand,
        "correctness",
        {**all_found("yes"), ("WA1", "method"): "no", ("WA1", "dataset"): "no"},
    )

    result = run_compare(base, cand, reference_file, judge_id=JUDGE)

    assert net(result, "correctness") == (0, 2)
    assert net(result, "complete") == (0, 2)
    assert result.metrics["correctness"].worse
    assert result.verdict == "reject"
    assert result.metrics["correctness"].loss_fields == (("WA1", "dataset"), ("WA1", "method"))
    assert "Correctness flipped fields (owner review)" in render(result)


def test_partial_counts_as_correct_while_complete_is_yes_only_and_report_only(
    base: Path, cand: Path, reference_file: Path
):
    judge(base, "correctness", all_found("yes"))
    judge(
        cand,
        "correctness",
        {**all_found("yes"), ("WA1", "method"): "partial", ("WA1", "dataset"): "partial"},
    )

    result = run_compare(base, cand, reference_file, judge_id=JUDGE)

    assert net(result, "correctness") == (0, 0)
    assert net(result, "complete") == (0, 2)
    assert result.metrics["complete"].worse
    assert result.verdict == "no change"
    assert "| `complete` (report only) | 0 | 2 | -2 | yes |" in render(result)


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


@pytest.mark.parametrize("target", ["search_precision", "retrieval_recall", "latency", ""])
def test_only_a_guard_capable_metric_can_be_the_target(
    base: Path, cand: Path, reference_file: Path, target: str
):
    with pytest.raises(ValueError, match="target"):
        run_compare(base, cand, reference_file, target)


def test_search_precision_as_a_target_needs_a_live_search_in_the_candidate(
    base: Path, cand: Path, reference_file: Path
):
    with pytest.raises(ValueError, match="no live search.json"):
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
    decide(cand, {"WA6": "include", "WB4": "include"})

    text = render(run_compare(base, cand, reference_file, "screening_include"))

    assert "candidate `cand` against reference `base`" in text
    assert "| `screening_include` (target) | 2 | 0 | +2 | no |" in text
    assert "| `search_precision` | not measured | | | no live search.json |" in text
    assert "| `retrieval_recall` (report only) | 0 | 0 | +0 | no |" in text
    assert "| include gate | pass |" in text
    assert "Verdict: **keep** (target `screening_include`)" in text
    assert "Target win papers: WA6, WB4" in text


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


def test_the_committed_reference_names_the_current_reference():
    assert load_reference().reference_run == "20261203T163148-phase1-8a13fd8"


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


def test_amendment_a_prompt_recall_is_target_or_guard_and_retrieval_recall_is_report_only(
    base: Path, cand: Path, reference_file: Path
):
    # Push two retrieval_recall fields out of top 5: report-only, so it does not reject.
    def drop_top5(retrieval: dict) -> None:
        for chunk in retrieval["WA1"]:
            chunk["rank"] = 6

    edit(cand / "retrieval.json", drop_top5)
    report_only = run_compare(base, cand, reference_file)
    assert report_only.metrics["retrieval_recall"].worse
    assert report_only.verdict == "no change"

    # Drop two prompt_recall hits in context.json: guard, so it rejects.
    def drop_context(context: dict) -> None:
        context["WA1"]["blocks"] = []

    edit(cand / "context.json", drop_context)
    guarded = run_compare(base, cand, reference_file)
    assert guarded.metrics["prompt_recall"].worse
    assert guarded.verdict == "reject"


def test_amendment_b_dropping_an_unfaithful_reference_value_is_not_an_extraction_found_loss(
    base: Path, cand: Path, reference_file: Path
):
    # Drop WA1 method (unfaithful in base) and WA1 dataset (faithful in base).
    set_status(cand, "WA1", "method", "not_found")
    set_status(cand, "WA1", "dataset", "not_found")
    judge(base, "faithfulness", {**all_found("supported"), ("WA1", "method"): "unsupported"})
    cand_verdicts = {
        pair: "supported" for pair in FOUND if pair not in {("WA1", "method"), ("WA1", "dataset")}
    }
    judge(cand, "faithfulness", cand_verdicts)

    result = run_compare(base, cand, reference_file, judge_id=JUDGE)

    # Only dataset (faithful) counts as a loss; method (unfaithful) does not.
    assert net(result, "extraction_found") == (0, 1)


def test_amendment_c_faithfulness_target_requires_net_at_least_two_plus_repeat_diff(
    base: Path, cand: Path, reference_file: Path, tmp_path: Path
):
    judge_file = tmp_path / "judge.json"
    judge_file.write_text(
        json.dumps({"judge_id": JUDGE, "calibration": {"repeat_diff": 1}}), encoding="utf-8"
    )
    judge(
        base,
        "faithfulness",
        {
            **all_found("supported"),
            ("WA1", "method"): "unsupported",
            ("WB1", "task"): "unsupported",
        },
    )
    judge(cand, "faithfulness", all_found("supported"))

    two = run_compare(
        base, cand, reference_file, "faithfulness", judge_id=JUDGE, judge_file=judge_file
    )
    assert net(two, "faithfulness") == (2, 0)
    assert two.verdict == "no change"

    judge(
        base,
        "faithfulness",
        {
            **all_found("supported"),
            ("WA1", "method"): "unsupported",
            ("WA1", "dataset"): "unsupported",
            ("WB1", "task"): "unsupported",
        },
    )
    three = run_compare(
        base, cand, reference_file, "faithfulness", judge_id=JUDGE, judge_file=judge_file
    )
    assert net(three, "faithfulness") == (3, 0)
    assert three.verdict == "keep"


def test_amendment_d_keep_requires_wins_from_at_least_two_papers_and_prints_them(
    base: Path, cand: Path, reference_file: Path
):
    # Two wins on WB1 only (main_findings and limitations): net +2, 1 paper -> no change.
    def add_two_wb1(context: dict) -> None:
        context["WB1"]["blocks"].append(
            {
                "block_id": "B3",
                "section": "main_findings",
                "rank": 2,
                "page": 2,
                "ordinal": 1,
                "text": (
                    "The framework implies that moderation practices shape wellbeing outcomes. "
                    "The framework is untested and needs empirical validation in future work."
                ),
            }
        )

    edit(cand / "context.json", add_two_wb1)
    one_paper = run_compare(base, cand, reference_file, "prompt_recall")
    assert net(one_paper, "prompt_recall") == (2, 0)
    assert one_paper.metrics["prompt_recall"].win_papers == ("WB1",)
    assert one_paper.verdict == "no change"
    assert "Target win papers: WB1" in render(one_paper)

    # Also win on WA1 (from two papers -> keep).
    edit(base / "context.json", lambda ctx: ctx["WA1"]["blocks"].clear())
    two_papers = run_compare(base, cand, reference_file, "prompt_recall")
    assert two_papers.metrics["prompt_recall"].win_papers == ("WA1", "WB1")
    assert two_papers.verdict == "keep"
    assert "Target win papers: WA1, WB1" in render(two_papers)


def test_amendment_e_latency_reuses_ref_screening_time_when_screening_is_unchanged(
    base: Path, cand: Path, reference_file: Path
):
    # Inflate candidate screening time: ignored while screening model & prompt match.
    edit(cand / "timings.json", lambda t: t.update(screening_pass_s=[200.0, 200.0]))
    unchanged = run_compare(base, cand, reference_file, budget_s=ESTIMATE_S)
    assert unchanged.gates["latency gate"].report_only
    assert "ref screening time" in unchanged.gates["latency gate"].detail
    assert f"candidate {ESTIMATE_S:.0f} s" in unchanged.gates["latency gate"].detail

    # Changing screening prompt reports candidate's own screening time (still report-only).
    edit(cand / "provenance.json", lambda p: p["prompt_versions"].update(screening="v2"))
    changed = run_compare(base, cand, reference_file, budget_s=ESTIMATE_S)
    assert changed.gates["latency gate"].report_only
    assert "ref screening time" not in changed.gates["latency gate"].detail
    assert changed.verdict == "no change"


def test_amendment_f_fix_mode_accepts_when_no_guard_or_gate_fails_and_rejects_otherwise(
    base: Path, cand: Path, reference_file: Path
):
    accepted = run_compare(base, cand, reference_file, target=None, fix=True)
    assert accepted.verdict == "accept fix"
    assert "Verdict: **accept fix** (fix)" in render(accepted)

    decide(cand, {"WA4": "include", "WB3": "include"})
    rejected = run_compare(base, cand, reference_file, target=None, fix=True)
    assert rejected.verdict == "reject"

    with pytest.raises(ValueError, match="--fix takes no --target"):
        run_compare(base, cand, reference_file, target="extraction_found", fix=True)
    with pytest.raises(ValueError, match="required unless --fix"):
        run_compare(base, cand, reference_file, target=None, fix=False)


def test_fix_flag_runs_from_the_command_line(cli: Callable[..., int], capsys):
    assert cli(["--cand", "cand", "--fix"]) == 0
    assert "Verdict: **accept fix** (fix)" in capsys.readouterr().out


def test_amendments_h_and_i_keep_threshold_applies_to_correctness_target_only(
    base: Path, cand: Path, reference_file: Path
):
    judge(
        base,
        "correctness",
        {**all_found("yes"), ("WA1", "method"): "no", ("WB1", "task"): "no"},
    )
    judge(cand, "correctness", all_found("yes"))

    # Default keep_threshold=2 keeps correctness at net +2 across 2 papers.
    at_two = run_compare(base, cand, reference_file, "correctness", judge_id=JUDGE)
    assert at_two.verdict == "keep"

    # Raised keep_threshold=3 blocks correctness at net +2...
    blocked = run_compare(
        base, cand, reference_file, "correctness", judge_id=JUDGE, keep_threshold=3
    )
    assert blocked.verdict == "no change"

    # ...and keeps at net +3.
    judge(
        base,
        "correctness",
        {
            **all_found("yes"),
            ("WA1", "method"): "no",
            ("WA1", "dataset"): "no",
            ("WB1", "task"): "no",
        },
    )
    kept = run_compare(base, cand, reference_file, "correctness", judge_id=JUDGE, keep_threshold=3)
    assert kept.verdict == "keep"

    # prompt_recall still keeps at 2 even when keep_threshold=3.
    edit(
        base / "context.json",
        lambda ctx: (ctx["WA1"]["blocks"].clear(), ctx["WB1"]["blocks"].clear()),
    )
    prompt_kept = run_compare(base, cand, reference_file, "prompt_recall", keep_threshold=3)
    assert prompt_kept.verdict == "keep"


def test_a_retrieval_only_run_is_refused_by_compare(base: Path, cand: Path, reference_file: Path):
    edit(
        cand / "provenance.json",
        lambda p: p.update(status="retrieval_only", incomplete_reason=None),
    )

    with pytest.raises(ValueError, match="is retrieval_only"):
        run_compare(base, cand, reference_file)


def test_target_complete_keeps_on_partial_to_yes_and_keeps_correctness_as_guard(
    base: Path, cand: Path, reference_file: Path
):
    # Base has `partial` on WA1:method and WB1:task; cand upgrades both (+2 complete, 0 corr).
    judge(
        base,
        "correctness",
        {**all_found("yes"), ("WA1", "method"): "partial", ("WB1", "task"): "partial"},
    )
    judge(cand, "correctness", all_found("yes"))

    kept = run_compare(base, cand, reference_file, "complete", judge_id=JUDGE)
    assert kept.verdict == "keep"
    assert net(kept, "complete") == (2, 0)
    assert net(kept, "correctness") == (0, 0)
    rendered = render(kept)
    assert "| `complete` (target) |" in rendered
    assert "report only" not in [line for line in rendered.splitlines() if "`complete`" in line][0]
    expected_flips = (
        "Complete flipped fields (owner review): wins=WA1:method, WB1:task; losses=none"
    )
    assert expected_flips in rendered

    # Raised keep_threshold=3 applies to LLM-judged `complete` target too.
    blocked = run_compare(base, cand, reference_file, "complete", judge_id=JUDGE, keep_threshold=3)
    assert blocked.verdict == "no change"

    # Correctness stays an active guard when target is `complete`: losing 2 correctness rejects.
    judge(
        cand,
        "correctness",
        {**all_found("yes"), ("WA1", "dataset"): "no", ("WA1", "main_findings"): "no"},
    )
    rejected = run_compare(base, cand, reference_file, "complete", judge_id=JUDGE)
    assert rejected.metrics["correctness"].worse
    assert rejected.verdict == "reject"


def test_cli_judge_flag_reads_explicit_judge_folder(
    tmp_path: Path, cli: Callable[..., int], capsys: pytest.CaptureFixture[str]
):
    outputs = tmp_path / "data" / "outputs"
    for run_name, verdict in (("base", "partial"), ("cand", "yes")):
        path = outputs / run_name / "judgments" / "alt-judge" / "correctness.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        stored = {
            f"k{i}": {
                "key": f"k{i}",
                "paper_key": pair[0],
                "field": pair[1],
                "value": "v",
                "verdict": {"correct": verdict, "reason": "r"},
                "flags": [],
            }
            for i, pair in enumerate(FOUND)
        }
        path.write_text(json.dumps(stored), encoding="utf-8")

    assert cli(["--cand", "cand", "--target", "complete", "--judge", "alt-judge"]) == 0
    out = capsys.readouterr().out
    assert "Verdict: **keep** (target `complete`)" in out


def live_search(run_dir: Path, papers: dict[str, list[str]], *, durations: dict | None = None):
    """Write a live `search.json`: the frozen snapshots with these openalex ids as top results."""
    snapshots = {}
    for topic_id, keys in papers.items():
        frozen = json.loads((GOLD_DIR / topic_id / "search.json").read_text("utf-8"))
        frozen["papers"] = [{"openalex_id": key, "title": f"Title of {key}"} for key in keys]
        frozen["duration_s"] = (durations or {}).get(topic_id, 10.0)
        snapshots[topic_id] = frozen
    (run_dir / "search.json").write_text(json.dumps(snapshots), encoding="utf-8")


def judged_new_papers(run_dir: Path, decisions: dict[str, dict[str, str]]) -> None:
    topics = {
        topic_id: {
            key: {"decision": decision, "source": "judge"} for key, decision in found.items()
        }
        for topic_id, found in decisions.items()
    }
    (run_dir / "search_judgments.json").write_text(
        json.dumps({"topics": topics, "totals": {}}), encoding="utf-8"
    )


# frozen top 3 hold 3 relevant slots: ta WA1, WA2 (WA2D is a second copy); tb WB1
BETTER = {"ta_mini": ["WA1", "WA2", "WA6"], "tb_mini": ["WB1", "WB4", "WB5"]}


def test_search_precision_counts_the_relevant_slots_of_a_live_search_unpaired(
    base: Path, cand: Path, reference_file: Path
):
    live_search(cand, BETTER)

    result = run_compare(base, cand, reference_file, "search_precision")

    assert net(result, "search_precision") == (3, 0)
    assert result.verdict == "keep"
    assert result.metrics["search_precision"].win_papers == ()
    assert "Target win papers" not in render(result)


def test_a_search_precision_net_of_one_is_no_change_and_two_keeps(
    base: Path, cand: Path, reference_file: Path
):
    live_search(cand, {"ta_mini": ["WA1", "WA2", "WA6"], "tb_mini": ["WB2", "WB3", "WB1"]})
    one = run_compare(base, cand, reference_file, "search_precision")
    live_search(cand, {"ta_mini": ["WA1", "WA2", "WA6"], "tb_mini": ["WB4", "WB2", "WB1"]})
    two = run_compare(base, cand, reference_file, "search_precision")

    assert (net(one, "search_precision"), one.verdict) == ((1, 0), "no change")
    assert (net(two, "search_precision"), two.verdict) == ((2, 0), "keep")


def test_a_live_search_that_loses_two_slots_is_worse_as_a_guard(
    base: Path, cand: Path, reference_file: Path
):
    live_search(cand, {"ta_mini": ["WA1", "WA4", "WA5"], "tb_mini": ["WB2", "WB3", "WB1"]})
    decide(cand, {"WA6": "include"})

    result = run_compare(base, cand, reference_file, "screening_include")

    assert net(result, "search_precision") == (0, 1)
    live_search(cand, {"ta_mini": ["WA4", "WA5", "WA7"], "tb_mini": ["WB2", "WB3", "WB1"]})
    worse = run_compare(base, cand, reference_file, "screening_include")
    assert net(worse, "search_precision") == (0, 2)
    assert worse.verdict == "reject"


def test_a_run_without_a_live_search_leaves_search_precision_out_of_the_guards(
    base: Path, cand: Path, reference_file: Path
):
    decide(cand, {"WA6": "include", "WB4": "include"})

    result = run_compare(base, cand, reference_file, "screening_include")

    assert not result.metrics["search_precision"].measured
    assert result.verdict == "keep"


def test_a_new_paper_without_a_search_judgment_is_an_error_not_a_miss(
    base: Path, cand: Path, reference_file: Path
):
    live_search(cand, {"ta_mini": ["WA1", "WX9", "WA2"], "tb_mini": ["WB1", "WB4", "WB5"]})

    with pytest.raises(ValueError, match="has no search judgment"):
        run_compare(base, cand, reference_file, "search_precision")

    judged_new_papers(cand, {"ta_mini": {"WX9": "include"}})
    assert net(run_compare(base, cand, reference_file, "search_precision"), "search_precision") == (
        3,
        0,
    )


def test_a_search_only_candidate_is_compared_on_search_precision_alone(
    base: Path, cand: Path, reference_file: Path
):
    for name in ("screening_1.json", "screening_2.json", "extraction.json", "timings.json"):
        (cand / name).unlink()
    edit(cand / "provenance.json", lambda data: data.update(status="search_only"))
    live_search(cand, BETTER)

    result = run_compare(base, cand, reference_file, "search_precision")

    assert result.verdict == "keep"
    assert [name for name, m in result.metrics.items() if m.measured] == ["search_precision"]
    assert all(gate.report_only for gate in result.gates.values())


def test_correctness_is_report_only_for_a_pure_screening_change_and_a_guard_for_a_fix(
    base: Path, cand: Path, reference_file: Path
):
    judge(base, "correctness", all_found("yes"))
    judge(
        cand,
        "correctness",
        {**all_found("yes"), ("WA1", "method"): "no", ("WA1", "dataset"): "no"},
    )
    decide(cand, {"WA6": "include", "WB4": "include"})

    pure = run_compare(base, cand, reference_file, "screening_include", judge_id=JUDGE)
    fix = run_compare(base, cand, reference_file, None, fix=True, judge_id=JUDGE)

    assert pure.metrics["correctness"].worse
    assert pure.verdict == "keep"
    assert "`correctness` (report only)" in render(pure)
    assert fix.verdict == "reject"


def test_correctness_stays_a_guard_when_extraction_provenance_changed(
    base: Path, cand: Path, reference_file: Path
):
    judge(base, "correctness", all_found("yes"))
    judge(
        cand,
        "correctness",
        {**all_found("yes"), ("WA1", "method"): "no", ("WA1", "dataset"): "no"},
    )
    decide(cand, {"WA6": "include", "WB4": "include"})
    edit(cand / "provenance.json", lambda data: data["prompt_versions"].update(extraction="v9"))

    result = run_compare(base, cand, reference_file, "screening_include", judge_id=JUDGE)

    assert result.verdict == "reject"
