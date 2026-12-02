"""Page-aware chunking: fixed-size windows and section-role-aware `v2` chunking."""

from collections.abc import Sequence
from dataclasses import dataclass

from src.pipeline.ingestion.pdf import (
    SectionRole,
    StructuredLine,
    StructuredPage,
    classify_section_role,
    is_heuristic_heading,
    normalize_heading_text,
)

CHUNK_SIZE = 1200
# Bump when chunking changes; ingestion re-chunks papers stored with another version.
CHUNKER_VERSION = "v2"


@dataclass(frozen=True)
class PageChunk:
    """A text window of one page; `page` is 1-based, `ordinal` counts from 0 within the paper."""

    page: int
    ordinal: int
    text: str
    section_title: str | None = None
    section_role: SectionRole | None = None


def chunk_pages(pages: Sequence[str], *, tag_sections: bool = False) -> list[PageChunk]:
    """Split each page into `CHUNK_SIZE`-character windows; whitespace-only pages are skipped.

    When `tag_sections` is True, fixed 1,200-char boundaries stay unchanged and each chunk gets
    best-effort `section_title` and `section_role` metadata from plain-text canonical headings.
    """
    chunks: list[PageChunk] = []
    current_title = "Front Matter"
    current_role: SectionRole = "front_matter"
    seen_references = False

    for page_number, text in enumerate(pages, start=1):
        if not text.strip():
            continue
        if not tag_sections:
            for start in range(0, len(text), CHUNK_SIZE):
                chunks.append(PageChunk(page_number, len(chunks), text[start : start + CHUNK_SIZE]))
            continue

        line_states: list[tuple[int, str, SectionRole]] = []
        offset = 0
        for raw_line in text.splitlines(keepends=True):
            if is_heuristic_heading(raw_line):
                norm = normalize_heading_text(raw_line)
                new_role = classify_section_role(norm, seen_references=seen_references)
                if new_role == "references":
                    seen_references = True
                current_title = norm
                current_role = new_role
            line_states.append((offset, current_title, current_role))
            offset += len(raw_line)

        state_idx = 0
        for start in range(0, len(text), CHUNK_SIZE):
            while state_idx + 1 < len(line_states) and line_states[state_idx + 1][0] <= start:
                state_idx += 1
            _, chunk_title, chunk_role = line_states[state_idx]
            chunks.append(
                PageChunk(
                    page=page_number,
                    ordinal=len(chunks),
                    text=text[start : start + CHUNK_SIZE],
                    section_title=chunk_title,
                    section_role=chunk_role,
                )
            )
    return chunks


def _role_spans(
    lines: Sequence[StructuredLine],
) -> list[tuple[SectionRole, list[tuple[str, str]]]]:
    """Group consecutive page lines into role spans while preserving `\\n` line terminators."""
    spans: list[tuple[SectionRole, list[tuple[str, str]]]] = []
    last_index = len(lines) - 1
    for index, line in enumerate(lines):
        segment = f"{line.text}\n" if index < last_index else line.text
        if spans and spans[-1][0] == line.section_role:
            spans[-1][1].append((segment, line.section_title))
        else:
            spans.append((line.section_role, [(segment, line.section_title)]))
    return spans


def chunk_structured_pages(structured_pages: Sequence[StructuredPage]) -> list[PageChunk]:
    """Slice section-tagged pages at `CHUNK_SIZE`, splitting mid-page only on `section_role` change.

    Each page's canonical text (`"\\n".join(line.text for line in non_empty_lines)`) is partitioned
    with every `\\n` terminator preserved across slices so `"".join(page_chunks) == page_text`.
    """
    chunks: list[PageChunk] = []
    for structured_page in structured_pages:
        non_empty = [line for line in structured_page.lines if line.text.strip()]
        if not non_empty:
            continue
        for role, segments in _role_spans(non_empty):
            span_text = "".join(segment for segment, _ in segments)
            offsets: list[tuple[int, str]] = []
            cursor = 0
            for segment, title in segments:
                offsets.append((cursor, title))
                cursor += len(segment)
            offset_idx = 0
            for start in range(0, len(span_text), CHUNK_SIZE):
                while offset_idx + 1 < len(offsets) and offsets[offset_idx + 1][0] <= start:
                    offset_idx += 1
                chunks.append(
                    PageChunk(
                        page=structured_page.page,
                        ordinal=len(chunks),
                        text=span_text[start : start + CHUNK_SIZE],
                        section_title=offsets[offset_idx][1],
                        section_role=role,
                    )
                )
    return chunks
