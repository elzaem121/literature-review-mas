"""Unit tests for the context builder (`src/pipeline/retrieval/context.py`) and v1 rendering."""

import json
from pathlib import Path

from src.db.memory_repository import InMemoryRepository
from src.db.records import NewChunk
from src.llm.prompts.extraction import ContextBlock, build_messages, format_block
from src.llm.settings import get_settings
from src.pipeline.retrieval import context as context_module
from src.pipeline.retrieval.context import RETRIEVAL_TOP_K, build_context, context_settings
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
    monkeypatch.setenv("CONTEXT_FULL_BODY", "false")
    get_settings.cache_clear()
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
    monkeypatch.setenv("CONTEXT_FULL_BODY", "false")
    get_settings.cache_clear()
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
    monkeypatch.setenv("CONTEXT_FULL_BODY", "false")
    get_settings.cache_clear()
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


def test_three_tier_subtractive_selection_chooses_no_refs_body_only_and_fields(monkeypatch):
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    chunks = [
        NewChunk(1, 0, "A" * 100, _unit_vector(0), "Abstract", "front_matter"),
        NewChunk(2, 1, "B" * 100, _unit_vector(1), "Methods", "body"),
        NewChunk(3, 2, "L" * 50, _unit_vector(2), "Limitations", "limitations"),
        NewChunk(4, 3, "R" * 500, _unit_vector(3), "References", "references"),
        NewChunk(4, 4, "K" * 100, _unit_vector(4), "Acknowledgements", "acknowledgements"),
        NewChunk(5, 5, "X" * 200, _unit_vector(5), "Appendix A", "appendix"),
    ]
    repository.replace_chunks(paper_id, chunks, "m", "v2")
    monkeypatch.setattr(context_module, "embed_texts", lambda texts: [_unit_vector(0)])
    monkeypatch.setenv("CONTEXT_FULL_BODY", "true")
    monkeypatch.setenv("FULL_BODY_CHARS_PER_TOKEN", "1.0")

    # Tier 1 (`no_refs`): drops references + acknowledgements (450 chars <= 500), keeps appendix.
    monkeypatch.setenv("FULL_BODY_MAX_TOKENS", "500")
    get_settings.cache_clear()
    tier1 = build_context(repository, paper_id)
    assert (tier1.mode, tier1.tier, tier1.prompt_version) == ("full", "no_refs", "v2-full")
    assert [b["section_role"] for b in tier1.blocks] == [
        "front_matter",
        "body",
        "limitations",
        "appendix",
    ]
    assert tier1.ranking == {}

    # Tier 2 (`body_only`): Tier 1 (450) > 300, drops appendix too -> 250 <= 300, keeps limitations.
    monkeypatch.setenv("FULL_BODY_MAX_TOKENS", "300")
    get_settings.cache_clear()
    tier2 = build_context(repository, paper_id)
    assert (tier2.mode, tier2.tier, tier2.prompt_version) == ("full", "body_only", "v2-full")
    assert [b["section_role"] for b in tier2.blocks] == ["front_matter", "body", "limitations"]

    # Tier 3 (`fields` fallback): Tier 2 (250) > 100 -> falls back to retrieved field blocks,
    # with CR-R1 excluding references and acknowledgements by default on Tier-3 fallback.
    monkeypatch.setenv("FULL_BODY_MAX_TOKENS", "100")
    get_settings.cache_clear()
    tier3 = build_context(repository, paper_id)
    assert (tier3.mode, tier3.tier, tier3.prompt_version) == ("fields", "fields", "v2")
    assert len(tier3.ranking["method"]) > 0
    excluded = {"references", "acknowledgements"}
    assert not ({b.get("section_role") for b in tier3.blocks} & excluded)
    assert not ({c.section_role for c in tier3.ranking["method"]} & excluded)


def test_retrieval_exclude_references_filters_refs_and_acknowledgements_in_fields_mode(monkeypatch):
    repository = InMemoryRepository()
    paper_id = _paper(repository)
    chunks = [
        NewChunk(1, 0, "body text", _unit_vector(1), "Methods", "body"),
        NewChunk(2, 1, "ref text", _unit_vector(0), "References", "references"),
        NewChunk(3, 2, "ack text", _unit_vector(0), "Acknowledgements", "acknowledgements"),
    ]
    repository.replace_chunks(paper_id, chunks, "m", "v2")
    monkeypatch.setattr(context_module, "embed_texts", lambda texts: [_unit_vector(0)])
    monkeypatch.setenv("CONTEXT_FULL_BODY", "false")
    monkeypatch.setenv("RETRIEVAL_EXCLUDE_REFERENCES", "true")
    get_settings.cache_clear()

    built = build_context(repository, paper_id)

    assert built.mode == "fields"
    assert {b["text"] for b in built.blocks} == {"body text"}


def test_context_settings_emits_promoted_defaults_and_active_overrides(monkeypatch):
    assert context_settings() == {
        "context_full_body": True,
        "full_body_max_tokens": 27500,
        "full_body_chars_per_token": 3.2,
        "extraction_reasoning_effort": "none",
    }

    monkeypatch.setenv("EXTRACTION_THINKING", "false")
    monkeypatch.setenv("EXTRACTION_MAX_TOKENS", "3072")
    get_settings.cache_clear()

    assert context_settings() == {
        "context_full_body": True,
        "full_body_max_tokens": 27500,
        "full_body_chars_per_token": 3.2,
        "extraction_reasoning_effort": "none",
        "extraction_thinking": False,
        "extraction_max_tokens": 3072,
    }


def test_format_block_and_build_messages_include_section_headers_only_in_full_mode():
    blocks: list[ContextBlock] = [
        {
            "block_id": "B1",
            "section": "method",
            "rank": 1,
            "page": 1,
            "ordinal": 0,
            "text": "Interview text.",
            "section_title": "Methods",
            "section_role": "body",
        },
        {
            "block_id": "B2",
            "section": "method",
            "rank": 2,
            "page": 2,
            "ordinal": 1,
            "text": "Untitled text.",
        },
    ]

    assert format_block(blocks[0]) == "[B1 p.1]\nInterview text."
    assert format_block(blocks[0], include_section=True) == "[B1 p.1 | Methods]\nInterview text."
    assert format_block(blocks[1], include_section=True) == "[B2 p.2]\nUntitled text."

    fields_prompt = build_messages("RQ", "Title", blocks, mode="fields")[1]["content"]
    assert "[B1 p.1]\nInterview text." in fields_prompt
    assert "[B1 p.1 | Methods]" not in fields_prompt

    full_prompt = build_messages("RQ", "Title", blocks, mode="full")[1]["content"]
    assert "[B1 p.1 | Methods]\nInterview text." in full_prompt
    assert "[B2 p.2]\nUntitled text." in full_prompt
    assert "use only the limitations-related chunks" not in full_prompt
