"""Unit tests for the context builder (`src/pipeline/retrieval/context.py`) and v1 rendering."""

import json
from pathlib import Path

from src.db.memory_repository import InMemoryRepository
from src.db.records import NewChunk
from src.llm.prompts.extraction import ContextBlock, build_messages
from src.pipeline.retrieval import context as context_module
from src.pipeline.retrieval.context import RETRIEVAL_TOP_K, build_context
from src.pipeline.retrieval.queries import FIELD_ORDER

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
DIMENSIONS = 384


def _unit_vector(position: int) -> list[float]:
    vector = [0.0] * DIMENSIONS
    vector[position] = 1.0
    return vector


def _paper(repository: InMemoryRepository) -> int:
    return repository.upsert_paper(
        openalex_id="W1",
        doi=None,
        title="Study",
        year=2023,
        authors=[],
        venue=None,
        pdf_url=None,
    )


def test_build_context_orders_sections_assigns_sequential_ids_and_keeps_cross_field_duplicates(
    monkeypatch,
):
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    chunks = [
        NewChunk(1, 0, "shared chunk", _unit_vector(0)),
        NewChunk(1, 1, "second chunk", _unit_vector(1)),
        NewChunk(2, 2, "third chunk", _unit_vector(2)),
    ]
    repository.replace_chunks(paper_id, chunks, "m", "v1")
    monkeypatch.setattr(context_module, "embed_texts", lambda texts: [_unit_vector(0)])

    built = build_context(repository, paper_id)

    assert built.mode == "fields"
    assert built.prompt_version == "v2"
    assert [b["block_id"] for b in built.blocks] == [f"B{i}" for i in range(1, 16)]
    assert [b["section"] for b in built.blocks] == [
        field for field in FIELD_ORDER for _ in range(3)
    ]
    for field in FIELD_ORDER:
        section_blocks = [b for b in built.blocks if b["section"] == field]
        assert [(b["rank"], b["page"], b["ordinal"], b["text"]) for b in section_blocks] == [
            (1, 1, 0, "shared chunk"),
            (2, 1, 1, "second chunk"),
            (3, 2, 2, "third chunk"),
        ]
        assert [(c.page, c.ordinal, c.text) for c in built.ranking[field]] == [
            (1, 0, "shared chunk"),
            (1, 1, "second chunk"),
            (2, 2, "third chunk"),
        ]


def test_build_context_drops_duplicate_text_within_a_field_and_counts_rank_after_drop(monkeypatch):
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    chunks = [
        NewChunk(1, 0, "dup text", _unit_vector(0)),
        NewChunk(2, 1, "dup text", _unit_vector(0)),
        NewChunk(2, 2, "other text", _unit_vector(1)),
    ]
    repository.replace_chunks(paper_id, chunks, "m", "v1")
    monkeypatch.setattr(context_module, "embed_texts", lambda texts: [_unit_vector(0)])

    built = build_context(repository, paper_id)

    method_blocks = [b for b in built.blocks if b["section"] == "method"]
    assert [(b["rank"], b["page"], b["ordinal"], b["text"]) for b in method_blocks] == [
        (1, 1, 0, "dup text"),
        (2, 2, 2, "other text"),
    ]
    assert [(c.page, c.ordinal, c.text) for c in built.ranking["method"]] == [
        (1, 0, "dup text"),
        (2, 2, "other text"),
    ]


def test_build_context_breaks_distance_ties_by_ordinal_and_caps_at_top_k(monkeypatch):
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    chunks = [
        NewChunk(1, ordinal, f"chunk {ordinal}", _unit_vector(0))
        for ordinal in reversed(range(RETRIEVAL_TOP_K + 2))
    ]
    repository.replace_chunks(paper_id, chunks, "m", "v1")
    monkeypatch.setattr(context_module, "embed_texts", lambda texts: [_unit_vector(0)])

    built = build_context(repository, paper_id)

    method_blocks = [b for b in built.blocks if b["section"] == "method"]
    assert [b["ordinal"] for b in method_blocks] == list(range(RETRIEVAL_TOP_K))
    assert [b["rank"] for b in method_blocks] == list(range(1, RETRIEVAL_TOP_K + 1))


def test_build_messages_renders_every_block_with_its_id_and_page_in_section_order():
    retrieval = json.loads(
        (FIXTURES / "eval" / "runs" / "complete" / "retrieval.json").read_text("utf-8")
    )
    first_paper = next(iter(retrieval.values()))
    field_index = {field: pos for pos, field in enumerate(FIELD_ORDER)}
    ordered = sorted(first_paper, key=lambda c: (field_index[c["field"]], c["rank"]))
    blocks = [
        ContextBlock(
            block_id=f"B{number}",
            section=item["field"],
            rank=item["rank"],
            page=item["page"],
            ordinal=item["ordinal"],
            text=item["text"],
        )
        for number, item in enumerate(ordered, start=1)
    ]

    messages = build_messages("RQ", "T", blocks, mode="fields")

    user_prompt = messages[1]["content"]
    positions = [user_prompt.index(f"[{b['block_id']} p.{b['page']}]\n{b['text']}") for b in blocks]
    assert positions == sorted(positions)
    assert '"status": "found" or "not_found",' in user_prompt
    assert '"block_id": "Bn" or null,' in user_prompt
