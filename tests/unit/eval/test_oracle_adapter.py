import json
from pathlib import Path

from eval.harness.adapters import get_adapter
from eval.harness.adapters.oracle import OracleAdapter, find_gold_chunks
from eval.harness.adapters.phase1 import Phase1Adapter
from eval.harness.context import prompt_hit
from eval.harness.records import ContextBlock, Retrieval
from src.pipeline.ingestion.chunking import CHUNK_SIZE, chunk_pages


def _write_gold(tmp_path: Path, papers: list[dict]) -> Path:
    gold_dir = tmp_path / "gold"
    gold_dir.mkdir(parents=True, exist_ok=True)
    (gold_dir / "extraction.json").write_text(json.dumps(papers), encoding="utf-8")
    return gold_dir


def _gold_paper(paper_key: str, fields: list[dict]) -> dict:
    return {
        "paper_key": paper_key,
        "topic_id": "t1",
        "pdf_url": "https://example.org/p.pdf",
        "pdf_sha256": "abc123",
        "fields": fields,
    }


def _field_gold(field: str, page: int, quote: str) -> dict:
    return {
        "field": field,
        "value": f"value for {field}",
        "page": page,
        "quote": quote,
        "source": "human",
    }


def _ten_chunk_pages() -> list[str]:
    """Ten single-chunk pages with distinct content so every field retrieves 5 chunks."""
    return [f"Page {i} topic alpha beta gamma unique token_{i} content." for i in range(1, 11)]


def test_swap_only_when_missing_from_fields_own_section(tmp_path: Path):
    pages = _ten_chunk_pages()
    baseline = Phase1Adapter().retrieve("W1", pages)
    method_blocks = [b for b in baseline.blocks if b.section == "method"]
    dataset_blocks = [b for b in baseline.blocks if b.section == "dataset"]
    assert len(method_blocks) == 5 and len(dataset_blocks) == 5

    # One quote already in `method`'s own section, and one missing from `dataset`'s own section.
    present_chunk = method_blocks[1]
    dataset_pages = {b.page for b in dataset_blocks}
    missing_page = next(p for p in range(1, 11) if p not in dataset_pages)
    missing_quote = f"unique token_{missing_page}"

    gold_dir = _write_gold(
        tmp_path,
        [
            _gold_paper(
                "W1",
                [
                    _field_gold("method", present_chunk.page, f"unique token_{present_chunk.page}"),
                    _field_gold("dataset", missing_page, missing_quote),
                ],
            )
        ],
    )
    oracle = OracleAdapter(gold_dir=gold_dir).retrieve("W1", pages)

    oracle_method = [b for b in oracle.blocks if b.section == "method"]
    oracle_dataset = [b for b in oracle.blocks if b.section == "dataset"]

    # Method already had its gold quote -> completely unchanged.
    assert oracle_method == method_blocks
    # Dataset was missing its gold quote -> rank-5 replaced, ranks 1..4 unchanged.
    assert len(oracle_dataset) == 5
    assert [b.text for b in oracle_dataset[:4]] == [b.text for b in dataset_blocks[:4]]
    assert oracle_dataset[4].page == missing_page
    assert oracle_dataset[4].rank == 5
    assert prompt_hit(oracle_dataset, missing_quote)
    # Other sections, ranking, mode, and prompt_version are unchanged.
    for section in ("task", "main_findings", "limitations"):
        assert [b for b in oracle.blocks if b.section == section] == [
            b for b in baseline.blocks if b.section == section
        ]
    assert oracle.ranking == baseline.ranking
    assert oracle.mode == baseline.mode
    assert oracle.prompt_version == baseline.prompt_version


def test_swap_happens_even_when_quote_is_in_another_section(tmp_path: Path, monkeypatch):
    pages = _ten_chunk_pages()
    chunks = chunk_pages(pages)
    # Construct a controlled v1 retrieval where chunk 9 is in `method` but NOT in `dataset`.
    method_blocks = [
        ContextBlock(
            block_id=f"B{i}", section="method", rank=i, page=c.page, ordinal=c.ordinal, text=c.text
        )
        for i, c in enumerate(chunks[5:10], start=1)
    ]
    dataset_blocks = [
        ContextBlock(
            block_id=f"B{i + 5}",
            section="dataset",
            rank=i,
            page=c.page,
            ordinal=c.ordinal,
            text=c.text,
        )
        for i, c in enumerate(chunks[:5], start=1)
    ]
    base = Retrieval(blocks=method_blocks + dataset_blocks, ranking=[])
    monkeypatch.setattr(Phase1Adapter, "retrieve", lambda self, pk, pg: base)

    gold_dir = _write_gold(
        tmp_path, [_gold_paper("W1", [_field_gold("dataset", 10, "unique token_10")])]
    )
    oracle = OracleAdapter(gold_dir=gold_dir).retrieve("W1", pages)

    oracle_dataset = [b for b in oracle.blocks if b.section == "dataset"]
    assert len(oracle_dataset) == 5
    assert oracle_dataset[4].page == 10
    assert prompt_hit(oracle_dataset, "unique token_10")


