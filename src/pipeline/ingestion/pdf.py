import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import fitz  # PyMuPDF
import requests

from src.llm.settings import get_settings

PDF_MAGIC = b"%PDF"

SectionRole = Literal[
    "front_matter",
    "body",
    "limitations",
    "references",
    "acknowledgements",
    "appendix",
]

HEADING_SIZE_DELTA = 0.8
BOLD_SIZE_TOLERANCE = 0.1
BOLD_CHAR_RATIO = 0.6
HEADING_MIN_CHARS = 3
HEADING_MAX_CHARS = 100
FONT_HEADING_MAX_WORDS = 12
BOLD_HEADING_MAX_WORDS = 8
DEFAULT_BODY_FONT_SIZE = 10.0

KNOWN_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?"
    r"(?:abstract|introduction|background|related\s+work|methods?|methodology|"
    r"materials?\s+and\s+methods?|experimental\s+setup|experiments?|evaluation|results?|"
    r"findings?|discussion|limitations?|strengths?\s+and\s+limitations?|"
    r"threats?\s+to\s+validity|conclusions?|concluding\s+remarks|references|bibliography|"
    r"acknowledg(?:e)?ments?|funding|declarations?|ethics(?:\s+statement)?|"
    r"broader\s+impact|supplementary(?:\s+materials?|\s+information)?|appendi(?:x|ces))\b",
    re.IGNORECASE,
)
NUMERIC_OR_PUNCT_RE = re.compile(r"^[\d\s.\-–—,;:()\[\]]+$")
CITATION_YEAR_RE = re.compile(r"\bet\s+al\.?\b|\((?:19|20)\d{2}[a-z]?\)", re.IGNORECASE)


@dataclass(frozen=True)
class StructuredLine:
    """One extracted PDF text line tagged with its active section title and role."""

    text: str
    section_title: str
    section_role: SectionRole
    is_heading: bool = False
    heading_source: str = ""


@dataclass(frozen=True)
class StructuredPage:
    """One 1-based PDF page holding its reading-order `StructuredLine` sequence."""

    page: int
    lines: tuple[StructuredLine, ...]


@dataclass
class _RawPdfLine:
    """Internal PyMuPDF line with font metadata prior to section propagation."""

    page: int
    text: str
    max_size: float
    is_bold: bool
    is_heading: bool = False
    source: str = ""
    toc_level: int = 0


def normalize_heading_text(text: str) -> str:
    """Collapse internal whitespace and trim a candidate heading string."""
    return " ".join(text.split())


def strip_leading_number(title: str) -> str:
    """Remove a leading numeric or letter section prefix such as `2.1 ` or `A. `."""
    return re.sub(r"^(?:[A-Z]|\d+)(?:\.\d+)*\.?\s+", "", title).strip()


def classify_section_role(title: str, *, seen_references: bool) -> SectionRole:
    """Map a heading title to its canonical section role, respecting `seen_references`."""
    cleaned = normalize_heading_text(title).strip(":-–— ")
    lowered = cleaned.lower()
    bare = strip_leading_number(cleaned).lower()

    if re.match(r"^(?:references|bibliography|works\s+cited|literature\s+cited)\b", bare):
        return "references"
    if re.match(
        r"^(?:acknowledg(?:e)?ments?|funding|declarations?|author\s+contributions?|"
        r"competing\s+interests?|conflict(?:s)?\s+of\s+interest|data\s+availability|"
        r"availability\s+of\s+data|ethics\s+approval|consent\s+for\s+publication)\b",
        bare,
    ):
        return "acknowledgements"
    if re.match(
        r"^(?:limitations?|strengths?\s+and\s+limitations?|threats?\s+to\s+validity)\b", bare
    ):
        return "limitations"
    if re.match(r"^(?:appendix|appendices|supplementary)\b", lowered):
        return "appendix"
    if seen_references:
        if re.search(
            r"\b(?:limitations?|threats?\s+to\s+validity|ethics|broader\s+impact)\b", lowered
        ):
            return "limitations"
        if re.search(r"\b(?:conclusions?|concluding\s+remarks)\b", lowered):
            return "body"
        return "appendix"
    if re.match(r"^(?:abstract|summary|introduction|background)\b", bare):
        return "front_matter"
    return "body"


