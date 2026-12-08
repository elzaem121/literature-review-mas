"""Prompt v2 screening: per-criterion checks, the derived decision and the prompt wording."""

import asyncio
import itertools

import pytest

from src.graph.nodes import screening_node
from src.llm.prompts import screening as prompts
from src.llm.settings import get_settings
from src.pipeline.screening.screening_schemas import (
    ExclusionCheck,
    InclusionCheck,
    ScreeningDecision,
    derive_screening_decision,
)
from tests.unit.test_screening_node import _state


def _inc(*statuses: str) -> list[InclusionCheck]:
    return [
        InclusionCheck(criterion_id=f"I{n}", status=status, evidence="e")
        for n, status in enumerate(statuses, start=1)
    ]


def _exc(*statuses: str) -> list[ExclusionCheck]:
    return [
        ExclusionCheck(criterion_id=f"E{n}", status=status, evidence="e")
        for n, status in enumerate(statuses, start=1)
    ]


def _derive(inclusion, exclusion, expected_inc=None, expected_exc=None) -> ScreeningDecision:
    return derive_screening_decision(
        inclusion,
        exclusion,
        expected_inclusions=len(inclusion) if expected_inc is None else expected_inc,
        expected_exclusions=len(exclusion) if expected_exc is None else expected_exc,
    )


@pytest.mark.parametrize(
    ("inclusion", "exclusion", "expected"),
    [
        (("met", "met"), ("not_triggered", "not_triggered"), "include"),
        (("met", "unclear"), ("not_triggered", "not_triggered"), "uncertain"),
        (("met", "met"), ("not_triggered", "unclear"), "uncertain"),
        (("met", "not_met"), ("not_triggered", "not_triggered"), "exclude"),
        (("met", "met"), ("not_triggered", "triggered"), "exclude"),
        (("unclear", "not_met"), ("unclear", "unclear"), "exclude"),
        (("unclear", "unclear"), ("triggered", "unclear"), "exclude"),
    ],
)
def test_the_decision_follows_the_checks(inclusion, exclusion, expected):
    assert _derive(_inc(*inclusion), _exc(*exclusion)).value == expected


def test_every_combination_of_two_and_two_checks_follows_the_rule():
    for inc, exc in itertools.product(
        itertools.product(("met", "not_met", "unclear"), repeat=2),
        itertools.product(("triggered", "not_triggered", "unclear"), repeat=2),
    ):
        decision = _derive(_inc(*inc), _exc(*exc))
        if "not_met" in inc or "triggered" in exc:
            assert decision is ScreeningDecision.EXCLUDE
        elif set(inc) == {"met"} and set(exc) == {"not_triggered"}:
            assert decision is ScreeningDecision.INCLUDE
        else:
            assert decision is ScreeningDecision.UNCERTAIN


def test_a_skipped_criterion_counts_as_unclear_and_never_includes():
    decision = _derive(_inc("met"), _exc("not_triggered"), expected_inc=2, expected_exc=1)

    assert decision is ScreeningDecision.UNCERTAIN


def test_a_skipped_criterion_does_not_hide_an_explicit_exclusion():
    decision = _derive(_inc("met"), _exc("triggered"), expected_inc=2, expected_exc=2)

    assert decision is ScreeningDecision.EXCLUDE


def test_ids_are_matched_ignoring_case_and_unknown_ids_are_ignored():
    inclusion = [InclusionCheck(criterion_id=" i1 ", status="met", evidence="e")]
    extra = [InclusionCheck(criterion_id="I9", status="not_met", evidence="e")]

    decision = _derive(inclusion + extra, [], expected_inc=1, expected_exc=0)

    assert decision is ScreeningDecision.INCLUDE


def test_no_criteria_at_all_is_uncertain():
    assert _derive([], [], 0, 0) is ScreeningDecision.UNCERTAIN


def _with_evidence(check, evidence: str):
    return check.model_copy(update={"evidence": evidence})


@pytest.mark.parametrize(
    "evidence", ["", "  ", "not stated in title/abstract", "Not mentioned.", "no information"]
)
def test_not_met_without_contradicting_evidence_is_unclear_and_cannot_exclude(evidence):
    inclusion = [_with_evidence(c, evidence) for c in _inc("met", "not_met")]
    decision = _derive(inclusion, _exc("not_triggered"))

    assert decision is ScreeningDecision.UNCERTAIN


def test_triggered_without_contradicting_evidence_is_unclear_and_cannot_exclude():
    exclusion = [_with_evidence(c, "not stated in title/abstract") for c in _exc("triggered")]

    assert _derive(_inc("met"), exclusion) is ScreeningDecision.UNCERTAIN


def test_not_met_with_a_contradicting_statement_still_excludes():
    inclusion = [_with_evidence(c, "adult-only sample") for c in _inc("met", "not_met")]

    assert _derive(inclusion, _exc("not_triggered")) is ScreeningDecision.EXCLUDE


def test_met_and_not_triggered_are_unaffected_by_missing_evidence():
    inclusion = [_with_evidence(c, "") for c in _inc("met")]
    exclusion = [_with_evidence(c, "") for c in _exc("not_triggered")]

    assert _derive(inclusion, exclusion) is ScreeningDecision.INCLUDE