def test_two_chunk_quote_on_same_page_replaces_rank_5_with_both_giving_6_blocks(
    tmp_path: Path, monkeypatch
):
    # Put a quote directly across the CHUNK_SIZE boundary on page 2.
    prefix = "A" * (CHUNK_SIZE - 15)
    boundary_quote = "START_OF_QUOTE END_OF_QUOTE_NEXT_CHUNK"
    page_with_split = prefix + boundary_quote + " trailing text."
    pages = [f"Filler page {i} text." for i in range(1, 7)]
    pages[1] = page_with_split
    chunks = chunk_pages(pages)
    # Page 2 produces two chunks (ordinals 1 and 2); page 1 and pages 3..6 are chunks 0, 3, 4, 5, 6.
    other_chunks = [c for c in chunks if c.page != 2]
    assert len(other_chunks) == 5
    assert find_gold_chunks(chunks, boundary_quote, page=2) == [c for c in chunks if c.page == 2]

    method_blocks = [
        ContextBlock(
            block_id=f"B{i}", section="method", rank=i, page=c.page, ordinal=c.ordinal, text=c.text
        )
        for i, c in enumerate(other_chunks, start=1)
    ]
    task_blocks = [
        ContextBlock(
            block_id=f"B{i + 5}",
            section="task",
            rank=i,
            page=c.page,
            ordinal=c.ordinal,
            text=c.text,
        )
        for i, c in enumerate(other_chunks, start=1)
    ]
    base = Retrieval(blocks=method_blocks + task_blocks, ranking=[])
    monkeypatch.setattr(Phase1Adapter, "retrieve", lambda self, pk, pg: base)

    gold_dir = _write_gold(
        tmp_path, [_gold_paper("W1", [_field_gold("method", 2, boundary_quote)])]
    )
    oracle = OracleAdapter(gold_dir=gold_dir).retrieve("W1", pages)

    oracle_method = [b for b in oracle.blocks if b.section == "method"]
    oracle_task = [b for b in oracle.blocks if b.section == "task"]

    assert len(oracle_method) == 6
    assert [b.rank for b in oracle_method] == [1, 2, 3, 4, 5, 6]
    assert [b.text for b in oracle_method[:4]] == [b.text for b in method_blocks[:4]]
    assert [(b.page, b.ordinal) for b in oracle_method[4:]] == [(2, 1), (2, 2)]
    assert prompt_hit(oracle_method, boundary_quote)
    # Subsequent sections keep their blocks and block_ids are renumbered continuously.
    assert [b.text for b in oracle_task] == [b.text for b in task_blocks]
    assert [b.block_id for b in oracle.blocks] == [f"B{i}" for i in range(1, 12)]


def test_section_with_fewer_than_five_blocks_gets_gold_chunk_added(tmp_path: Path, monkeypatch):
    pages = ["Chunk one text.", "Chunk two text.", "Chunk three text.", "Gold target sentence."]
    chunks = chunk_pages(pages)
    # Only 3 blocks in `method`, missing chunk 3 (page 4).
    method_blocks = [
        ContextBlock(
            block_id=f"B{i}", section="method", rank=i, page=c.page, ordinal=c.ordinal, text=c.text
        )
        for i, c in enumerate(chunks[:3], start=1)
    ]
    base = Retrieval(blocks=method_blocks, ranking=[])
    monkeypatch.setattr(Phase1Adapter, "retrieve", lambda self, pk, pg: base)

    gold_dir = _write_gold(
        tmp_path, [_gold_paper("W1", [_field_gold("method", 4, "Gold target sentence.")])]
    )
    oracle = OracleAdapter(gold_dir=gold_dir).retrieve("W1", pages)

    oracle_method = [b for b in oracle.blocks if b.section == "method"]
    assert len(oracle_method) == 4
    assert [b.rank for b in oracle_method] == [1, 2, 3, 4]
    assert [b.text for b in oracle_method[:3]] == [b.text for b in method_blocks]
    assert oracle_method[3].page == 4
    assert oracle_method[3].text == "Gold target sentence."
    assert [b.block_id for b in oracle_method] == ["B1", "B2", "B3", "B4"]


def test_page_crossing_quote_is_not_swapped(tmp_path: Path, monkeypatch):
    pages = [
        "Filler page 1.",
        "Filler page 2.",
        "Filler page 3.",
        "Filler page 4.",
        "Filler page 5.",
        "End of page six quote starts here",
        "and finishes on page seven.",
    ]
    chunks = chunk_pages(pages)
    method_blocks = [
        ContextBlock(
            block_id=f"B{i}", section="method", rank=i, page=c.page, ordinal=c.ordinal, text=c.text
        )
        for i, c in enumerate(chunks[:5], start=1)
    ]
    base = Retrieval(blocks=method_blocks, ranking=[])
    monkeypatch.setattr(Phase1Adapter, "retrieve", lambda self, pk, pg: base)

    cross_page_quote = "quote starts here and finishes on page seven."
    assert find_gold_chunks(chunks, cross_page_quote, page=6) is None

    gold_dir = _write_gold(
        tmp_path, [_gold_paper("W1", [_field_gold("method", 6, cross_page_quote)])]
    )
    oracle = OracleAdapter(gold_dir=gold_dir).retrieve("W1", pages)

    assert oracle.blocks == method_blocks


def test_unknown_paper_and_provenance_are_unchanged(tmp_path: Path):
    pages = _ten_chunk_pages()
    gold_dir = _write_gold(tmp_path, [])
    baseline = Phase1Adapter()
    oracle = OracleAdapter(gold_dir=gold_dir)

    assert oracle.retrieve("W_OTHER", pages) == baseline.retrieve("W_OTHER", pages)
    assert oracle.provenance() == baseline.provenance()
    assert isinstance(get_adapter("oracle"), OracleAdapter)
