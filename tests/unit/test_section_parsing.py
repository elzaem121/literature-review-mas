"""Unit tests for PyMuPDF `v2` section parsing and `chunk_structured_pages`."""

from pathlib import Path

import fitz
import pytest

from eval.harness.context import prompt_hit
from eval.harness.records import ContextBlock
from eval.harness.text import joined_runs, quote_on_page
from src.pipeline.ingestion.chunking import (
    CHUNK_SIZE,
    CHUNKER_VERSION,
    chunk_pages,
    chunk_structured_pages,
)
from src.pipeline.ingestion.pdf import (
    StructuredLine,
    StructuredPage,
    classify_section_role,
    extract_structured_pages,
)


def _build_pdf(
    path: Path,
    pages_spec: list[list[tuple[str, float, str]]],
    toc: list[list[object]] | None = None,
) -> Path:
    """Create a real PyMuPDF PDF with lines of `(text, fontsize, fontname)` and optional ToC."""
    doc = fitz.open()
    for page_lines in pages_spec:
        page = doc.new_page(width=612, height=792)
        y = 50.0
        for text, size, fontname in page_lines:
            page.insert_text((50.0, y), text, fontsize=size, fontname=fontname)
            y += size * 1.5
    if toc:
        doc.set_toc(toc)
    doc.save(path)
    doc.close()
    return path


def test_chunker_version_is_v2():
    assert CHUNKER_VERSION == "v2"


@pytest.mark.parametrize(
    ("title", "seen_refs", "expected"),
    [
        ("Abstract", False, "front_matter"),
        ("1. Introduction", False, "front_matter"),
        ("2. Methods", False, "body"),
        ("5. Limitations", False, "limitations"),
        ("Threats to Validity", False, "limitations"),
        ("Acknowledgements", False, "acknowledgements"),
        ("References", False, "references"),
        ("A. Experimental Setup", True, "appendix"),
        ("Supplementary Details", False, "appendix"),
        ("Limitations", True, "limitations"),
        ("Ethics and Broader Impact", True, "limitations"),
        ("Conclusion", True, "body"),
        ("Concluding Remarks", True, "body"),
    ],
)
def test_classify_section_role_handles_seen_references_and_late_limitations_or_conclusion(
    title: str, seen_refs: bool, expected: str
):
    assert classify_section_role(title, seen_references=seen_refs) == expected


def test_extract_structured_pages_detects_toc_font_bold_and_filters_noise(tmp_path: Path):
    body_lines = [
        ("This is ordinary body text line number one with enough words for mode.", 10.0, "helv"),
        ("This is ordinary body text line number two with enough words for mode.", 10.0, "helv"),
        ("This is ordinary body text line number three with enough words for mode.", 10.0, "helv"),
    ]
    pdf = _build_pdf(
        tmp_path / "structured.pdf",
        pages_spec=[
            [
                ("A Great Paper Title Before Abstract", 16.0, "helv"),
                ("University Affiliation Department", 12.0, "helv"),
                ("Abstract", 13.0, "helv"),
                *body_lines,
                ("1. Introduction", 10.0, "helv"),  # matched via ToC
                *body_lines,
            ],
            [
                ("Methods", 10.0, "hebo"),  # bold canonical keyword at body font size
                *body_lines,
                ("Smith et al. (2023)", 13.0, "helv"),  # citation-year -> not a heading
                ("2024", 13.0, "helv"),  # numeric -> not a heading
                ("A sentence ending with a period.", 13.0, "helv"),  # trailing '.' -> not heading
                ("Results", 13.0, "helv"),  # font prominence
                *body_lines,
            ],
            [
                ("References", 13.0, "helv"),
                ("Doe, J. (2020). Some prior work.", 10.0, "helv"),
                ("Additional Details", 13.0, "helv"),  # post-references -> appendix
                ("Appendix body text.", 10.0, "helv"),
                ("Ethics Statement", 13.0, "helv"),  # post-references ethics -> limitations
                ("We followed institutional ethics guidelines.", 10.0, "helv"),
                ("Conclusion", 13.0, "helv"),  # post-references conclusion -> body
                ("Final takeaway of the paper.", 10.0, "helv"),
            ],
        ],
        toc=[[1, "Introduction", 1]],
    )

    pages = extract_structured_pages(pdf)

    assert [p.page for p in pages] == [1, 2, 3]
    # Page-1 title and affiliation stay front_matter and are not marked headings.
    p1_headings = [
        (ln.text, ln.section_role, ln.heading_source) for ln in pages[0].lines if ln.is_heading
    ]
    assert p1_headings == [
        ("Abstract", "front_matter", "font(13.0>10.0)"),
        ("1. Introduction", "front_matter", "toc(L1)"),
    ]
    assert pages[0].lines[0].section_role == "front_matter"
    assert pages[0].lines[0].section_title == "Front Matter"

    # Page 2: bold canonical + font headings; citation-year, numeric, trailing-period skipped.
    p2_headings = [(ln.text, ln.section_role) for ln in pages[1].lines if ln.is_heading]
    assert p2_headings == [("Methods", "body"), ("Results", "body")]

    # Page 3: seen_references flips subsequent headings to appendix except ethics/conclusion.
    p3_headings = [(ln.text, ln.section_role) for ln in pages[2].lines if ln.is_heading]
    assert p3_headings == [
        ("References", "references"),
        ("Additional Details", "appendix"),
        ("Ethics Statement", "limitations"),
        ("Conclusion", "body"),
    ]


