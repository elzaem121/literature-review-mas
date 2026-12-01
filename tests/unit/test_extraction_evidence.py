"""Unit tests for the v2 extraction schema and `has_evidence` matcher."""

import pytest
from pydantic import ValidationError

from src.llm.prompts.extraction import ContextBlock
from src.pipeline.extraction.evidence import Evidence, has_evidence
from src.pipeline.extraction.schemas import (
    ExtractedField,
    ExtractedPaperInfo,
    ExtractionConfidence,
)


def _block(
    block_id: str,
    text: str,
    *,
    page: int = 1,
    ordinal: int = 0,
    section: str = "method",
) -> ContextBlock:
    return ContextBlock(
        block_id=block_id,
        section=section,  # type: ignore[typeddict-item]
        rank=1,
        page=page,
        ordinal=ordinal,
        text=text,
    )


def test_schema_accepts_found_and_not_found_fields_and_does_not_validate_block_id():
    info = ExtractedPaperInfo(
        paper_type="empirical study",
        method=ExtractedField(
            status="found",
            value="interviews",
            block_id="B999",
            quote="semi-structured interviews",
        ),
        dataset=ExtractedField(status="not_found", value=None, block_id=None, quote=None),
        task=ExtractedField(status="not_found", value="", block_id=None, quote=None),
        main_findings=ExtractedField(
            status="found", value="finding", block_id="not-a-real-id", quote="q"
        ),
        limitations=ExtractedField(status="not_found"),
        relevance_to_research_question="Relevant.",
        confidence=ExtractionConfidence.HIGH,
    )

    assert info.method.status == "found"
    assert info.method.block_id == "B999"
    assert info.dataset.status == "not_found"
    assert info.dataset.block_id is None and info.dataset.quote is None
    assert info.limitations.block_id is None and info.limitations.quote is None


def test_schema_rejects_unknown_field_status():
    with pytest.raises(ValidationError):
        ExtractedField(status="maybe", value="x", block_id="B1", quote="x")  # type: ignore[arg-type]


def test_has_evidence_matches_verbatim_quote():
    blocks = [_block("B3", "We interviewed twenty adolescents aged 14 to 17.", page=2, ordinal=4)]

    result = has_evidence(blocks, "B3", "interviewed twenty adolescents")

    assert result == Evidence(
        block_id="B3",
        quote="interviewed twenty adolescents",
        page=2,
        ordinal=4,
    )


@pytest.mark.parametrize(
    "quote",
    [
        "We interviewed ... aged 14 to 17.",
        "We interviewed … aged 14 to 17.",
        "We interviewed [...] aged 14 to 17.",
        "...twenty adolescents...",
    ],
)
def test_has_evidence_splits_at_ellipses(quote: str):
    blocks = [_block("B1", "We interviewed twenty adolescents aged 14 to 17.", page=2, ordinal=1)]

    result = has_evidence(blocks, "B1", quote)

    assert result is not None
    assert result.block_id == "B1"
    assert result.page == 2


@pytest.mark.parametrize(
    "quote",
    [
        "capabilities of self-regulation",
        "capabil- ities of self-\nregulation",
        "capabil-ities   of\tself-regulation",
    ],
)
def test_has_evidence_ignores_line_break_hyphens_and_whitespace(quote: str):
    blocks = [
        _block(
            "B2",
            "The study assessed capabil-\nities of   self-\u00adregulation.",
            page=3,
            ordinal=2,
        )
    ]

    result = has_evidence(blocks, "B2", quote)

    assert result == Evidence(block_id="B2", quote=quote, page=3, ordinal=2)


def test_has_evidence_matches_span_running_into_next_sent_block_on_same_page():
    blocks = [
        _block("B1", "Participants were twenty ", page=2, ordinal=3, section="method"),
        _block("B9", "other text on page 4", page=4, ordinal=0, section="task"),
        _block("B12", "adolescents from two schools.", page=2, ordinal=4, section="dataset"),
    ]

    result = has_evidence(blocks, "B1", "twenty adolescents from two schools.")

    assert result == Evidence(
        block_id="B1",
        quote="twenty adolescents from two schools.",
        page=2,
        ordinal=3,
    )


def test_has_evidence_does_not_cross_page_break_or_ordinal_gap():
    across_pages = [
        _block("B1", "end of page ", page=1, ordinal=2),
        _block("B2", "start of next", page=2, ordinal=3),
    ]
    across_gap = [
        _block("B1", "first chunk ", page=1, ordinal=1),
        _block("B2", "third chunk", page=1, ordinal=3),
    ]

    assert has_evidence(across_pages, "B1", "end of page start of next") is None
    assert has_evidence(across_gap, "B1", "first chunk third chunk") is None


def test_has_evidence_rejects_quote_only_in_next_block_and_non_adjacent_sentences():
    blocks = [
        _block(
            "B1",
            "First sentence here. Second sentence skipped. Third sentence here.",
            page=1,
            ordinal=0,
        ),
        _block("B2", "Only in the following block.", page=1, ordinal=1),
    ]

    assert has_evidence(blocks, "B1", "Only in the following block.") is None
    assert has_evidence(blocks, "B1", "First sentence here. Third sentence here.") is None


@pytest.mark.parametrize(
    ("block_id", "quote"),
    [
        ("B99", "Some text."),
        ("[B1 p.1]", "Some text."),
        ("", "Some text."),
        (None, "Some text."),
        ("B1", None),
        ("B1", ""),
        ("B1", "   "),
        ("B1", "..."),
        ("B1", "text not in block"),
    ],
)
def test_has_evidence_returns_none_for_unknown_id_or_missing_or_unmatched_quote(
    block_id: str | None, quote: str | None
):
    blocks = [_block("B1", "Some text in the first block.", page=1, ordinal=0)]

    assert has_evidence(blocks, block_id, quote) is None
