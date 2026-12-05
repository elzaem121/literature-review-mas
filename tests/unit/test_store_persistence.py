"""Screenings and extractions on the memory repository, and the nodes that write them."""

import asyncio

import pytest

from src.db.memory_repository import InMemoryRepository
from src.db.records import NewExtraction, NewScreening
from src.db.repository import get_repository
from src.graph.nodes import build_new_extractions, screening_node, store_node
from src.llm.settings import get_settings
from tests.unit.test_screening_node import _state

PROVENANCE = {"chunker_version": "v2", "model": "m", "prompt_version": "v2-full"}


def _paper(repository: InMemoryRepository, openalex_id: str = "W1", doi: str | None = "10.1/a"):
    return repository.upsert_paper(
        openalex_id=openalex_id,
        doi=doi,
        title="T",
        year=2022,
        authors=[],
        venue=None,
        pdf_url=None,
    )


def _screening(paper_id: int, decision: str = "include") -> NewScreening:
    return NewScreening(paper_id, decision, "because", None, "model", "v1")


def _extraction(field: str = "method", status: str = "found", value: str | None = "x"):
    return NewExtraction(field, status, value, None, None, None, "v2", "m", "v2-full")


def _entry(mode: str = "full", **overrides) -> dict:
    found = {"status": "found", "value": "interviews", "block_id": "B1", "quote": "We asked."}
    absent = {"status": "not_found", "value": None, "block_id": None, "quote": None}
    extraction = {
        "paper_type": "empirical study",
        "method": found,
        "dataset": absent,
        "task": found,
        "main_findings": found,
        "limitations": absent,
    }
    evidence = {
        "method": {"block_id": "B1", "quote": "We asked.", "page": 3, "ordinal": 7},
        "dataset": None,
        "task": None,  # found, but the quote did not verify
        "main_findings": {"block_id": "B2", "quote": "It works.", "page": 4, "ordinal": 9},
        "limitations": None,
    }
    return {
        "paper_id": 1,
        "context_mode": mode,
        "rag_extraction": extraction,
        "evidence": evidence,
        **PROVENANCE,
    } | overrides


def test_screenings_are_append_only_and_the_latest_row_is_current():
    repository = InMemoryRepository()
    review_id = 1
    repository.create_run("Q", {}, {})
    paper_id = _paper(repository)

    repository.add_screenings(review_id, [_screening(paper_id, "exclude")])
    repository.add_screenings(review_id, [_screening(paper_id, "include")])

    assert len(repository._screenings) == 2
    latest = repository.list_latest_screenings(review_id)
    assert [(row.paper_id, row.decision) for row in latest] == [(paper_id, "include")]


def test_screenings_need_an_existing_review_and_a_known_decision():
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    with pytest.raises(ValueError, match="Review 9 does not exist"):
        repository.add_screenings(9, [_screening(paper_id)])
    repository.create_run("Q", {}, {})
    with pytest.raises(ValueError, match="Unknown screening decision"):
        repository.add_screenings(1, [_screening(paper_id, "maybe")])


def test_screening_rows_of_another_user_are_invisible():
    repository = InMemoryRepository()
    repository.create_run("Q", {}, {})
    paper_id = _paper(repository)
    repository.add_screenings(1, [_screening(paper_id)])
    repository._screenings[0].user_id = 2

    assert repository.list_latest_screenings(1) == []
    assert repository.list_screened_paper_keys(1) == (set(), set())


def test_screened_paper_keys_hold_openalex_ids_and_dois_but_not_failed_papers():
    repository = InMemoryRepository()
    repository.create_run("Q", {}, {})
    kept = _paper(repository, "W1", "https://doi.org/10.1/A")
    failed = _paper(repository, "W2", "10.1/b")
    repository.add_screenings(1, [_screening(kept, "uncertain"), _screening(failed, "failed")])

    assert repository.list_screened_paper_keys(1) == ({"W1"}, {"10.1/a"})


def test_extractions_are_append_only_and_the_latest_row_per_field_is_current():
    repository = InMemoryRepository()
    paper_id = _paper(repository)

    repository.add_extractions(paper_id, [_extraction("method", value="old"), _extraction("task")])
    repository.add_extractions(paper_id, [_extraction("method", value="new")])

    assert len(repository._extractions) == 3
    latest = {row.field: row.value for row in repository.list_latest_extractions(paper_id)}
    assert latest == {"method": "new", "task": "x"}


