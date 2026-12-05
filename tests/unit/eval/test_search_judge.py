import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from eval.gold_build.files import load_topics
from eval.harness import search_judge
from eval.harness.gold import load_pool, load_screening_gold
from eval.harness.search_judge import (
    Outcome,
    SearchJudgeValidation,
    judge_run,
    min_agree,
    min_include_agree,
    prompt_sha,
    render_spot_check,
    render_validation,
    require_validated,
    response_model,
    validate,
)
from eval.harness.search_live import JUDGMENTS_FILE, load_search_judgments
from eval.harness.topics import TOPICS_DIR, load_topic

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "eval"
GOLD_DIR = FIXTURES / "gold"
FIXTURE_TOPICS = FIXTURES / "topics"
ANSWERS = {
    "include": {"c1": "yes", "c2": "yes"},
    "exclude": {"c1": "no", "c2": "yes"},
    "uncertain": {"c1": "yes", "c2": "not_stated"},
}


class FakeBackend:
    """A search judge that answers by title from a script and counts its calls."""

    judge_id = "fake-judge"
    identity = "fake+1"

    def __init__(self, by_title: dict[str, str | None], default: str = "exclude") -> None:
        self.by_title = by_title
        self.default = default
        self.calls: list[str] = []

    async def judge_paper(self, topic: Any, title: str, abstract: str) -> Outcome:
        self.calls.append(title)
        decision = self.by_title.get(title, self.default)
        if decision is None:
            return Outcome(None, {}, 5, 1)
        return Outcome(ANSWERS[decision], {c: f"{c} reason" for c in ANSWERS[decision]}, 10, 2)


def gold_titles() -> dict[str, str]:
    """Each screening-set paper's title mapped to its gold decision."""
    labels = {g.paper_key: g for g in load_screening_gold(GOLD_DIR) if g.in_screening_set}
    return {
        paper.title: labels[paper.paper_key].decision
        for topic_id in ("ta_mini", "tb_mini")
        for paper in load_pool(GOLD_DIR, topic_id)
        if paper.paper_key in labels
    }


def run_validate(backend: FakeBackend, tmp_path: Path) -> SearchJudgeValidation:
    return asyncio.run(
        validate(
            backend,
            gold_dir=GOLD_DIR,
            topics_dir=FIXTURE_TOPICS,
            out_dir=tmp_path / "calibration",
            progress=lambda _: None,
        )
    )


def test_a_judge_that_matches_the_gold_passes_every_bar_and_the_file_is_written(tmp_path: Path):
    backend = FakeBackend(gold_titles())

    result = run_validate(backend, tmp_path)

    assert result.passed
    assert (result.agree_k, result.agree_n, result.include_agree_k) == (10, 10, 10)
    assert (result.judge_includes, result.gold_includes, result.format_failures) == (6, 6, 0)
    assert (result.prompt_tokens, result.completion_tokens) == (100, 20)
    assert result.confusion_matrix["include"] == {
        "include": 6,
        "exclude": 0,
        "uncertain": 0,
        "failed": 0,
    }
    stored = json.loads((tmp_path / "calibration" / "fake-judge.json").read_text("utf-8"))
    assert stored["passed"] is True
    assert stored["identity"] == "fake+1"
    assert stored["prompt_sha"] == result.prompt_sha


def test_the_bars_scale_from_48_and_52_of_60():
    assert (min_agree(60), min_include_agree(60)) == (48, 52)
    assert (min_agree(10), min_include_agree(10)) == (8, 9)


def test_a_judge_that_includes_too_much_fails_and_the_report_lists_the_cases(tmp_path: Path):
    scripted = {
        title: "include" for title, decision in gold_titles().items() if decision != "include"
    }
    backend = FakeBackend({**gold_titles(), **scripted})

    result = run_validate(backend, tmp_path)
    text = render_validation(result)

    assert not result.passed
    assert result.judge_includes == 10
    assert len(result.disagreements) == 4
    assert "RESULT: FAILED" in text
    assert "difference 4 (<= 2): FAIL" in text
    assert "gold exclude, judge include" in text


