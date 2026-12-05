"""Library behaviour of the repository on Postgres: run payloads, paper upsert, chunks."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from src.db.models import Chunk, Paper
from src.db.records import StoredChunk
from src.db.repository import NewChunk, PostgresRepository

pytestmark = pytest.mark.integration

DIMENSIONS = 384


def _unit_vector(position: int) -> list[float]:
    vector = [0.0] * DIMENSIONS
    vector[position] = 1.0
    return vector


def _paper(repository: PostgresRepository, **overrides) -> int:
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


def test_update_run_step_merges_payload_fields_into_the_result(repository: PostgresRepository):
    run_id = repository.create_run("Q", {}, {"profile": "test"})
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


def test_get_run_returns_none_for_an_unknown_id(repository: PostgresRepository):
    assert repository.get_run(uuid.uuid4()) is None


def test_upsert_stores_one_paper_for_a_repeated_openalex_id(repository: PostgresRepository):
    first = _paper(repository)
    second = _paper(repository)

    assert first == second


def test_upsert_merges_two_openalex_records_sharing_a_doi(
    repository: PostgresRepository, sessions: sessionmaker[Session]
):
    first = _paper(repository, openalex_id="W1", doi="10.1000/abc")
    second = _paper(repository, openalex_id="W2", doi="https://doi.org/10.1000/ABC")

    with sessions() as session:
        papers = session.scalars(select(Paper)).all()
    assert first == second
    assert [(paper.openalex_id, paper.doi) for paper in papers] == [("W1", "10.1000/abc")]


def test_upsert_fills_in_a_doi_that_appears_later(repository: PostgresRepository):
    paper_id = _paper(repository, doi=None)

    again = _paper(repository, doi="https://dx.doi.org/10.1000/ABC", venue="Nature")

    assert again == paper_id
    with_doi = _paper(repository, openalex_id="W9", doi="10.1000/abc")
    assert with_doi == paper_id


def test_replace_chunks_leaves_one_chunk_set_and_marks_the_paper_chunked(
    repository: PostgresRepository, sessions: sessionmaker[Session]
):
    paper_id = _paper(repository)
    old = [NewChunk(1, 0, "old", _unit_vector(0)), NewChunk(1, 1, "older", _unit_vector(1))]
    new = [NewChunk(1, 0, "page one", _unit_vector(2)), NewChunk(2, 1, "page two", _unit_vector(3))]

    repository.replace_chunks(paper_id, old, "model-a", "v1")
    repository.replace_chunks(paper_id, new, "model-b", "v1")

    with sessions() as session:
        chunks = session.scalars(select(Chunk).order_by(Chunk.ordinal)).all()
        paper = session.get(Paper, paper_id)
    assert [(c.page, c.ordinal, c.text, c.embedding_model) for c in chunks] == [
        (1, 0, "page one", "model-b"),
        (2, 1, "page two", "model-b"),
    ]
    assert paper.ingestion_status == "chunked"


def test_failed_chunk_replacement_keeps_the_previous_chunks(
    repository: PostgresRepository, sessions: sessionmaker[Session]
):
    paper_id = _paper(repository)
    repository.replace_chunks(paper_id, [NewChunk(1, 0, "kept", _unit_vector(0))], "m", "v1")
    duplicate_ordinals = [
        NewChunk(1, 0, "a", _unit_vector(1)),
        NewChunk(1, 0, "b", _unit_vector(2)),
    ]

    with pytest.raises(IntegrityError):
        repository.replace_chunks(paper_id, duplicate_ordinals, "m", "v1")

    with sessions() as session:
        texts = session.scalars(select(Chunk.text)).all()
    assert texts == ["kept"]


def test_list_chunks_and_rank_chunks_return_only_that_papers_chunks_in_order(
    repository: PostgresRepository,
):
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
    assert repository.rank_chunks(paper_id, _unit_vector(5), 2) == [
        StoredChunk(1, 1, "near"),
        StoredChunk(2, 2, "middle"),
    ]
    assert repository.rank_chunks(paper_id, _unit_vector(5), 10) == [
        StoredChunk(1, 1, "near"),
        StoredChunk(2, 2, "middle"),
        StoredChunk(1, 0, "far"),
    ]


def test_get_paper_returns_none_for_an_unknown_id(repository: PostgresRepository):
    paper_id = _paper(repository, pdf_url="https://x.invalid/a.pdf")

    assert repository.get_paper(paper_id).pdf_url == "https://x.invalid/a.pdf"
    assert repository.get_paper(paper_id + 1) is None


def test_set_paper_status_stores_the_error_and_rejects_unknown_statuses(
    repository: PostgresRepository,
):
    paper_id = _paper(repository)

    repository.set_paper_status(paper_id, "failed", "boom")
    assert (
        repository.get_paper(paper_id).ingestion_status,
        repository.get_paper(paper_id).last_error,
    ) == (
        "failed",
        "boom",
    )
    repository.set_paper_status(paper_id, "downloaded")
    assert repository.get_paper(paper_id).last_error is None
    with pytest.raises(IntegrityError):
        repository.set_paper_status(paper_id, "broken")


def test_is_chunked_needs_the_status_the_embedding_model_and_the_chunker_version(
    repository: PostgresRepository,
):
    paper_id = _paper(repository)
    assert not repository.is_chunked(paper_id, "m", "v1")

    repository.replace_chunks(paper_id, [NewChunk(1, 0, "t", _unit_vector(0))], "m", "v1")
    assert repository.is_chunked(paper_id, "m", "v1")
    assert not repository.is_chunked(paper_id, "other", "v1")
    assert not repository.is_chunked(paper_id, "m", "v2")

    repository.set_paper_status(paper_id, "failed", "boom")
    assert not repository.is_chunked(paper_id, "m", "v1")


def test_section_metadata_persists_and_exclude_roles_keeps_null_rows(
    repository: PostgresRepository,
):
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


def test_migration_0003_downgrade_and_upgrade_round_trip(
    database_url: str, sessions: sessionmaker[Session]
):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    alembic_cfg = Config(str(Path(__file__).parents[2] / "alembic.ini"))
    command.downgrade(alembic_cfg, "0002")
    try:
        with sessions() as session:
            columns_0002 = {col["name"] for col in inspect(session.bind).get_columns("chunks")}
        assert "section_title" not in columns_0002
        assert "section_role" not in columns_0002
    finally:
        command.upgrade(alembic_cfg, "head")

    with sessions() as session:
        columns_0003 = {col["name"] for col in inspect(session.bind).get_columns("chunks")}
    assert {"section_title", "section_role"} <= columns_0003


def _bridge_scenario(repository: PostgresRepository, *, chunk_second: bool) -> tuple[int, int, int]:
    """Two rows, one per identifier; screenings and extractions point at both."""
    from src.db.records import NewExtraction, NewScreening

    review_id = repository.get_run(repository.create_run("Q", {}, {})).review_id
    first = _paper(repository, openalex_id="W1", doi=None, year=2020, venue=None)
    second = _paper(repository, openalex_id="W2", doi="10.1000/x", year=None, venue="V")
    repository.add_screenings(review_id, [NewScreening(first, "include", "r", None, "m", "v1")])
    repository.add_screenings(review_id, [NewScreening(second, "include", "r", None, "m", "v1")])
    repository.add_extractions(
        first, [NewExtraction("method", "found", "a", None, None, None, "v2", "m", "p")]
    )
    if chunk_second:
        repository.replace_chunks(second, [NewChunk(1, 0, "text", _unit_vector(0))], "e", "v2")
    return review_id, first, second


def test_a_bridging_upsert_merges_two_rows_into_the_oldest_and_repoints_their_history(
    repository: PostgresRepository,
):
    review_id, first, second = _bridge_scenario(repository, chunk_second=False)

    merged = _paper(repository, openalex_id="W1", doi="https://doi.org/10.1000/X")

    assert merged == first
    assert repository.get_paper(second) is None
    paper = repository.get_paper(first)
    assert (paper.openalex_id, paper.doi, paper.year, paper.venue) == ("W1", "10.1000/x", 2020, "V")
    assert {row.paper_id for row in repository.list_latest_screenings(review_id)} == {first}
    assert [row.field for row in repository.list_latest_extractions(first)] == ["method"]


def test_a_bridging_upsert_keeps_the_chunked_row_and_its_chunks(repository: PostgresRepository):
    review_id, first, second = _bridge_scenario(repository, chunk_second=True)

    merged = _paper(repository, openalex_id="W1", doi="10.1000/x")

    assert merged == second
    assert repository.get_paper(first) is None
    assert repository.get_paper(second).ingestion_status == "chunked"
    assert repository.get_paper(second).year == 2020
    assert len(repository.list_chunks(second)) == 1
    assert {row.paper_id for row in repository.list_latest_screenings(review_id)} == {second}