def is_heuristic_heading(text: str) -> bool:
    """Whether a plain-text line matches a canonical heading without font metadata."""
    norm = normalize_heading_text(text)
    if len(norm) < HEADING_MIN_CHARS or len(norm) > HEADING_MAX_CHARS:
        return False
    if NUMERIC_OR_PUNCT_RE.match(norm) or norm.endswith(".") or norm.endswith(","):
        return False
    if CITATION_YEAR_RE.search(norm):
        return False
    return bool(KNOWN_HEADING_RE.match(norm)) and len(norm.split()) <= BOLD_HEADING_MAX_WORDS


def pdf_path_for(paper_id: int) -> Path:
    """Return the path of a paper's PDF in the configured PDF directory, keyed by its library id."""
    return get_settings().pdf_dir / f"{paper_id}.pdf"


def is_cached_pdf(path: Path) -> bool:
    """True if the file exists and starts with the PDF magic bytes."""
    if not path.is_file():
        return False
    with path.open("rb") as file:
        return file.read(len(PDF_MAGIC)) == PDF_MAGIC


def get_openalex_pdf_url(doi: str) -> str | None:
    if not doi:
        return None
    doi_clean = doi.replace("https://doi.org/", "").replace("http://dx.doi.org/", "")
    openalex_url = f"https://api.openalex.org/works/https://doi.org/{doi_clean}"

    try:
        response = requests.get(openalex_url, timeout=20)
        if response.status_code != 200:
            return None

        work = response.json()
        open_access = work.get("open_access") or {}
        locations = work.get("locations") or []

        candidates = []
        if open_access.get("oa_url"):
            candidates.append(open_access["oa_url"])

        for loc in locations:
            pdf_url = loc.get("pdf_url")
            landing_page_url = loc.get("landing_page_url")
            if pdf_url:
                candidates.append(pdf_url)
            if landing_page_url and landing_page_url.endswith(".pdf"):
                candidates.append(landing_page_url)

        for url in candidates:
            if url and (".pdf" in url.lower() or "download" in url.lower() or "pdf" in url.lower()):
                return url

        return candidates[0] if candidates else None
    except Exception as e:
        print(f"[API ERROR] OpenAlex fetch failed: {e}")
        return None


def download_pdf(url: str, output_path: Path) -> bool:
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        response = requests.get(url, headers=headers, timeout=30, allow_redirects=True)
        if response.status_code != 200:
            return False
        content_type = response.headers.get("Content-Type", "").lower()
        if "pdf" not in content_type and not response.content.startswith(PDF_MAGIC):
            return False
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(response.content)
        return True
    except Exception:
        return False


def extract_pages_from_pdf(pdf_path: Path) -> list[str]:
    """Return the text of each page in order; raises a RuntimeError (PyMuPDF) for a broken PDF."""
    with fitz.open(pdf_path) as document:
        return [page.get_text() for page in document]


def _extract_raw_lines(
    pdf_path: Path,
) -> tuple[int, list[_RawPdfLine], list[tuple[int, str, int]], Counter[float]]:
    """Read PyMuPDF ToC entries, font-annotated lines, and char-weighted font-size counts."""
    with fitz.open(pdf_path) as document:
        page_count = len(document)
        raw_toc = [
            (level, normalize_heading_text(title), page)
            for level, title, page in document.get_toc()
        ]
        lines: list[_RawPdfLine] = []
        size_weights: Counter[float] = Counter()

        for page_index, page in enumerate(document, start=1):
            page_dict = page.get_text("dict")
            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    text = "".join(span.get("text", "") for span in spans).strip()
                    if not text:
                        continue
                    sizes = [
                        round(float(span.get("size", 0.0)), 1)
                        for span in spans
                        if span.get("text", "").strip()
                    ]
                    if not sizes:
                        continue
                    max_size = max(sizes)
                    bold_chars = sum(
                        len(span.get("text", "").strip())
                        for span in spans
                        if (int(span.get("flags", 0)) & 16)
                        or "bold" in str(span.get("font", "")).lower()
                    )
                    total_chars = sum(len(span.get("text", "").strip()) for span in spans)
                    is_bold = total_chars > 0 and (bold_chars / total_chars) >= BOLD_CHAR_RATIO
                    size_weights[max_size] += len(text)
                    lines.append(
                        _RawPdfLine(page=page_index, text=text, max_size=max_size, is_bold=is_bold)
                    )
    return page_count, lines, raw_toc, size_weights


