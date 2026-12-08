import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import openai
import pytest

from eval.harness.adapters import ADAPTERS, get_adapter, phase1
from eval.harness.adapters.phase1 import (
    Phase1Adapter,
    Phase1K2Adapter,
    Phase1K3Adapter,
)
from eval.harness.gold import load_page_text
from eval.harness.ollama_check import is_infrastructure_error
from eval.harness.records import SCORED_FIELDS, ContextBlock, EvidenceRecord
from eval.harness.topics import Topic, load_topic
from src.llm.fake import get_fake_answers, set_fake_answers
from src.llm.ollama import PromptTruncatedError
from src.llm.settings import get_settings
from src.pipeline.extraction.schemas import ExtractedField, ExtractedPaperInfo
from src.pipeline.ingestion.chunking import chunk_pages
from src.pipeline.retrieval.context import RETRIEVAL_TOP_K
from src.pipeline.retrieval.queries import FIELD_ORDER, FIELD_QUERIES

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
EVAL_FIXTURES = FIXTURES / "eval"
PAPER = {"title": "Study", "openalex_id": "WA1", "year": 2023}


@pytest.fixture
def topic() -> Topic:
    return load_topic("ta_mini", EVAL_FIXTURES / "topics")


@pytest.fixture
def pages() -> list[str]:
    return load_page_text(EVAL_FIXTURES / "data", "WA1").pages


def run[T](coroutine: Any) -> T:
    return asyncio.run(coroutine)


def test_the_retrieval_field_keys_are_exactly_the_pipelines_and_cover_the_scored_fields():
    assert tuple(FIELD_QUERIES) == FIELD_ORDER
    assert sorted(FIELD_QUERIES) == sorted(SCORED_FIELDS)


def test_the_registry_returns_a_fresh_adapter_and_rejects_other_names():
    assert list(ADAPTERS) == [
        "phase1",
        "phase1-k2",
        "phase1-k3",
    ]
    assert isinstance(get_adapter("phase1"), Phase1Adapter)
    assert isinstance(get_adapter("phase1-k2"), Phase1K2Adapter)
    assert isinstance(get_adapter("phase1-k3"), Phase1K3Adapter)
    with pytest.raises(
        ValueError,
        match=(
            "Unknown adapter 'phase9'; expected one of \\['phase1', 'phase1-k2', 'phase1-k3'\\]"
        ),
    ):
        get_adapter("phase9")


def test_phase1_k2_keeps_only_the_top_two_chunks_of_each_field(
    monkeypatch: pytest.MonkeyPatch, pages: list[str]
):
    from src.llm.settings import get_settings

    monkeypatch.setenv("CONTEXT_FULL_BODY", "false")
    get_settings.cache_clear()
    full = Phase1Adapter().retrieve("WA1", pages)
    kept = Phase1K2Adapter().retrieve("WA1", pages)

    assert kept.ranking == [chunk for chunk in full.ranking if chunk.rank <= 2]
    assert {chunk.rank for chunk in full.ranking} - {1, 2}
    assert {chunk.rank for chunk in kept.ranking} == {1, 2}
    assert [b.text for b in kept.blocks] == [
        b.text for b in full.blocks if b.rank is None or b.rank <= 2
    ]
    assert [b.block_id for b in kept.blocks] == [f"B{i}" for i in range(1, len(kept.blocks) + 1)]


def test_phase1_k3_keeps_only_the_top_three_chunks_of_each_field(pages: list[str]):
    full = Phase1Adapter().retrieve("WA1", pages)
    kept = Phase1K3Adapter().retrieve("WA1", pages)

    assert kept.ranking == [c for c in full.ranking if c.rank <= 3]
    assert [b.text for b in kept.blocks] == [
        b.text for b in full.blocks if b.rank is None or b.rank <= 3
    ]
    assert Phase1K3Adapter().provenance()["retrieval_top_k"] == 3
    assert Phase1K3Adapter.name == "phase1-k3"


def test_phase1_k2_reports_top_k_2_and_phase1_still_reports_5():
    assert Phase1K2Adapter().provenance()["retrieval_top_k"] == 2
    assert Phase1Adapter().provenance()["retrieval_top_k"] == 5
    assert Phase1K2Adapter.name == "phase1-k2"


