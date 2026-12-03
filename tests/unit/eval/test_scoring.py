import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from eval.harness.scoring import ratio, score

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "eval"
GOLD_DIR = FIXTURES / "gold"
SEARCH_SIZE = 3


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    """A writable copy of the recorded complete run."""
    shutil.copytree(FIXTURES / "runs" / "complete", tmp_path / "complete")
    return tmp_path / "complete"


def edit(path: Path, change: Callable[[Any], None]) -> None:
    data = json.loads(path.read_text("utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def scored(run_dir: Path) -> dict[str, Any]:
    return score(run_dir, GOLD_DIR, search_size=SEARCH_SIZE)


def kn(value: dict[str, Any]) -> tuple[int, int]:
    return value["k"], value["n"]


def test_ratio_reports_counts_with_the_rate_and_no_rate_for_an_empty_total():
    assert ratio(1, 4) == {"k": 1, "n": 4, "rate": 0.25}
    assert ratio(0, 0) == {"k": 0, "n": 0, "rate": None}


def test_the_results_file_names_the_run_and_copies_its_provenance():
    results = score(FIXTURES / "runs" / "complete", GOLD_DIR, search_size=SEARCH_SIZE)

    assert results["run_id"] == "complete"
    assert results["status"] == "complete"
    assert results["provenance"]["adapter"] == "phase1"
    assert results["provenance"]["context_length"] == "ollama_default"


def test_an_old_run_without_the_new_provenance_fields_is_rescored_without_them():
    results = score(FIXTURES / "runs" / "complete", GOLD_DIR, search_size=SEARCH_SIZE)

    assert "context_lengths" not in results["provenance"]
    assert "model_identities" not in results["provenance"]
    assert "ollama_version" not in results["provenance"]


def test_a_run_with_the_new_provenance_fields_keeps_them(run_dir: Path):
    def add(data: Any) -> None:
        data.update(context_lengths={"m": 16384}, model_identities={"m": "abc"}, ollama_version="1")

    edit(run_dir / "provenance.json", add)

    provenance = scored(run_dir)["provenance"]

    assert provenance["context_lengths"] == {"m": 16384}
    assert provenance["model_identities"] == {"m": "abc"}
    assert provenance["ollama_version"] == "1"


def test_the_gold_by_model_table_per_topic_and_pooled(run_dir: Path):
    screening = scored(run_dir)["screening"]

    assert screening["topics"]["ta_mini"]["table"] == {
        "include": {"include": 1, "exclude": 0, "uncertain": 1, "failed": 1},
        "exclude": {"include": 0, "exclude": 1, "uncertain": 0, "failed": 0},
        "uncertain": {"include": 1, "exclude": 0, "uncertain": 0, "failed": 0},
    }
    assert screening["topics"]["tb_mini"]["table"] == {
        "include": {"include": 2, "exclude": 1, "uncertain": 0, "failed": 0},
        "exclude": {"include": 1, "exclude": 1, "uncertain": 0, "failed": 0},
        "uncertain": {"include": 0, "exclude": 0, "uncertain": 0, "failed": 0},
    }
    assert screening["pooled"]["table"] == {
        "include": {"include": 3, "exclude": 1, "uncertain": 1, "failed": 1},
        "exclude": {"include": 1, "exclude": 2, "uncertain": 0, "failed": 0},
        "uncertain": {"include": 1, "exclude": 0, "uncertain": 0, "failed": 0},
    }


def test_an_uncertain_or_failed_call_is_an_include_miss(run_dir: Path):
    topic = scored(run_dir)["screening"]["topics"]["ta_mini"]

    # gold includes WA1, WA2, WA6; the model said include, uncertain, failed
    assert kn(topic["include_recall"]) == (1, 3)
    assert topic["failed"] == 1


def test_exclude_recall_hard_errors_and_gold_uncertain_outcomes(run_dir: Path):
    screening = scored(run_dir)["screening"]

    assert kn(screening["topics"]["ta_mini"]["exclude_recall"]) == (1, 1)
    assert kn(screening["topics"]["ta_mini"]["hard_errors"]) == (0, 4)
    assert kn(screening["topics"]["tb_mini"]["exclude_recall"]) == (1, 2)
    # WB4 gold include -> exclude and WB2 gold exclude -> include
    assert kn(screening["topics"]["tb_mini"]["hard_errors"]) == (2, 5)
    assert kn(screening["pooled"]["include_recall"]) == (3, 6)
    assert kn(screening["pooled"]["exclude_recall"]) == (2, 3)
    assert kn(screening["pooled"]["hard_errors"]) == (2, 9)
    assert screening["pooled"]["gold_uncertain_outcomes"] == {
        "include": 1,
        "exclude": 0,
        "uncertain": 0,
        "failed": 0,
    }


def test_only_the_screening_set_is_scored(run_dir: Path):
    pooled = scored(run_dir)["screening"]["pooled"]

    # 12 labeled papers, 10 of them in a screening set
    assert sum(sum(row.values()) for row in pooled["table"].values()) == 10


def test_flips_between_the_two_screening_runs_in_total_and_among_gold_includes(run_dir: Path):
    # WA2, WA5, WA6 and WB2 changed; WA2 and WA6 are gold includes
    assert scored(run_dir)["noise"] == {"flips_total": 4, "flips_gold_include": 2}


def test_precision_at_k_counts_gold_includes_and_a_second_copy_as_not_relevant(run_dir: Path):
    search = scored(run_dir)["search"]["precision_at_10"]

    # topic A top 3: WA1 include, WA2 include, WA2D = second copy of WA2
    assert kn(search["topics"]["ta_mini"]) == (2, 3)
    # topic B top 3: WB1 include, WB2 exclude, WB3 exclude
    assert kn(search["topics"]["tb_mini"]) == (1, 3)
    assert kn(search["pooled"]) == (3, 6)


def test_precision_stops_at_the_search_set_size(run_dir: Path):
    # the fourth snapshot result is not in the pool, so a size of 4 cannot be scored
    with pytest.raises(ValueError, match="ta_mini: search result 4 is not in the gold pool"):
        score(run_dir, GOLD_DIR, search_size=4)


def test_retrieval_recall_per_field_including_a_quote_split_over_two_chunks(run_dir: Path):
    recall = scored(run_dir)["retrieval"]["recall_at_5"]

    # WA1: method hit, dataset miss, findings hit, limitations hit only by joining chunks 3+4
    # WB1: task hit, findings miss (wrong chunk), limitations miss (nothing retrieved)
    assert {field: kn(value) for field, value in recall["fields"].items()} == {
        "method": (1, 1),
        "dataset": (0, 1),
        "task": (1, 1),
        "main_findings": (1, 2),
        "limitations": (1, 2),
    }
    assert kn(recall["pooled"]) == (4, 7)


def test_a_chunk_below_the_recall_cutoff_does_not_count(run_dir: Path):
    def push_down(retrieval: dict) -> None:
        retrieval["WA1"][0]["rank"] = 6

    edit(run_dir / "retrieval.json", push_down)

    recall = scored(run_dir)["retrieval"]["recall_at_5"]

    assert kn(recall["fields"]["method"]) == (0, 1)


def test_extraction_field_status_per_field_and_pooled(run_dir: Path):
    extraction = scored(run_dir)["extraction"]
    found = extraction["found"]

    assert {field: kn(value) for field, value in found["fields"].items()} == {
        "method": (1, 1),
        "dataset": (1, 1),
        "task": (1, 1),
        "main_findings": (2, 2),
        "limitations": (0, 2),
    }
    assert kn(found["pooled"]) == (5, 7)
    assert extraction["evidence"] == "not measured"


def test_evidence_share_counts_verified_found_values_pooled_and_per_field(run_dir: Path):
    edit(
        run_dir / "provenance.json",
        lambda p: p["prompt_versions"].update(extraction="v2"),
    )

    def add_evidence(extraction: dict) -> None:
        ev = {"block_id": "B1", "quote": "q", "page": 1, "ordinal": 0}
        # WA1 has 3 found fields: give 2 evidence, leave main_findings without evidence.
        for record in extraction["WA1"]["fields"]:
            if record["field"] in {"method", "dataset"}:
                record["block_id"], record["quote"], record["evidence"] = "B1", "q", ev
            elif record["field"] == "main_findings":
                record["block_id"], record["quote"], record["evidence"] = "B9", "bad", None
        # WB1: give task evidence, and mark non-gold method found with evidence.
        for record in extraction["WB1"]["fields"]:
            if record["field"] == "task":
                record["block_id"], record["quote"], record["evidence"] = "B1", "q", ev
            elif record["field"] == "method":
                record["status"] = "found"
                record["value"] = "theoretical"
                record["block_id"], record["quote"], record["evidence"] = "B1", "q", ev

    edit(run_dir / "extraction.json", add_evidence)

    evidence = scored(run_dir)["extraction"]["evidence"]

    # 6 reported found values across WA1 + WB1: 4 have verified evidence.
    assert kn(evidence["pooled"]) == (4, 6)
    assert {field: kn(value) for field, value in evidence["fields"].items()} == {
        "method": (2, 2),
        "dataset": (1, 1),
        "task": (1, 1),
        "main_findings": (0, 2),
        "limitations": (0, 0),
    }


def test_a_failed_extraction_misses_its_gold_fields_and_is_counted(run_dir: Path):
    def fail_wa1(extraction: dict) -> None:
        extraction["WA1"] = {"fields": [], "raw": None, "error": "Validation failed"}

    edit(run_dir / "extraction.json", fail_wa1)

    results = scored(run_dir)

    assert kn(results["extraction"]["found"]["pooled"]) == (2, 7)
    assert results["failures"] == {"screening_1": 1, "screening_2": 0, "extraction": 1}


def test_timings_and_the_latency_budget(run_dir: Path):
    results = scored(run_dir)

    # screening: (30 / 10 + 20 / 10) / 2 = 2.5 s per paper
    # retrieval 2.0 + extraction 8.0 = 10.0 s per paper
    # search: mean of 20 s and 40 s = 30 s
    assert results["timings"] == {
        "screening_pass_s": [30.0, 20.0],
        "screening_per_paper_s": 2.5,
        "retrieval_per_paper_s": 2.0,
        "extraction_per_paper_s": 8.0,
        "retrieval_extraction_per_paper_s": 10.0,
    }
    assert results["latency_budget_s"] == 30 + 25 * 2.5 + 10 * 10.0


def test_scoring_twice_gives_the_same_results(run_dir: Path):
    assert scored(run_dir) == scored(run_dir)


def test_an_incomplete_run_is_refused():
    with pytest.raises(ValueError, match="run incomplete is incomplete .*Ollama is not reachable"):
        score(FIXTURES / "runs" / "incomplete", GOLD_DIR, search_size=SEARCH_SIZE)


def test_a_screening_run_that_misses_a_gold_paper_is_an_error(run_dir: Path):
    edit(
        run_dir / "screening_1.json",
        lambda records: records.remove(next(r for r in records if r["paper_key"] == "WB5")),
    )

    with pytest.raises(ValueError, match="screening_1.json has no screening record for paper WB5"):
        scored(run_dir)


def test_a_run_without_retrieval_for_a_gold_paper_is_an_error(run_dir: Path):
    edit(run_dir / "retrieval.json", lambda retrieval: retrieval.pop("WB1"))

    with pytest.raises(ValueError, match="retrieval.json has no entry for.*WB1"):
        scored(run_dir)


FOUND = [
    ("WA1", "method"),
    ("WA1", "dataset"),
    ("WA1", "main_findings"),
    ("WB1", "task"),
    ("WB1", "main_findings"),
]


def write_judgments(run_dir: Path, name: str, rows: list[tuple[str, str, dict[str, Any] | None]]):
    """Write a judgments file; each row is (paper, field, verdict dict or None)."""
    judgments = {
        f"k{number}": {
            "key": f"k{number}",
            "paper_key": paper,
            "field": field,
            "value": "v",
            "verdict": verdict,
            "flags": ["format_failure"] if verdict is None else [],
        }
        for number, (paper, field, verdict) in enumerate(rows)
    }
    path = run_dir / "judgments" / "j1" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(judgments), encoding="utf-8")


def supported(quote: str = "q") -> dict[str, str]:
    return {"verdict": "supported", "support_quote": quote, "reason": "r"}


def unsupported() -> dict[str, str]:
    return {"verdict": "unsupported", "support_quote": "", "reason": "r"}


@pytest.fixture
def judge_file(tmp_path: Path) -> Path:
    path = tmp_path / "judge.json"
    path.write_text(json.dumps({"judge_id": "j1"}), encoding="utf-8")
    return path


def scored_with(run_dir: Path, judge_file: Path) -> dict[str, Any]:
    return score(run_dir, GOLD_DIR, search_size=SEARCH_SIZE, judge_file=judge_file)


def test_a_run_without_a_judge_file_is_scored_exactly_as_before(run_dir: Path, tmp_path: Path):
    write_judgments(run_dir, "faithfulness.json", [(p, f, supported()) for p, f in FOUND])

    results = scored_with(run_dir, tmp_path / "no-such-judge.json")

    assert "faithfulness" not in results and "correctness" not in results
    assert results == scored(run_dir)


def test_a_judge_file_but_an_unjudged_run_adds_no_sections(run_dir: Path, judge_file: Path):
    results = scored_with(run_dir, judge_file)

    assert "faithfulness" not in results and "correctness" not in results


def test_faithfulness_is_the_share_of_found_values_the_judge_supports(
    run_dir: Path, judge_file: Path
):
    verdicts = [supported(), supported(), unsupported(), supported(), unsupported()]
    write_judgments(run_dir, "faithfulness.json", [(p, f, v) for (p, f), v in zip(FOUND, verdicts)])
    correct = {"correct": "yes", "reason": "r"}
    partial = {"correct": "partial", "reason": "r"}
    wrong = {"correct": "no", "reason": "r"}
    write_judgments(
        run_dir,
        "correctness.json",
        [(p, f, v) for (p, f), v in zip(FOUND, [correct, partial, wrong, correct, partial])],
    )

    results = scored_with(run_dir, judge_file)

    faithfulness = results["faithfulness"]
    assert faithfulness["judge_id"] == "j1"
    assert kn(faithfulness["pooled"]) == (3, 5)
    assert kn(faithfulness["fields"]["main_findings"]) == (0, 2)
    assert kn(faithfulness["fields"]["method"]) == (1, 1)
    assert kn(faithfulness["fields"]["limitations"]) == (0, 0)
    assert faithfulness["quote_not_in_context"] == 0
    assert kn(results["correctness"]["pooled"]) == (4, 5)
    assert kn(results["correctness"]["complete"]["pooled"]) == (2, 5)
    assert kn(results["correctness"]["fields"]["dataset"]) == (1, 1)
    assert kn(results["correctness"]["complete"]["fields"]["dataset"]) == (0, 1)
    assert results["correctness"]["calibrated"] is False


def test_a_supported_verdict_flagged_for_its_quote_is_not_faithful_and_is_counted(
    run_dir: Path, judge_file: Path
):
    write_judgments(run_dir, "faithfulness.json", [(p, f, supported()) for p, f in FOUND])
    write_judgments(run_dir, "correctness.json", [(p, f, None) for p, f in FOUND])
    path = run_dir / "judgments" / "j1" / "faithfulness.json"
    data = json.loads(path.read_text("utf-8"))
    data["k0"]["flags"] = ["quote_not_in_context"]
    path.write_text(json.dumps(data), encoding="utf-8")

    results = scored_with(run_dir, judge_file)

    assert kn(results["faithfulness"]["pooled"]) == (4, 5)
    assert results["faithfulness"]["quote_not_in_context"] == 1
    assert results["correctness"]["format_failures"] == 5
    assert kn(results["correctness"]["pooled"]) == (0, 0)


def test_judgments_that_do_not_cover_the_found_values_are_refused(run_dir: Path, judge_file: Path):
    write_judgments(run_dir, "faithfulness.json", [(p, f, supported()) for p, f in FOUND[:4]])
    write_judgments(run_dir, "correctness.json", [(p, f, None) for p, f in FOUND])

    with pytest.raises(ValueError, match="faithfulness.json is out of date"):
        scored_with(run_dir, judge_file)


def test_context_section_reports_prompt_recall_and_prompt_tokens(run_dir: Path):
    context = scored(run_dir)["context"]

    # WA1 dataset quote is in method's chunk, so prompt_recall is 5/7 while recall@5 is 4/7.
    assert {field: kn(value) for field, value in context["prompt_recall"]["fields"].items()} == {
        "method": (1, 1),
        "dataset": (1, 1),
        "task": (1, 1),
        "main_findings": (1, 2),
        "limitations": (1, 2),
    }
    assert kn(context["prompt_recall"]["pooled"]) == (5, 7)
    assert set(context["prompt_tokens"]) == {"WA1", "WB1"}
    assert all(tokens > 0 for tokens in context["prompt_tokens"].values())


def test_a_run_without_context_json_is_scored_without_the_context_section(run_dir: Path):
    (run_dir / "context.json").unlink()

    results = scored(run_dir)

    assert "context" not in results
    assert kn(results["retrieval"]["recall_at_5"]["pooled"]) == (4, 7)


def test_a_retrieval_only_run_is_refused(run_dir: Path):
    edit(
        run_dir / "provenance.json",
        lambda p: p.update(status="retrieval_only", incomplete_reason=None),
    )

    with pytest.raises(ValueError, match="is retrieval_only; not scored"):
        scored(run_dir)


def test_scoring_with_judgments_twice_gives_the_same_results(run_dir: Path, judge_file: Path):
    write_judgments(run_dir, "faithfulness.json", [(p, f, supported()) for p, f in FOUND])
    write_judgments(run_dir, "correctness.json", [(p, f, None) for p, f in FOUND])

    assert scored_with(run_dir, judge_file) == scored_with(run_dir, judge_file)


def test_correctness_only_judgments_score_correctness_without_faithfulness(
    run_dir: Path, judge_file: Path
):
    write_judgments(
        run_dir,
        "correctness.json",
        [(p, f, {"correct": "yes", "reason": "r"}) for p, f in FOUND],
    )

    results = scored_with(run_dir, judge_file)

    assert "faithfulness" not in results
    assert kn(results["correctness"]["pooled"]) == (5, 5)
    assert kn(results["correctness"]["complete"]["pooled"]) == (5, 5)


def test_explicit_judge_id_reads_that_judges_folder_instead_of_judge_file(
    run_dir: Path, tmp_path: Path
):
    # Write judgments under an unselected judge folder `j32` while `judge.json` points to `j1`.
    alt = run_dir / "judgments" / "j32"
    alt.mkdir(parents=True)
    judgments = {
        f"k{i}": {
            "key": f"k{i}",
            "paper_key": paper,
            "field": field,
            "value": "v",
            "verdict": supported(),
            "flags": [],
        }
        for i, (paper, field) in enumerate(FOUND)
    }
    (alt / "faithfulness.json").write_text(json.dumps(judgments), encoding="utf-8")

    results = score(
        run_dir,
        GOLD_DIR,
        search_size=SEARCH_SIZE,
        judge_file=tmp_path / "no-such-judge.json",
        judge_id="j32",
    )

    assert results["faithfulness"]["judge_id"] == "j32"
    assert kn(results["faithfulness"]["pooled"]) == (5, 5)