def test_chunk_structured_pages_splits_only_on_role_change_and_preserves_newlines():
    page = StructuredPage(
        page=1,
        lines=(
            StructuredLine("1. Methods", "1. Methods", "body", is_heading=True),
            StructuredLine("We conducted interviews.", "1. Methods", "body"),
            StructuredLine("1.1 Participants", "1.1 Participants", "body", is_heading=True),
            StructuredLine("Twenty teenagers joined.", "1.1 Participants", "body"),
            StructuredLine("Limitations", "Limitations", "limitations", is_heading=True),
            StructuredLine("Small sample size.", "Limitations", "limitations"),
        ),
    )

    chunks = chunk_structured_pages([page])

    # Consecutive same-role headings (1. Methods + 1.1 Participants) stay in one chunk;
    # role change (body -> limitations) starts a new chunk with the heading on line 1.
    assert len(chunks) == 2
    assert (chunks[0].page, chunks[0].ordinal, chunks[0].section_role) == (1, 0, "body")
    assert chunks[0].section_title == "1. Methods"
    assert chunks[0].text.endswith("\n")
    assert (chunks[1].page, chunks[1].ordinal, chunks[1].section_role) == (1, 1, "limitations")
    assert chunks[1].section_title == "Limitations"
    assert chunks[1].text.startswith("Limitations\n")

    # Partition invariant: joining page chunks reproduces canonical page text verbatim.
    canonical = "\n".join(line.text for line in page.lines)
    assert "".join(c.text for c in chunks) == canonical

    # joined_runs + quote_on_page + prompt_hit work across the mid-page boundary without squash.
    blocks = [
        ContextBlock(
            block_id=f"B{i}",
            section="full",
            rank=None,
            page=c.page,
            ordinal=c.ordinal,
            text=c.text,
            section_title=c.section_title,
            section_role=c.section_role,
        )
        for i, c in enumerate(chunks, start=1)
    ]
    assert joined_runs(blocks) == [canonical]
    assert quote_on_page(
        "Twenty teenagers joined. Limitations Small sample size.", joined_runs(blocks)[0]
    )
    assert prompt_hit(blocks, "Twenty teenagers joined. Limitations Small sample size.")


def test_chunk_structured_pages_preserves_cross_chunk_quote_at_1200_boundary():
    line_a = "word " * 238 + "START_BOUNDARY"
    line_b = "END_BOUNDARY trailing sentence."
    page = StructuredPage(
        page=2,
        lines=(
            StructuredLine(line_a, "Results", "body"),
            StructuredLine(line_b, "Results", "body"),
        ),
    )

    chunks = chunk_structured_pages([page])

    assert len(chunks) == 2
    assert len(chunks[0].text) == CHUNK_SIZE
    assert "".join(c.text for c in chunks) == f"{line_a}\n{line_b}"
    blocks = [
        ContextBlock(
            block_id=f"B{i}",
            section="full",
            rank=None,
            page=c.page,
            ordinal=c.ordinal,
            text=c.text,
        )
        for i, c in enumerate(chunks, start=1)
    ]
    assert prompt_hit(blocks, "START_BOUNDARY END_BOUNDARY trailing")


def test_chunk_pages_with_tag_sections_keeps_fixed_1200_boundaries():
    p1 = "Abstract\n" + ("a" * (CHUNK_SIZE + 50))
    p2 = "Methods\nWe ran experiments.\nReferences\nSmith (2020)."

    plain = chunk_pages([p1, p2])
    tagged = chunk_pages([p1, p2], tag_sections=True)

    assert [(c.page, c.ordinal, c.text) for c in tagged] == [
        (c.page, c.ordinal, c.text) for c in plain
    ]
    assert all(c.section_role is None for c in plain)
    assert tagged[0].section_role == "front_matter"
    assert tagged[-1].section_role == "body"