def _mark_headings(
    lines: list[_RawPdfLine],
    raw_toc: list[tuple[int, str, int]],
    body_size: float,
) -> None:
    """Flag heading lines using PDF ToC matches first, then font prominence and bold keywords."""
    toc_by_page: dict[int, list[tuple[int, str, str]]] = {}
    for level, title, page_num in raw_toc:
        toc_by_page.setdefault(page_num, []).append(
            (level, title.lower(), strip_leading_number(title).lower())
        )

    for item in lines:
        norm = normalize_heading_text(item.text)
        if (
            len(norm) < HEADING_MIN_CHARS
            or len(norm) > HEADING_MAX_CHARS
            or NUMERIC_OR_PUNCT_RE.match(norm)
        ):
            continue
        low = norm.lower().rstrip(":")
        bare = strip_leading_number(norm).lower().rstrip(":")
        matched_level = next(
            (
                level
                for level, toc_full, toc_bare in toc_by_page.get(item.page, [])
                if low == toc_full or (len(bare) >= 4 and bare == toc_bare)
            ),
            None,
        )
        if matched_level is not None:
            item.is_heading = True
            item.source = f"toc(L{matched_level})"
            item.toc_level = matched_level
            continue
        if norm.endswith(".") or norm.endswith(",") or CITATION_YEAR_RE.search(norm):
            continue
        larger = item.max_size >= body_size + HEADING_SIZE_DELTA
        bold_same = item.is_bold and item.max_size >= body_size - BOLD_SIZE_TOLERANCE
        if larger and len(norm.split()) <= FONT_HEADING_MAX_WORDS:
            item.is_heading = True
            item.source = f"font({item.max_size:.1f}>{body_size:.1f})"
        elif (
            bold_same
            and KNOWN_HEADING_RE.match(norm)
            and len(norm.split()) <= BOLD_HEADING_MAX_WORDS
        ):
            item.is_heading = True
            item.source = f"bold+kw({item.max_size:.1f})"


def extract_structured_pages(pdf_path: Path) -> list[StructuredPage]:
    """Extract section-tagged lines per page using PyMuPDF ToC and font metadata."""
    page_count, lines, raw_toc, size_weights = _extract_raw_lines(pdf_path)
    body_size = size_weights.most_common(1)[0][0] if size_weights else DEFAULT_BODY_FONT_SIZE
    _mark_headings(lines, raw_toc, body_size)

    by_page: dict[int, list[StructuredLine]] = {
        page_num: [] for page_num in range(1, page_count + 1)
    }
    current_title = "Front Matter"
    current_role: SectionRole = "front_matter"
    seen_references = False

    for item in lines:
        kept_heading = False
        if item.is_heading:
            norm = normalize_heading_text(item.text)
            skip_front_title = (
                item.page == 1
                and current_role == "front_matter"
                and not KNOWN_HEADING_RE.match(norm)
                and not item.toc_level
            )
            if not skip_front_title:
                new_role = classify_section_role(norm, seen_references=seen_references)
                if new_role == "references":
                    seen_references = True
                current_title = norm
                current_role = new_role
                kept_heading = True
        by_page[item.page].append(
            StructuredLine(
                text=item.text,
                section_title=current_title,
                section_role=current_role,
                is_heading=kept_heading,
                heading_source=item.source if kept_heading else "",
            )
        )
    return [
        StructuredPage(page=page_num, lines=tuple(by_page[page_num]))
        for page_num in range(1, page_count + 1)
    ]
