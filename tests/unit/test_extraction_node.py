import asyncio

from src.llm.fake import get_fake_answers, set_fake_answers
from src.pipeline.extraction.node import extraction_node
from src.pipeline.extraction.schemas import ExtractedField, ExtractedPaperInfo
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
    assert result["current_step"] == "completed"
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
