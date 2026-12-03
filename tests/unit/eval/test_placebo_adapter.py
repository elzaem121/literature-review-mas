"""Unit tests for the non-destructive CD3 placebo adapter."""

import asyncio
from pathlib import Path

from eval.harness.adapters import get_adapter
from eval.harness.adapters.phase1 import Phase1Adapter
from eval.harness.adapters.placebo import (
    PLACEBO_CHUNK_SEPARATOR,
    PlaceboAdapter,
    relabel_block_id,
)
from eval.harness.gold import load_page_text
from eval.harness.records import ContextBlock
from eval.harness.topics import load_topic
from src.llm.fake import get_fake_answers, set_fake_answers
from src.pipeline.extraction.schemas import ExtractedField, ExtractedPaperInfo

EVAL_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "eval"
PAPER = {"title": "Study", "openalex_id": "WA1", "year": 2023}


def test_relabel_block_id_maps_B_prefix_to_P_and_leaves_others_alone():
    assert relabel_block_id("B1") == "P1"
    assert relabel_block_id("B42") == "P42"
    assert relabel_block_id("P1") == "P1"
    assert relabel_block_id("Bfoo") == "Bfoo"


def test_placebo_retrieve_preserves_reading_order_and_text_while_relabelling_ids():
    pages = load_page_text(EVAL_FIXTURES / "data", "WA1").pages
    base = Phase1Adapter().retrieve("WA1", pages)
    placebo = PlaceboAdapter().retrieve("WA1", pages)

    assert isinstance(get_adapter("placebo"), PlaceboAdapter)
    assert (placebo.mode, placebo.tier, placebo.prompt_version) == (
        base.mode,
        base.tier,
        base.prompt_version,
    )
    assert [b.text for b in placebo.blocks] == [b.text for b in base.blocks]
    assert [(b.page, b.ordinal, b.section) for b in placebo.blocks] == [
        (b.page, b.ordinal, b.section) for b in base.blocks
    ]
    assert [b.block_id for b in placebo.blocks] == [f"P{i}" for i in range(1, len(base.blocks) + 1)]


def test_placebo_messages_use_P_labels_and_separator_without_mutating_paper_text():
    topic = load_topic("ta_mini", EVAL_FIXTURES / "topics")
    blocks = [
        ContextBlock(
            block_id="P1",
            section="full",
            rank=None,
            page=1,
            ordinal=0,
            text='Literal paper mention of "B3" and [Bn p.k] stays intact.',
            section_title="Introduction",
            section_role="body",
        ),
        ContextBlock(
            block_id="P2",
            section="full",
            rank=None,
            page=2,
            ordinal=1,
            text="Second passage text.",
            section_title="Methods",
            section_role="body",
        ),
    ]

    messages = PlaceboAdapter().messages(PAPER, blocks, topic, mode="full")
    system, user = messages[0]["content"], messages[1]["content"]

    assert "[Pn p.k]" in system and '"P3"' in system
    assert "[Bn p.k]" not in system
    assert PLACEBO_CHUNK_SEPARATOR in user
    assert "--- PAPER CHUNK ---" not in user
    assert "[P1 p.1 | Introduction]" in user
    assert "[P2 p.2 | Methods]" in user
    assert 'Literal paper mention of "B3" and [Bn p.k] stays intact.' in user
    assert '"block_id": "Pn" or null' in user


def test_placebo_extract_verifies_evidence_against_relabelled_P_blocks():
    topic = load_topic("ta_mini", EVAL_FIXTURES / "topics")
    pages = load_page_text(EVAL_FIXTURES / "data", "WA1").pages
    adapter = PlaceboAdapter()
    retrieval = adapter.retrieve("WA1", pages)
    first = retrieval.blocks[0]
    quote = first.text[:40].strip()
    answers = get_fake_answers()
    canned = answers[ExtractedPaperInfo].model_copy(
        update={
            "method": ExtractedField(
                status="found",
                value="qualitative study",
                block_id="P1",
                quote=quote,
            )
        }
    )
    set_fake_answers({**answers, ExtractedPaperInfo: canned})

    output = asyncio.run(adapter.extract(PAPER, retrieval.blocks, topic, mode=retrieval.mode))

    assert output.error is None
    method = next(f for f in output.fields if f.field == "method")
    assert method.block_id == "P1"
    assert method.evidence is not None
    assert method.evidence.block_id == "P1"
    assert adapter.provenance()["context_settings"]["placebo"] == "relabel_P_separator"