def test_the_provenance_names_the_models_prompts_and_retrieval_settings(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("SCREENING_MODEL", "other-model:1b")

    provenance = Phase1Adapter().provenance()

    assert provenance == {
        "models": {
            "search": "qwen2.5-coder:7b-ctx16k",
            "screening": "other-model:1b",
            "extraction": "qwen3.6:35b-a3b-ctx32k",
        },
        "prompt_versions": {
            "search": "v1",
            "screening": "v1",
            "extraction": "v2",
            "extraction_full": "v2-full",
        },
        "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
        "chunker_version": "v2",
        "retrieval_top_k": 5,
        "concurrency": 3,
        "context_settings": {
            "context_full_body": True,
            "full_body_max_tokens": 27500,
            "full_body_chars_per_token": 3.2,
            "extraction_reasoning_effort": "none",
            "screening_reasoning_effort": "none",
        },
    }


def test_search_returns_the_papers_the_abstract_and_the_fallback_flag(fake_surface, topic: Topic):
    record = run(Phase1Adapter().search(topic))

    assert [paper["openalex_id"] for paper in record.papers][0] == "W9000000001"
    assert record.synthetic_abstract.startswith("Social media use among adolescents")
    assert record.fallback_used is False


def test_screen_maps_all_four_buckets_in_input_order(topic: Topic):
    papers = json.loads((FIXTURES / "search_results.json").read_text("utf-8"))["papers"]

    records = run(Phase1Adapter().screen(papers, topic))

    assert [(r.paper_key, r.decision) for r in records] == [
        ("W9000000001", "include"),
        ("W9000000002", "exclude"),
        ("W9000000003", "uncertain"),
        ("W9000000004", "failed"),
        ("W9000000005", "include"),
    ]
    included, failed = records[0], records[3]
    assert included.reasoning == "Fake screening decision: include."
    assert included.error is None
    assert included.criterion_checks is None
    assert "Simulated LLM API error" in failed.error
    assert failed.reasoning == ""


def test_prompt_v2_records_carry_the_checks_and_the_provenance_names_v2(
    topic: Topic, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("SCREENING_PROMPT_VERSION", "v2")
    get_settings.cache_clear()
    papers = json.loads((FIXTURES / "search_results.json").read_text("utf-8"))["papers"]

    records = run(Phase1Adapter().screen(papers, topic))

    assert [r.decision for r in records] == ["include", "exclude", "uncertain", "failed", "include"]
    checks = records[0].criterion_checks
    assert [c["criterion_id"] for c in checks["inclusion"]] == [
        f"I{n}" for n in range(1, len(topic.checks) + 1)
    ]
    assert records[3].criterion_checks is None
    assert Phase1Adapter().provenance()["prompt_versions"]["screening"] == "v2"


def test_screen_stops_when_the_node_does_not_return_every_paper(
    monkeypatch: pytest.MonkeyPatch, topic: Topic
):
    async def lossy_node(state: dict) -> dict:
        result = {key: [] for key in ("excluded_papers", "uncertain_papers", "failed_papers")}
        return {"screening_results": {**result, "included_papers": []}}

    monkeypatch.setattr(phase1, "screening_node", lossy_node)

    with pytest.raises(ValueError, match="returned records for \\[\\], expected \\['WA1'\\]"):
        run(Phase1Adapter().screen([PAPER], topic))


def test_screen_passes_the_rendered_criteria_to_the_node(
    monkeypatch: pytest.MonkeyPatch, topic: Topic
):
    seen: dict = {}

    async def spy(state: dict) -> dict:
        seen.update(state)
        return {"screening_results": {}}

    monkeypatch.setattr(phase1, "screening_node", spy)

    with pytest.raises(KeyError):
        run(Phase1Adapter().screen([PAPER], topic))

    assert seen["research_question"] == "How do teenagers use social media?"
    assert seen["inclusion_criteria"] == [check.yes for check in topic.checks]
    assert seen["exclusion_criteria"] == [check.no for check in topic.checks]
    assert seen["additional_info"] is None
    assert seen["raw_papers"] == [PAPER]


def test_retrieve_gives_every_chunk_its_page_ordinal_and_rank(
    monkeypatch: pytest.MonkeyPatch, pages: list[str]
):
    from src.llm.settings import get_settings

    monkeypatch.setenv("CONTEXT_FULL_BODY", "false")
    get_settings.cache_clear()
    retrieved = Phase1Adapter().retrieve("WA1", pages)
    chunks = retrieved.ranking

    by_ordinal = {chunk.ordinal: chunk for chunk in chunk_pages(pages)}
    assert {chunk.field for chunk in chunks} == set(SCORED_FIELDS)
    assert retrieved.mode == "fields"
    assert retrieved.prompt_version == "v2"
    for chunk in chunks:
        source = by_ordinal[chunk.ordinal]
        assert (chunk.paper_key, chunk.page, chunk.text) == ("WA1", source.page, source.text)
    for field in SCORED_FIELDS:
        ranks = [chunk.rank for chunk in chunks if chunk.field == field]
        assert ranks == list(range(1, len(ranks) + 1))
        assert len(ranks) <= RETRIEVAL_TOP_K
    assert len(retrieved.blocks) == len(chunks)
    assert [b.block_id for b in retrieved.blocks] == [
        f"B{i}" for i in range(1, len(retrieved.blocks) + 1)
    ]


def test_a_retrieved_text_that_appears_on_two_pages_maps_to_the_first(
    monkeypatch: pytest.MonkeyPatch, pages: list[str]
):
    from src.llm.settings import get_settings

    monkeypatch.setenv("CONTEXT_FULL_BODY", "false")
    get_settings.cache_clear()
    retrieved = Phase1Adapter().retrieve("WX", ["same text", "same text"])

    assert {(chunk.page, chunk.ordinal) for chunk in retrieved.ranking} == {(1, 0)}
    assert {(block.page, block.ordinal) for block in retrieved.blocks} == {(1, 0)}


def test_retrieve_rejects_a_paper_without_text():
    with pytest.raises(ValueError, match="paper WX has no extractable text"):
        Phase1Adapter().retrieve("WX", ["   ", ""])


def test_extract_maps_the_scored_fields_and_keeps_the_raw_answer(topic: Topic, pages: list[str]):
    adapter = Phase1Adapter()
    blocks = adapter.retrieve("WA1", pages).blocks
    cited = blocks[0]
    quote = cited.text[:40].strip()
    answers = get_fake_answers()
    canned = answers[ExtractedPaperInfo].model_copy(
        update={
            "method": ExtractedField(
                status="found",
                value="semi-structured interviews",
                block_id=cited.block_id,
                quote=quote,
            ),
            "dataset": ExtractedField(
                status="found",
                value="interviews with adolescents",
                block_id="B999",
                quote="unmatched quote",
            ),
        }
    )
    set_fake_answers({**answers, ExtractedPaperInfo: canned})

    output = run(adapter.extract(PAPER, blocks, topic))

    assert output.error is None
    assert [(f.field, f.status) for f in output.fields] == [
        ("method", "found"),
        ("dataset", "found"),
        ("task", "found"),
        ("main_findings", "found"),
        ("limitations", "not_found"),
    ]
    method, dataset, limitations = output.fields[0], output.fields[1], output.fields[4]
    assert method.value == "semi-structured interviews"
    assert method.paper_key == "WA1"
    assert method.block_id == cited.block_id
    assert method.quote == quote
    assert method.evidence == EvidenceRecord(
        block_id=cited.block_id, quote=quote, page=cited.page, ordinal=cited.ordinal
    )
    assert dataset.block_id == "B999" and dataset.quote == "unmatched quote"
    assert dataset.evidence is None
    assert limitations.value == "" and limitations.block_id is None and limitations.quote is None
    assert limitations.evidence is None
    assert output.raw["limitations"]["status"] == "not_found"
    assert output.raw["paper_type"] == "qualitative interview study"


def test_a_tripped_prompt_guard_becomes_an_extraction_error_not_an_infrastructure_error(
    monkeypatch: pytest.MonkeyPatch, topic: Topic, pages: list[str]
):
    async def truncated(**kwargs: Any) -> dict[str, Any]:
        raise PromptTruncatedError(
            "extraction call to 'm' used 20000 prompt and 10 completion tokens"
        )

    monkeypatch.setattr(phase1, "extract_from_retrieved_chunks", truncated)
    adapter = Phase1Adapter()

    output = run(adapter.extract(PAPER, adapter.retrieve("WA1", pages).blocks, topic))

    assert output.fields == []
    assert output.error.startswith("PromptTruncatedError: extraction call to 'm' used 20000")
    assert not is_infrastructure_error(output.error)


def test_extract_sends_the_pipelines_messages_for_the_retrieved_chunks(
    topic: Topic, pages: list[str]
):
    sent: list[list[dict]] = []
    answers = get_fake_answers()
    canned = answers[ExtractedPaperInfo]

    def capture(messages: list[dict]) -> ExtractedPaperInfo:
        sent.append(messages)
        return canned

    set_fake_answers({**answers, ExtractedPaperInfo: capture})
    adapter = Phase1Adapter()
    blocks = adapter.retrieve("WA1", pages).blocks

    run(adapter.extract(PAPER, blocks, topic))

    assert sent == [adapter.messages(PAPER, blocks, topic)]


def test_messages_render_each_fields_blocks_in_block_order(topic: Topic):
    blocks = [
        ContextBlock(block_id="B1", section="method", rank=1, page=1, ordinal=0, text="FIRST"),
        ContextBlock(block_id="B2", section="method", rank=2, page=1, ordinal=1, text="SECOND"),
        ContextBlock(block_id="B3", section="task", rank=1, page=2, ordinal=2, text="TASKTEXT"),
    ]

    user_prompt = Phase1Adapter().messages(PAPER, blocks, topic)[1]["content"]

    assert user_prompt.index("FIRST") < user_prompt.index("SECOND")
    assert "TASKTEXT" in user_prompt
    assert "Study" in user_prompt


def test_a_failed_extraction_call_is_kept_as_an_error_not_raised(topic: Topic, pages: list[str]):
    def refuse(messages: list[dict]) -> ExtractedPaperInfo:
        raise openai.APIConnectionError(request=httpx.Request("POST", "http://localhost/v1"))

    set_fake_answers({**get_fake_answers(), ExtractedPaperInfo: refuse})
    adapter = Phase1Adapter()

    output = run(adapter.extract(PAPER, adapter.retrieve("WA1", pages).blocks, topic))

    assert output.fields == []
    assert output.raw is None
    assert output.error == "APIConnectionError: Connection error."
    assert is_infrastructure_error(output.error)


def test_an_error_that_is_not_an_llm_failure_is_not_swallowed(topic: Topic, pages: list[str]):
    def bug(messages: list[dict]) -> ExtractedPaperInfo:
        raise KeyError("a programming error")

    set_fake_answers({**get_fake_answers(), ExtractedPaperInfo: bug})
    adapter = Phase1Adapter()

    with pytest.raises(KeyError):
        run(adapter.extract(PAPER, adapter.retrieve("WA1", pages).blocks, topic))


def test_b3_isolation_gate_keeps_v1_chunking_when_full_body_off_and_uses_v2_by_default(
    monkeypatch: pytest.MonkeyPatch, pages: list[str]
):
    from src.llm.settings import get_settings

    fixture_pdf = FIXTURES / "paper_small_1.pdf"

    # Explicit `fields` mode without reference exclusion stays on `chunk_pages(pages)`.
    monkeypatch.setenv("CONTEXT_FULL_BODY", "false")
    get_settings.cache_clear()
    fields_retrieval = Phase1Adapter().retrieve("WA1", pages, pdf_path=fixture_pdf)
    assert fields_retrieval.mode == "fields"
    assert fields_retrieval.tier == "fields"
    assert all(b.section_title is None and b.section_role is None for b in fields_retrieval.blocks)
    assert "extraction_full" not in Phase1Adapter().provenance()["prompt_versions"]

    # Promoted default `context_full_body`: PyMuPDF v2 parsing, tier, and `extraction_full`.
    monkeypatch.delenv("CONTEXT_FULL_BODY")
    get_settings.cache_clear()
    full_retrieval = Phase1Adapter().retrieve("WA1", pages, pdf_path=fixture_pdf)
    assert full_retrieval.mode == "full"
    assert full_retrieval.tier == "no_refs"
    assert full_retrieval.prompt_version == "v2-full"
    assert full_retrieval.ranking == []
    assert all(b.section == "full" and b.section_role is not None for b in full_retrieval.blocks)
    assert Phase1Adapter().provenance()["prompt_versions"]["extraction_full"] == "v2-full"
