"""Migration 0004 and the `screenings` and `extractions` tables on Postgres."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from src.db.models import Extraction, Screening
from src.db.records import NewExtraction, NewScreening
from src.db.repository import PostgresRepository

pytestmark = pytest.mark.integration

ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"


def _paper(repository: PostgresRepository, openalex_id: str = "W1", doi: str | None = "10.1/a"):
    return repository.upsert_paper(
        openalex_id=openalex_id,
        doi=doi,
        title="T",
        year=2022,
        authors=[],
        venue=None,
        pdf_url=None,
    )


def _review(repository: PostgresRepository) -> int:
    run_id = repository.create_run("Q", {}, {})
    return repository.get_run(run_id).review_id


def _screening(paper_id: int, decision: str = "include", checks=None) -> NewScreening:
    return NewScreening(paper_id, decision, "because", checks, "model", "v1")


def _extraction(field: str = "method", status: str = "found", value: str | None = "x"):
    return NewExtraction(field, status, value, "quote", 3, 7, "v2", "m", "v2-full")


def test_migration_0004_downgrade_and_upgrade_round_trip(
    database_url: str, sessions: sessionmaker[Session]
):
    config = Config(str(ALEMBIC_INI))
    command.downgrade(config, "0003")
    try:
        with sessions() as session:
            tables = set(inspect(session.bind).get_table_names())
        assert not {"screenings", "extractions"} & tables
    finally:
        command.upgrade(config, "head")

    with sessions() as session:
        inspector = inspect(session.bind)
        assert {"screenings", "extractions"} <= set(inspector.get_table_names())
        indexes = {
            index["name"]
            for table in ("screenings", "extractions")
            for index in inspector.get_indexes(table)
        }
    assert {"ix_screenings_review_paper_latest", "ix_extractions_paper_field_latest"} <= indexes


def test_screenings_are_appended_and_the_latest_row_wins_even_in_one_transaction(
    repository: PostgresRepository, sessions: sessionmaker[Session]
):
    review_id = _review(repository)
    paper_id = _paper(repository)

    # One transaction: both rows share `created_at`, so the id breaks the tie
    repository.add_screenings(
        review_id, [_screening(paper_id, "exclude"), _screening(paper_id, "uncertain")]
    )
    repository.add_screenings(review_id, [_screening(paper_id, "include", {"inclusion": ["a"]})])

    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Screening)) == 3
    latest = repository.list_latest_screenings(review_id)
    assert [(row.paper_id, row.decision, row.criterion_checks) for row in latest] == [
        (paper_id, "include", {"inclusion": ["a"]})
    ]


def test_screenings_belong_to_the_reviews_user_and_other_users_rows_are_invisible(
    repository: PostgresRepository, sessions: sessionmaker[Session]
):
    review_id = _review(repository)
    paper_id = _paper(repository)
    other_paper_id = _paper(repository, "W2", "10.1/b")
    repository.add_screenings(review_id, [_screening(paper_id)])
    with sessions() as session:
        local_user_id = session.scalar(select(Screening.user_id))
    with sessions.begin() as session:
        other_user_id = session.execute(
            text("INSERT INTO users (email) VALUES ('other@localhost') RETURNING id")
        ).scalar_one()
        session.add(
            Screening(
                user_id=other_user_id,
                review_id=review_id,
                paper_id=other_paper_id,
                decision="include",
                reason="not yours",
                model="m",
                prompt_version="v1",
            )
        )
    assert local_user_id != other_user_id

    assert [row.paper_id for row in repository.list_latest_screenings(review_id)] == [paper_id]
    assert repository.list_screened_paper_keys(review_id) == ({"W1"}, {"10.1/a"})


def test_screened_paper_keys_skip_failed_papers(repository: PostgresRepository):
    review_id = _review(repository)
    kept = _paper(repository, "W1", "10.1/a")
    failed = _paper(repository, "W2", "10.1/b")
    repository.add_screenings(
        review_id, [_screening(kept, "uncertain"), _screening(failed, "failed")]
    )

    assert repository.list_screened_paper_keys(review_id) == ({"W1"}, {"10.1/a"})


def test_adding_screenings_for_a_missing_review_fails_clearly(repository: PostgresRepository):
    paper_id = _paper(repository)
    with pytest.raises(ValueError, match="Review 999 does not exist"):
        repository.add_screenings(999, [_screening(paper_id)])


def test_extractions_are_appended_and_the_latest_row_per_field_is_current(
    repository: PostgresRepository, sessions: sessionmaker[Session]
):
    paper_id = _paper(repository)

    repository.add_extractions(
        paper_id, [_extraction("method", value="old"), _extraction("task", value="t")]
    )
    repository.add_extractions(paper_id, [_extraction("method", value="new")])

    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Extraction)) == 3
    latest = {row.field: row for row in repository.list_latest_extractions(paper_id)}
    assert {field: row.value for field, row in latest.items()} == {"method": "new", "task": "t"}
    assert (latest["method"].evidence_quote, latest["method"].evidence_page) == ("quote", 3)
    assert latest["method"].evidence_ordinal == 7


def test_extraction_checks_reject_unknown_fields_and_statuses(repository: PostgresRepository):
    paper_id = _paper(repository)
    with pytest.raises(IntegrityError):
        repository.add_extractions(paper_id, [_extraction("confidence")])
    with pytest.raises(IntegrityError):
        repository.add_extractions(paper_id, [_extraction(status="not_found")])


def test_screening_check_rejects_an_unknown_decision(repository: PostgresRepository):
    review_id = _review(repository)
    paper_id = _paper(repository)
    with pytest.raises(IntegrityError):
        repository.add_screenings(review_id, [_screening(paper_id, "maybe")])