def test_a_format_failure_counts_as_a_disagreement_and_fails_the_gate(tmp_path: Path):
    title = next(title for title, decision in gold_titles().items() if decision == "include")
    backend = FakeBackend({**gold_titles(), title: None})

    result = run_validate(backend, tmp_path)

    assert result.format_failures == 1
    assert result.confusion_matrix["include"]["failed"] == 1
    assert (result.agree_k, result.include_agree_k) == (9, 9)
    assert not result.passed
    assert "format failure" in render_validation(result)


def test_three_way_agreement_is_stricter_than_include_agreement(tmp_path: Path):
    uncertain_gold = next(t for t, d in gold_titles().items() if d == "uncertain")
    exclude_gold = [t for t, d in gold_titles().items() if d == "exclude"]
    flips = {uncertain_gold: "exclude", exclude_gold[0]: "uncertain", exclude_gold[1]: "uncertain"}
    backend = FakeBackend({**gold_titles(), **flips})

    result = run_validate(backend, tmp_path)

    assert (result.agree_k, result.include_agree_k) == (7, 10)
    assert not result.passed


def test_an_unvalidated_failed_or_stale_judge_is_refused(tmp_path: Path):
    backend = FakeBackend(gold_titles())
    topics = load_topics(FIXTURE_TOPICS)
    calibration = tmp_path / "calibration"
    with pytest.raises(ValueError, match="no validation file"):
        require_validated(backend, topics, calibration)

    run_validate(backend, tmp_path)
    require_validated(backend, topics, calibration)

    backend.identity = "fake+2"
    with pytest.raises(ValueError, match="another model identity or prompt"):
        require_validated(backend, topics, calibration)

    backend.identity = "fake+1"
    stored = json.loads((calibration / "fake-judge.json").read_text("utf-8"))
    (calibration / "fake-judge.json").write_text(
        json.dumps({**stored, "passed": False}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="did not pass"):
        require_validated(backend, topics, calibration)


def test_a_changed_labeling_prompt_changes_the_prompt_sha():
    topics = load_topics(FIXTURE_TOPICS)
    changed = {
        **topics,
        "ta_mini": topics["ta_mini"].model_copy(update={"research_question": "Another question?"}),
    }

    assert prompt_sha(topics) == prompt_sha(load_topics(FIXTURE_TOPICS))
    assert prompt_sha(topics) != prompt_sha(changed)


def test_the_answer_schema_needs_exactly_the_topics_check_ids():
    schema = response_model(load_topic("ta_mini", FIXTURE_TOPICS))
    row = {"answer": "yes", "reason": "r"}

    ok = schema.model_validate({"answers": [{"check": "c1", **row}, {"check": "c2", **row}]})
    assert len(ok.answers) == 2
    for answers in (
        [{"check": "c1", **row}],
        [{"check": "c1", **row}, {"check": "c1", **row}],
        [{"check": "c1", **row}, {"check": "c9", **row}],
    ):
        with pytest.raises(ValidationError):
            schema.model_validate({"answers": answers})
    with pytest.raises(ValidationError):
        schema.model_validate(
            {"answers": [{"check": "c1", "answer": "maybe", "reason": "r"}, {"check": "c2", **row}]}
        )


def write_live_run(run_dir: Path, papers: dict[str, list[dict[str, Any]]]) -> None:
    run_dir.mkdir(parents=True)
    snapshots = {}
    for topic_id, found in papers.items():
        frozen = json.loads((GOLD_DIR / topic_id / "search.json").read_text("utf-8"))
        snapshots[topic_id] = {**frozen, "papers": found}
    (run_dir / "search.json").write_text(json.dumps(snapshots), encoding="utf-8")


def new_paper(key: str, title: str) -> dict[str, Any]:
    return {"openalex_id": key, "title": title, "abstract": f"Abstract of {title}", "doi": None}


@pytest.fixture
def validated(tmp_path: Path) -> tuple[FakeBackend, Path]:
    backend = FakeBackend(gold_titles())
    run_validate(backend, tmp_path)
    return backend, tmp_path / "calibration"


def judge(backend: FakeBackend, run_dir: Path, data_root: Path, calibration: Path):
    return asyncio.run(
        judge_run(
            backend,
            run_dir,
            data_root,
            gold_dir=GOLD_DIR,
            topics_dir=FIXTURE_TOPICS,
            calibration_dir=calibration,
            size=3,
        )
    )


def test_a_gold_paper_reuses_its_label_and_a_new_paper_is_judged_once_then_cached(
    tmp_path: Path, validated: tuple[FakeBackend, Path]
):
    backend, calibration = validated
    backend.calls.clear()
    backend.by_title["Fresh paper"] = "include"
    run_dir, data_root = tmp_path / "run", tmp_path / "data"
    write_live_run(
        run_dir,
        {
            "ta_mini": [
                {"openalex_id": "WA1", "title": "Social Media Use and Everyday Identity Work"},
                new_paper("WX1", "Fresh paper"),
                {"openalex_id": "WA2D", "title": "study two on group chats!"},
            ],
            "tb_mini": [
                {"openalex_id": "WB4", "title": "t"},
                {"openalex_id": "WB2", "title": "t2"},
            ],
        },
    )

    judgments, fresh = judge(backend, run_dir, data_root, calibration)

    assert backend.calls == ["Fresh paper"]
    assert [(topic, paper["openalex_id"]) for topic, paper, _ in fresh] == [("ta_mini", "WX1")]
    assert judgments.totals == {
        "new_papers_judged": 1,
        "prompt_tokens": 10,
        "completion_tokens": 2,
    }
    stored = load_search_judgments(run_dir)
    assert stored is not None
    assert stored.topics["ta_mini"]["WX1"].decision == "include"
    assert stored.topics["ta_mini"]["WX1"].source == "judge"
    assert stored.topics["ta_mini"]["WA1"].source == "gold"
    assert stored.topics["ta_mini"]["WA2"].decision == "include"
    assert (run_dir / JUDGMENTS_FILE).is_file()

    again, _ = judge(backend, run_dir, data_root, calibration)
    assert backend.calls == ["Fresh paper"]
    assert again.totals == {"cache_hits": 1}


def test_a_new_paper_with_no_valid_answer_fails_the_run_instead_of_scoring_it_not_relevant(
    tmp_path: Path, validated: tuple[FakeBackend, Path]
):
    backend, calibration = validated
    backend.by_title["Broken"] = None
    run_dir = tmp_path / "run"
    write_live_run(
        run_dir,
        {
            "ta_mini": [new_paper("WX2", "Broken")],
            "tb_mini": [{"openalex_id": "WB1", "title": "t"}],
        },
    )

    with pytest.raises(ValueError, match="no valid answer for 'Broken'"):
        judge(backend, run_dir, tmp_path / "data", calibration)
    assert not (run_dir / JUDGMENTS_FILE).exists()


def test_a_run_is_not_judged_by_an_unvalidated_judge(tmp_path: Path):
    run_dir = tmp_path / "run"
    write_live_run(run_dir, {"ta_mini": [new_paper("WX3", "P")]})

    with pytest.raises(ValueError, match="no validation file"):
        judge(FakeBackend({}), run_dir, tmp_path / "data", tmp_path / "none")


def test_a_run_without_live_search_cannot_be_judged(
    tmp_path: Path, validated: tuple[FakeBackend, Path]
):
    backend, calibration = validated
    (tmp_path / "run").mkdir()

    with pytest.raises(ValueError, match="no live search.json"):
        judge(backend, tmp_path / "run", tmp_path / "data", calibration)


def test_the_spot_check_table_lists_new_papers_with_their_non_yes_reasons(
    tmp_path: Path, validated: tuple[FakeBackend, Path]
):
    backend, calibration = validated
    backend.by_title["Off topic"] = "exclude"
    run_dir = tmp_path / "run"
    write_live_run(
        run_dir,
        {
            "ta_mini": [new_paper("WX4", "Off topic")],
            "tb_mini": [{"openalex_id": "WB1", "title": "t"}],
        },
    )

    judgments, fresh = judge(backend, run_dir, tmp_path / "data", calibration)
    table = render_spot_check(fresh, judgments)

    assert "newly judged 1, cache hits 0" in table
    assert "| ta_mini | exclude | Off topic | c1 no: c1 reason |" in table


def test_the_default_topics_are_the_three_gold_topics():
    assert sorted(load_topics(TOPICS_DIR)) == [
        "t1_social_media",
        "t2_llm_mas_eval",
        "t3_mobile_money",
    ]
    assert search_judge.DEFAULT_JUDGE == "gpt-oss-20b-ctx32k"
