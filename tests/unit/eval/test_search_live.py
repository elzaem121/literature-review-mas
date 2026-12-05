from pathlib import Path

import pytest

from eval.harness.search_live import (
    SearchJudgment,
    SearchJudgments,
    gold_index,
    new_papers,
    paper_key,
    resolve_topic,
)
from eval.harness.topics import paper_input_text

GOLD_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "eval" / "gold"


def judged(**decisions: str) -> SearchJudgments:
    return SearchJudgments(
        topics={
            "ta_mini": {
                key: SearchJudgment(decision=decision, source="judge")  # type: ignore[arg-type]
                for key, decision in decisions.items()
            }
        }
    )


def test_the_paper_key_is_the_openalex_id_then_the_doi_then_the_title():
    assert paper_key({"openalex_id": "W1", "doi": "https://doi.org/10.1/x", "title": "T"}) == "W1"
    assert paper_key({"doi": "https://doi.org/10.1/X", "title": "T"}) == "10.1/x"
    assert paper_key({"title": "A Title, Again!"}) == "atitleagain"


def test_a_gold_paper_matches_by_alias_doi_or_title_and_a_new_one_does_not():
    index = gold_index(GOLD_DIR, "ta_mini")

    assert index.match({"openalex_id": "WA2D"}) == "WA2"
    assert index.match({"doi": "https://DOI.org/10.1000/WA1"}) == "WA1"
    assert index.match({"title": "Study Two on Group Chats!"}) == "WA2"
    assert index.match({"openalex_id": "WX9", "title": "Unlabeled fourth result"}) is None


def test_new_papers_lists_each_unknown_top_paper_once():
    index = gold_index(GOLD_DIR, "ta_mini")
    papers = [
        {"openalex_id": "WA1"},
        {"openalex_id": "WX9", "title": "New"},
        {"openalex_id": "WX9", "title": "New"},
        {"openalex_id": "WX8", "title": "Beyond the top"},
    ]

    assert [p["openalex_id"] for p in new_papers(papers, index, size=3)] == ["WX9"]


def test_a_second_copy_of_a_new_study_is_not_relevant_by_versioned_doi_or_by_title():
    index = gold_index(GOLD_DIR, "ta_mini")
    papers = [
        {
            "openalex_id": "WX1",
            "title": "Preprint study",
            "doi": "https://doi.org/10.31219/osf.io/ab_v1",
        },
        {
            "openalex_id": "WX2",
            "title": "Another title",
            "doi": "https://doi.org/10.31219/osf.io/ab_v2",
        },
        {"openalex_id": "WX3", "title": "Preprint Study!", "doi": None},
        {"openalex_id": "WX4", "title": "Distinct", "doi": None},
    ]

    results = resolve_topic(
        "ta_mini",
        papers,
        index,
        judged(WX1="include", WX2="include", WX3="include", WX4="exclude"),
        4,
    )

    assert [(r.relevant, r.duplicate) for r in results] == [
        (True, False),
        (False, True),
        (False, True),
        (False, False),
    ]


def test_a_gold_study_seen_again_through_a_new_id_is_a_duplicate_and_a_gold_label_wins():
    index = gold_index(GOLD_DIR, "ta_mini")
    papers = [
        {"openalex_id": "WA1"},
        {
            "openalex_id": "WX7",
            "title": "Social Media Use and Everyday Identity Work Among Teenagers",
        },
    ]

    results = resolve_topic("ta_mini", papers, index, None, 2)

    assert [(r.source, r.decision, r.relevant) for r in results] == [
        ("gold", "include", True),
        ("gold", "include", False),
    ]


def test_an_unjudged_new_paper_is_an_error():
    index = gold_index(GOLD_DIR, "ta_mini")

    with pytest.raises(ValueError, match="'Mystery' is not in the gold pool and has no search"):
        resolve_topic("ta_mini", [{"openalex_id": "WX5", "title": "Mystery"}], index, None, 1)


def test_the_judge_sees_the_title_and_abstract_the_labeler_saw():
    assert paper_input_text("T", "A") == "Title: T\n\nAbstract: A\n"