def test_the_node_turns_a_not_met_on_missing_information_into_uncertain(v2):
    from src.llm.fake import get_fake_answers, set_fake_answers
    from src.pipeline.screening.screening_schemas import PaperScreeningResponseV2

    answer = PaperScreeningResponseV2(
        inclusion_checks=_inc("met") + [_with_evidence(_inc("not_met")[0], "not stated")],
        exclusion_checks=[],
        reasoning="r",
        confidence_score=5,
        relevance_score=5,
    ).model_copy()
    answer.inclusion_checks[1].criterion_id = "I1"
    answer.inclusion_checks[0].criterion_id = "I2"
    set_fake_answers({**get_fake_answers(), PaperScreeningResponseV2: answer})
    state = _state()
    state["inclusion_criteria"] = ["first", "second"]
    state["exclusion_criteria"] = []

    result = asyncio.run(screening_node(state))["screening_results"]

    assert result["excluded_papers"] == []
    uncertain = result["uncertain_papers"][0]["screening"]
    assert uncertain["matched_inclusion_criteria"] == ["second"]


def test_the_user_prompt_numbers_the_criteria_from_a_list_or_a_bulleted_string():
    from_list = prompts.render_user_prompt(
        "RQ", ["a", "b"], ["x"], "T", None, [], None, None, "abs", version="v2"
    )
    from_string = prompts.render_user_prompt(
        "RQ", "- a\n- b", "- x", "T", None, [], None, None, "abs", version="v2"
    )

    assert from_list == from_string
    assert "I1. a\n        I2. b" not in from_list  # lines are joined without indentation
    assert "I1. a\nI2. b" in from_list
    assert "E1. x" in from_list


def test_v2_with_no_exclusion_criteria_keeps_the_placeholder():
    prompt = prompts.render_user_prompt(
        "RQ", ["a"], "None specified.", "T", None, [], None, None, "abs", version="v2"
    )

    assert "Exclusion criteria:\n        None specified." in prompt


def test_v1_renders_a_list_like_the_old_bulleted_string():
    assert prompts.render_user_prompt(
        "RQ", ["a", "b"], [], "T", None, [], None, None, "abs"
    ) == prompts.render_user_prompt(
        "RQ", "- a\n- b", "None specified.", "T", None, [], None, None, "abs"
    )


def test_the_v2_system_prompt_defines_not_met_as_a_contradiction_and_missing_as_unclear():
    system = prompts.render_system_prompt(None, "v2")

    assert "explicitly states something that contradicts the" in system
    assert 'is always "unclear",\n          never "not_met"' in system
    assert 'counts as\n          "not_triggered"' in system
    assert prompts.render_system_prompt(None) == prompts.SYSTEM_PROMPT


def test_the_v2_prompt_separates_the_status_vocabularies_and_restates_negations():
    system = prompts.render_system_prompt(None, "v2")

    assert 'inclusion_checks (I1, I2, ...): "met", "not_met" or "unclear"' in system
    assert 'exclusion_checks (E1, E2, ...): "triggered", "not_triggered" or "unclear"' in system
    assert "Restate such a criterion in positive form" in system
    assert 'is always "unclear",\n          never "not_met"' in system


def test_the_active_version_follows_the_settings(monkeypatch: pytest.MonkeyPatch):
    assert prompts.active_prompt_version() == "v1"
    monkeypatch.setenv("SCREENING_PROMPT_VERSION", "v2")
    get_settings.cache_clear()

    assert prompts.active_prompt_version() == "v2"


@pytest.fixture
def v2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCREENING_PROMPT_VERSION", "v2")
    get_settings.cache_clear()


def test_the_node_derives_the_four_buckets_from_checks_and_keeps_the_v1_shape(v2):
    result = asyncio.run(screening_node(_state()))["screening_results"]

    assert [p["paper"]["openalex_id"] for p in result["included_papers"]] == [
        "W9000000001",
        "W9000000005",
    ]
    assert [p["paper"]["openalex_id"] for p in result["excluded_papers"]] == ["W9000000002"]
    assert [p["paper"]["openalex_id"] for p in result["uncertain_papers"]] == ["W9000000003"]
    assert [p["paper"]["openalex_id"] for p in result["failed_papers"]] == ["W9000000004"]
    included = result["included_papers"][0]["screening"]
    assert included["matched_inclusion_criteria"] == ["Studies adolescents"]
    assert included["matched_exclusion_criteria"] == []
    assert included["inclusion_checks"][0]["status"] == "met"
    excluded = result["excluded_papers"][0]["screening"]
    assert excluded["matched_exclusion_criteria"] == ["Marketing studies"]


def test_v1_results_carry_no_checks():
    result = asyncio.run(screening_node(_state()))["screening_results"]

    assert result["included_papers"][0]["screening"]["inclusion_checks"] is None


def test_the_stored_screening_row_has_the_checks_and_the_v2_version(v2):
    from src.db.repository import get_repository

    repository = get_repository()
    review_id = 1
    repository.create_run("Q", {}, {})
    asyncio.run(screening_node({**_state(), "review_id": review_id}))

    rows = repository.list_latest_screenings(review_id)

    assert {row.prompt_version for row in rows} == {"v2"}
    by_decision = {row.decision: row for row in rows}
    assert by_decision["include"].criterion_checks["inclusion"][0]["criterion_id"] == "I1"
    assert by_decision["failed"].criterion_checks is None


def test_reasoning_effort_is_sent_as_set(monkeypatch: pytest.MonkeyPatch):
    from src.pipeline.screening.screening_agent import AcademicScreeningAgent

    assert AcademicScreeningAgent._llm_kwargs() == {"reasoning_effort": "none"}
    monkeypatch.setenv("SCREENING_REASONING_EFFORT", "low")
    get_settings.cache_clear()

    assert AcademicScreeningAgent._llm_kwargs() == {"reasoning_effort": "low"}
