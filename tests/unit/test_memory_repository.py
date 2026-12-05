"""The in-memory repository keeps the behaviour of `PostgresRepository` that the unit tests use."""

import uuid

import pytest

from src.db.memory_repository import InMemoryRepository
from src.db.records import NewChunk, StoredChunk

DIMENSIONS = 384


def _unit_vector(position: int) -> list[float]:
    vector = [0.0] * DIMENSIONS
    vector[position] = 1.0
    return vector


def _paper(repository: InMemoryRepository, **overrides) -> int:
    fields = {
        "openalex_id": "W1",
        "doi": "https://doi.org/10.1000/ABC",
        "title": "A paper",
        "year": 2022,
        "authors": ["Ada Lovelace"],
        "venue": None,
        "pdf_url": None,
    } | overrides
    return repository.upsert_paper(**fields)


def test_run_lifecycle_merges_payloads_and_marks_unfinished_runs_interrupted():
    repository = InMemoryRepository()
    run_id = repository.create_run("Q", {"min_year": 2020}, {"profile": "test"})
    other_id = repository.create_run("Q2", {}, {})
    assert repository.get_run(run_id).status == "pending"

    repository.start_run(run_id)
    repository.update_run_step(run_id, "search", "Searching", {"raw_papers_count": 5})
    repository.update_run_step(run_id, "screening", "Screening", {"screening_results": {"a": 1}})
    run = repository.get_run(run_id)
    assert run.status == "running"
    assert (run.current_step, run.status_message) == ("screening", "Screening")
    assert run.result == {
        "provenance": {"profile": "test"},
        "raw_papers_count": 5,
        "screening_results": {"a": 1},
    }

    repository.mark_unfinished_interrupted()
    repository.finish_run(other_id, "completed", "done")
    assert repository.get_run(run_id).status == "interrupted"
    assert repository.get_run(other_id).status == "completed"
    assert repository.get_run(other_id).finished_at is not None
    assert repository.get_run(uuid.uuid4()) is None


def test_payloads_that_jsonb_would_reject_fail_here_too():
    repository = InMemoryRepository()
    run_id = repository.create_run("Q", {}, {})

    with pytest.raises(TypeError):
        repository.update_run_step(run_id, "search", "x", {"bad": object()})


def test_upsert_merges_by_openalex_id_or_doi_and_the_first_openalex_id_wins():
    repository = InMemoryRepository()

    first = _paper(repository, openalex_id="W1", doi="10.1000/abc")
    same_id = _paper(repository, openalex_id="W1")
    same_doi = _paper(repository, openalex_id="W2", doi="https://doi.org/10.1000/ABC")
    other = _paper(repository, openalex_id="W3", doi=None)

    assert first == same_id == same_doi
    assert other != first
    assert repository.get_paper(first).openalex_id == "W1"
    assert repository.get_paper(first).doi == "10.1000/abc"


def test_upsert_fills_in_a_doi_and_other_fields_that_appear_later():
    repository = InMemoryRepository()
    paper_id = _paper(repository, doi=None, year=None)

    _paper(repository, doi="https://dx.doi.org/10.1000/ABC", year=2021, venue="Nature")

    paper = repository.get_paper(paper_id)
    assert (paper.doi, paper.year, paper.venue) == ("10.1000/abc", 2021, "Nature")


def test_replace_chunks_replaces_the_set_and_marks_the_paper_chunked():
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    old = [NewChunk(1, 0, "old", _unit_vector(0)), NewChunk(1, 1, "older", _unit_vector(1))]
    new = [NewChunk(1, 0, "page one", _unit_vector(2))]

    repository.replace_chunks(paper_id, old, "model-a", "v1")
    repository.replace_chunks(paper_id, new, "model-b", "v1")

    assert repository.get_paper(paper_id).ingestion_status == "chunked"
    assert repository.list_chunks(paper_id) == [StoredChunk(1, 0, "page one")]


def test_is_chunked_needs_the_status_the_embedding_model_and_the_chunker_version():
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    assert not repository.is_chunked(paper_id, "m", "v1")

    repository.replace_chunks(paper_id, [NewChunk(1, 0, "t", _unit_vector(0))], "m", "v1")
    assert repository.is_chunked(paper_id, "m", "v1")
    assert not repository.is_chunked(paper_id, "other", "v1")
    assert not repository.is_chunked(paper_id, "m", "v2")

    repository.set_paper_status(paper_id, "failed", "boom")
    assert not repository.is_chunked(paper_id, "m", "v1")


def test_set_paper_status_stores_the_error_and_rejects_unknown_statuses():
    repository = InMemoryRepository()
    paper_id = _paper(repository)

    repository.set_paper_status(paper_id, "failed", "boom")
    assert repository.get_paper(paper_id).last_error == "boom"
    repository.set_paper_status(paper_id, "downloaded")
    assert repository.get_paper(paper_id).last_error is None
    with pytest.raises(ValueError, match="Unknown ingestion status 'broken'"):
        repository.set_paper_status(paper_id, "broken")