def test_extractions_reject_review_dependent_fields_and_unknown_statuses():
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    with pytest.raises(ValueError, match="Unknown extraction field"):
        repository.add_extractions(paper_id, [_extraction("relevance_to_research_question")])
    with pytest.raises(ValueError, match="Unknown extraction status"):
        repository.add_extractions(paper_id, [_extraction(status="not_found")])


def test_not_found_is_not_reported_when_the_whole_body_was_read():
    rows = {row.field: row for row in build_new_extractions(_entry("full"))}

    assert rows["dataset"].status == "not_reported"
    assert rows["limitations"].status == "not_reported"
    assert rows["method"].status == "found"


def test_not_found_is_missing_when_only_retrieved_fields_were_read():
    rows = {row.field: row for row in build_new_extractions(_entry("fields"))}

    assert rows["dataset"].status == "missing"
    assert rows["limitations"].status == "missing"


def test_the_six_review_independent_fields_are_stored_with_evidence_pointers():
    rows = {row.field: row for row in build_new_extractions(_entry())}

    assert set(rows) == {"paper_type", "method", "dataset", "task", "main_findings", "limitations"}
    assert rows["paper_type"].value == "empirical study"
    assert (rows["method"].evidence_quote, rows["method"].evidence_page) == ("We asked.", 3)
    assert rows["method"].evidence_ordinal == 7
    assert rows["task"].value == "interviews"  # found but unverified: value kept, no pointer
    assert rows["task"].evidence_quote is None
    assert rows["dataset"].value is None
    assert {(r.chunker_version, r.model, r.prompt_version) for r in rows.values()} == {
        ("v2", "m", "v2-full")
    }


def test_an_empty_paper_type_is_not_reported_or_missing_by_mode():
    full = build_new_extractions(
        _entry("full", rag_extraction=_entry()["rag_extraction"] | {"paper_type": " "})
    )
    fields = build_new_extractions(
        _entry("fields", rag_extraction=_entry()["rag_extraction"] | {"paper_type": ""})
    )

    assert (full[0].field, full[0].status, full[0].value) == ("paper_type", "not_reported", None)
    assert fields[0].status == "missing"


def test_store_node_persists_extractions_and_completes_the_run():
    repository = get_repository()
    paper_id = _paper(repository)
    entry = _entry(paper_id=paper_id)

    result = asyncio.run(
        store_node(
            {"extracted_papers": [entry], "status_message": "Done.", "loop1_shortfall": None}
        )
    )

    assert result == {"current_step": "completed", "status_message": "Done."}
    assert {row.field for row in repository.list_latest_extractions(paper_id)} == {
        "paper_type",
        "method",
        "dataset",
        "task",
        "main_findings",
        "limitations",
    }


def test_store_node_skips_entries_without_a_paper_id_and_appends_the_shortfall():
    result = asyncio.run(
        store_node(
            {
                "extracted_papers": [_entry(paper_id=None)],
                "status_message": "Done.",
                "loop1_shortfall": "Only 3 of 10 papers found.",
            }
        )
    )

    assert result["status_message"] == "Done. Only 3 of 10 papers found."
    assert get_repository()._extractions == []


def test_screening_node_stores_every_bucket_with_the_models_and_prompt_version():
    repository = get_repository()
    repository.create_run("Q", {}, {})

    asyncio.run(screening_node(_state() | {"review_id": 1}))

    rows = repository._screenings
    assert sorted(row.decision for row in rows) == [
        "exclude",
        "failed",
        "include",
        "include",
        "uncertain",
    ]
    failed = [row for row in rows if row.decision == "failed"]
    assert "Simulated LLM API error" in failed[0].reason
    assert failed[0].criterion_checks is None
    assert {row.model for row in rows} == {get_settings().screening_model}
    assert {row.prompt_version for row in rows} == {"v1"}


def test_screening_node_stores_nothing_without_a_review_id():
    asyncio.run(screening_node(_state()))

    assert get_repository()._screenings == []
    assert get_repository()._papers == {}
