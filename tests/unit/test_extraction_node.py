import asyncio
from types import SimpleNamespace

import pytest

from src.llm.fake import get_fake_answers, set_fake_answers
from src.llm.settings import get_settings
from src.pipeline.extraction import node as extraction_node_module
from src.pipeline.extraction.node import extract_from_retrieved_chunks, extraction_node
from src.pipeline.extraction.schemas import ExtractedField, ExtractedPaperInfo
from src.pipeline.ingestion.chunking import CHUNKER_VERSION
from tests.fakes import default_registry

BLOCKS = [
    {
        "block_id": "B1",
        "section": "method",
        "rank": 1,
        "page": 1,
        "ordinal": 0,
        "text": "We interviewed twenty adolescents.",
    }
]


def _included(title: str, **extra) -> dict:
    return {
        "paper": {"title": title, "year": 2023, "authors": ["A"], "doi": "10.1/x", "url": "u"},
        "screening": {},
        **extra,
    }


def test_canned_extraction_round_trips_into_the_state_shape_with_verified_evidence():
    state = {
        "research_question": "RQ",
        "screening_results": {
            "included_papers": [_included("With PDF", pdf_path="a.pdf", context_blocks=BLOCKS)]
        },
    }

    result = asyncio.run(extraction_node(state))

    canned = default_registry()[ExtractedPaperInfo].model_dump()
    matched = {
        "block_id": "B1",
        "quote": "We interviewed twenty adolescents.",
        "page": 1,
        "ordinal": 0,
    }
    assert result["current_step"] == "extraction"  # the store node completes the run
    assert result["extracted_papers"] == [
        {
            "paper": {
                "title": "With PDF",
                "year": 2023,
                "authors": ["A"],
                "doi": "10.1/x",
                "url": "u",
            },
            "rag_extraction": canned,
            "evidence": {
                "method": matched,
                "dataset": matched,
                "task": matched,
                "main_findings": matched,
                "limitations": None,
            },
            "paper_id": None,
            "openalex_id": None,
            "context_mode": "fields",
            "screening_decision": "include",
            "model": get_settings().extraction_model,
            "prompt_version": "v2",
            "chunker_version": CHUNKER_VERSION,
        }
    ]


def test_unverified_and_not_found_fields_store_null_evidence():
    canned = default_registry()[ExtractedPaperInfo]
    modified = canned.model_copy(
        update={
            "method": ExtractedField(
                status="found",
                value="survey",
                block_id="B99",
                quote="not in any block",
            ),
            "limitations": ExtractedField(
                status="not_found",
                value="",
                block_id="B1",
                quote="We interviewed twenty adolescents.",
            ),
        }
    )
    set_fake_answers({**get_fake_answers(), ExtractedPaperInfo: modified})
    state = {
        "research_question": "RQ",
        "screening_results": {
            "included_papers": [_included("With PDF", pdf_path="a.pdf", context_blocks=BLOCKS)]
        },
    }

    result = asyncio.run(extraction_node(state))

    evidence = result["extracted_papers"][0]["evidence"]
    assert evidence["method"] is None
    assert evidence["limitations"] is None
    assert evidence["dataset"] is not None


def test_papers_without_pdf_or_chunks_are_skipped():
    state = {
        "research_question": "RQ",
        "screening_results": {
            "included_papers": [
                _included("No PDF"),
                _included("No chunks", pdf_path="b.pdf"),
            ]
        },
    }

    assert asyncio.run(extraction_node(state))["extracted_papers"] == []


def test_extraction_node_forwards_context_mode_and_configured_thinking_kwargs(
    monkeypatch: pytest.MonkeyPatch,
):
    captured: dict = {}
    canned = default_registry()[ExtractedPaperInfo]

    async def fake_create(**kwargs):
        captured.update(kwargs)
        return canned

    fake_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
    )
    monkeypatch.setattr(extraction_node_module, "get_llm", lambda role: fake_llm)
    monkeypatch.setenv("EXTRACTION_REASONING_EFFORT", "none")
    get_settings.cache_clear()

    full_blocks = [
        {
            "block_id": "B1",
            "section": "full",
            "rank": None,
            "page": 1,
            "ordinal": 0,
            "text": "We interviewed twenty adolescents.",
            "section_title": "Methods",
            "section_role": "body",
        }
    ]
    state = {
        "research_question": "RQ",
        "screening_results": {
            "included_papers": [
                _included(
                    "Full Paper",
                    pdf_path="a.pdf",
                    context_blocks=full_blocks,
                    context_mode="full",
                )
            ]
        },
    }

    asyncio.run(extraction_node(state))

    assert captured["reasoning_effort"] == "none"
    assert "[B1 p.1 | Methods]" in captured["messages"][1]["content"]


def test_extract_from_retrieved_chunks_omits_thinking_kwargs_when_unset(
    monkeypatch: pytest.MonkeyPatch,
):
    captured: dict = {}
    canned = default_registry()[ExtractedPaperInfo]

    async def fake_create(**kwargs):
        captured.update(kwargs)
        return canned

    fake_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
    )
    monkeypatch.setattr(extraction_node_module, "get_llm", lambda role: fake_llm)
    settings = get_settings().model_copy(update={"extraction_reasoning_effort": None})
    monkeypatch.setattr(extraction_node_module, "get_settings", lambda: settings)

    asyncio.run(
        extract_from_retrieved_chunks(
            paper=_included("Study", context_blocks=BLOCKS),
            research_question="RQ",
        )
    )

    assert "reasoning_effort" not in captured
    assert "max_tokens" not in captured
    assert "extra_body" not in captured


def test_a_paper_id_seen_twice_is_extracted_once():
    first = _included("First record", pdf_path="a.pdf", paper_id=7, context_blocks=BLOCKS)
    second = _included("Second record", pdf_path="a.pdf", paper_id=7, context_blocks=BLOCKS)
    other = _included("Other paper", pdf_path="b.pdf", paper_id=8, context_blocks=BLOCKS)
    state = {
        "research_question": "RQ",
        "screening_results": {"included_papers": [first, second, other]},
    }

    result = asyncio.run(extraction_node(state))

    assert [(p["paper"]["title"], p["paper_id"]) for p in result["extracted_papers"]] == [
        ("First record", 7),
        ("Other paper", 8),
    ]


def test_uncertain_papers_with_a_pdf_are_extracted_and_tagged():
    state = {
        "research_question": "RQ",
        "screening_results": {
            "included_papers": [
                _included("Included", pdf_path="a.pdf", context_blocks=BLOCKS, paper_id=1)
            ],
            "uncertain_papers": [
                _included("Uncertain", pdf_path="b.pdf", context_blocks=BLOCKS, paper_id=2),
                _included("Uncertain without PDF"),
            ],
        },
    }

    result = asyncio.run(extraction_node(state))

    assert [
        (entry["paper"]["title"], entry["screening_decision"])
        for entry in result["extracted_papers"]
    ] == [("Included", "include"), ("Uncertain", "uncertain")]