def test_list_chunks_and_rank_chunks_return_only_that_papers_chunks_in_order():
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    other_id = _paper(repository, openalex_id="W2", doi=None)
    repository.replace_chunks(
        paper_id,
        [
            NewChunk(2, 2, "middle", [0.5 if i in (5, 0) else 0.0 for i in range(DIMENSIONS)]),
            NewChunk(1, 0, "far", _unit_vector(0)),
            NewChunk(1, 1, "near", _unit_vector(5)),
        ],
        "m",
        "v1",
    )
    repository.replace_chunks(other_id, [NewChunk(1, 0, "other", _unit_vector(5))], "m", "v1")

    assert repository.list_chunks(paper_id) == [
        StoredChunk(1, 0, "far"),
        StoredChunk(1, 1, "near"),
        StoredChunk(2, 2, "middle"),
    ]
    assert repository.list_chunks(999) == []
    assert repository.rank_chunks(paper_id, _unit_vector(5), 2) == [
        StoredChunk(1, 1, "near"),
        StoredChunk(2, 2, "middle"),
    ]
    assert repository.rank_chunks(paper_id, _unit_vector(5), 10) == [
        StoredChunk(1, 1, "near"),
        StoredChunk(2, 2, "middle"),
        StoredChunk(1, 0, "far"),
    ]
    assert repository.rank_chunks(999, _unit_vector(5), 5) == []


def test_section_metadata_round_trips_and_exclude_roles_keeps_null_roles():
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    repository.replace_chunks(
        paper_id,
        [
            NewChunk(1, 0, "null role", _unit_vector(5), section_title=None, section_role=None),
            NewChunk(
                2,
                1,
                "refs chunk",
                _unit_vector(5),
                section_title="References",
                section_role="references",
            ),
            NewChunk(
                3, 2, "body chunk", _unit_vector(5), section_title="Methods", section_role="body"
            ),
        ],
        "m",
        "v2",
    )

    listed = repository.list_chunks(paper_id)
    assert [(c.text, c.section_title, c.section_role) for c in listed] == [
        ("null role", None, None),
        ("refs chunk", "References", "references"),
        ("body chunk", "Methods", "body"),
    ]
    filtered = repository.rank_chunks(paper_id, _unit_vector(5), 5, exclude_roles=("references",))
    assert [(c.text, c.section_role) for c in filtered] == [
        ("null role", None),
        ("body chunk", "body"),
    ]


def _bridge_scenario(repository: InMemoryRepository, *, chunk_second: bool) -> tuple[int, int]:
    """Two rows, one per identifier; screenings and extractions point at both."""
    from src.db.records import NewExtraction, NewScreening

    repository.create_run("Q", {}, {})
    first = _paper(repository, openalex_id="W1", doi=None, year=2020, venue=None)
    second = _paper(repository, openalex_id="W2", doi="10.1000/x", year=None, venue="V")
    repository.add_screenings(1, [NewScreening(first, "include", "r", None, "m", "v1")])
    repository.add_screenings(1, [NewScreening(second, "include", "r", None, "m", "v1")])
    repository.add_extractions(
        first, [NewExtraction("method", "found", "a", None, None, None, "v2", "m", "p")]
    )
    if chunk_second:
        repository.replace_chunks(second, [NewChunk(1, 0, "text", _unit_vector(0))], "e", "v2")
    return first, second


def test_a_bridging_upsert_merges_two_rows_into_the_oldest_and_repoints_their_history():
    repository = InMemoryRepository()
    first, second = _bridge_scenario(repository, chunk_second=False)

    merged = _paper(repository, openalex_id="W1", doi="https://doi.org/10.1000/X")

    assert merged == first
    assert repository.get_paper(second) is None
    paper = repository.get_paper(first)
    assert (paper.openalex_id, paper.doi, paper.year, paper.venue) == ("W1", "10.1000/x", 2020, "V")
    assert {row.paper_id for row in repository.list_latest_screenings(1)} == {first}
    assert [row.field for row in repository.list_latest_extractions(first)] == ["method"]
    # An id freed by the merge is never handed out again
    assert _paper(repository, openalex_id="W3", doi=None) not in {first, second}


def test_a_bridging_upsert_keeps_the_chunked_row_and_its_chunks():
    repository = InMemoryRepository()
    first, second = _bridge_scenario(repository, chunk_second=True)

    merged = _paper(repository, openalex_id="W1", doi="10.1000/x")

    assert merged == second
    assert repository.get_paper(first) is None
    assert repository.get_paper(second).ingestion_status == "chunked"
    assert repository.get_paper(second).year == 2020
    assert len(repository.list_chunks(second)) == 1
    assert {row.paper_id for row in repository.list_latest_screenings(1)} == {second}
