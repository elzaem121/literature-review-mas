"""Offline sanity check: PyMuPDF ToC/font heading detection, token counts, and gold quotes."""

from __future__ import annotations

import argparse
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF

from eval.harness.data_dir import data_dir
from eval.harness.gold import DEFAULT_GOLD_DIR, load_extraction_gold
from eval.harness.text import normalize_ws, quote_on_page, squash
from eval.harness.tokens import DEFAULT_TOKENIZER, _load_tokenizer

DEFAULT_BODY_TOKEN_BUDGET = 26_000
CHARS_PER_TOKEN_DIVISOR = 3.2
EXCLUDED_TIER1_ROLES = frozenset({"references", "acknowledgements"})
EXCLUDED_TIER2_ROLES = frozenset({"references", "acknowledgements", "appendix"})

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


@dataclass
class PdfLine:
    """One extracted PDF line with font metadata and optional detected-heading annotation."""

    page: int
    text: str
    max_size: float
    is_bold: bool
    is_heading: bool = False
    source: str = ""
    toc_level: int = 0


def strip_leading_number(title: str) -> str:
    """Remove a leading numeric or letter section prefix such as `2.1 ` or `A. `."""
    return re.sub(r"^(?:[A-Z]|\d+)(?:\.\d+)*\.?\s+", "", title).strip()


def classify_section_role(title: str, *, seen_references: bool) -> str:
    """Map a heading title to its canonical section role."""
    cleaned = normalize_ws(title).strip(":-–— ")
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
        return "appendix"
    if re.match(r"^(?:abstract|summary|introduction|background)\b", bare):
        return "front_matter"
    return "body"


def extract_pdf_lines(
    pdf_path: Path,
) -> tuple[list[str], list[PdfLine], list[tuple[int, str, int]]]:
    """Extract raw page texts, font-annotated lines with headings, and PDF ToC entries."""
    with fitz.open(pdf_path) as document:
        raw_toc = [(level, normalize_ws(title), page) for level, title, page in document.get_toc()]
        raw_pages: list[str] = []
        lines: list[PdfLine] = []
        size_weights: Counter[float] = Counter()

        for page_index, page in enumerate(document, start=1):
            raw_pages.append(page.get_text())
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
                    is_bold = total_chars > 0 and (bold_chars / total_chars) >= 0.6
                    size_weights[max_size] += len(text)
                    lines.append(
                        PdfLine(page=page_index, text=text, max_size=max_size, is_bold=is_bold)
                    )

    body_size = size_weights.most_common(1)[0][0] if size_weights else 10.0
    toc_by_page: dict[int, list[tuple[int, str, str]]] = {}
    for level, title, page_num in raw_toc:
        toc_by_page.setdefault(page_num, []).append(
            (level, title.lower(), strip_leading_number(title).lower())
        )

    for item in lines:
        norm = normalize_ws(item.text)
        if len(norm) < 3 or len(norm) > 100 or re.match(r"^[\d\s.\-–—]+$", norm):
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
        if norm.endswith(".") or norm.endswith(","):
            continue
        larger = item.max_size >= body_size + 0.8
        bold_same = item.is_bold and item.max_size >= body_size - 0.1
        if larger and len(norm.split()) <= 12:
            item.is_heading = True
            item.source = f"font({item.max_size:.1f}>{body_size:.1f})"
        elif bold_same and KNOWN_HEADING_RE.match(norm) and len(norm.split()) <= 8:
            item.is_heading = True
            item.source = f"bold+kw({item.max_size:.1f})"

    return raw_pages, lines, raw_toc


def tag_line_sections(
    lines: list[PdfLine],
) -> tuple[list[tuple[int, str, str, str]], list[tuple[int, str, str, str]]]:
    """Assign `(page, section_title, section_role, text)` per line and return detected headings."""
    current_title = "Front Matter"
    current_role = "front_matter"
    seen_references = False
    tagged: list[tuple[int, str, str, str]] = []
    headings: list[tuple[int, str, str, str]] = []

    for item in lines:
        if item.is_heading:
            norm = normalize_ws(item.text)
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
                headings.append((item.page, item.source, current_role, current_title))
        tagged.append((item.page, current_title, current_role, item.text))
    return tagged, headings


def _count_tokens(text: str, tokenizer: Any) -> int:
    return len(tokenizer.encode(text, add_special_tokens=False)) if text.strip() else 0


def run_check(
    *,
    data_root: Path | None = None,
    gold_dir: Path = DEFAULT_GOLD_DIR,
    budget: int = DEFAULT_BODY_TOKEN_BUDGET,
    verbose: bool = False,
) -> int:
    """Print raw vs. subtractive 32k token counts and verify all gold quotes against frozen PDFs."""
    root = data_root or data_dir()
    pdf_dir = root / "pdfs"
    tokenizer = _load_tokenizer(DEFAULT_TOKENIZER)
    gold_papers = load_extraction_gold(gold_dir)

    print(
        f"{'Paper':<13} {'Pg':>3} {'ToC':>3} {'RawTok':>7} {'NoRefs':>7} {'BodyOnly':>8} "
        f"{'Refs':>6} {'Appdx':>6} {'c/3.2':>7} {'Strat32k':<16} {'Quotes'}"
    )
    print("-" * 102)

    missing_total = 0
    for paper in gold_papers:
        pdf_path = pdf_dir / f"{paper.paper_key}.pdf"
        if not pdf_path.is_file():
            raise FileNotFoundError(f"Missing frozen PDF: {pdf_path}")
        raw_pages, lines, toc = extract_pdf_lines(pdf_path)
        tagged, headings = tag_line_sections(lines)

        raw_tok = _count_tokens("\n\n".join(raw_pages), tokenizer)
        by_role: dict[str, list[str]] = {}
        for _, _, role, text in tagged:
            by_role.setdefault(role, []).append(text)
        role_toks = {
            role: _count_tokens("\n".join(parts), tokenizer) for role, parts in by_role.items()
        }

        tier1 = [(pg, txt) for pg, _, role, txt in tagged if role not in EXCLUDED_TIER1_ROLES]
        tier2 = [(pg, txt) for pg, _, role, txt in tagged if role not in EXCLUDED_TIER2_ROLES]
        tier1_text = "\n".join(txt for _, txt in tier1)
        tier2_text = "\n".join(txt for _, txt in tier2)
        tier1_tok = _count_tokens(tier1_text, tokenizer)
        tier2_tok = _count_tokens(tier2_text, tokenizer)

        if tier1_tok <= budget:
            chosen, chosen_text, strategy = tier1, tier1_text, f"tier1({tier1_tok:,})"
        elif tier2_tok <= budget:
            chosen, chosen_text, strategy = tier2, tier2_text, f"tier2({tier2_tok:,})"
        else:
            chosen, chosen_text, strategy = tier2, tier2_text, f"FALLBACK({tier2_tok:,})"

        by_page: dict[int, str] = {}
        for page_num, text in chosen:
            by_page[page_num] = f"{by_page.get(page_num, '')}\n{text}"

        hits = 0
        misses: list[str] = []
        for field in paper.fields:
            page_text = by_page.get(field.page, "")
            matched = quote_on_page(field.quote, page_text) or (
                squash(field.quote) in squash(page_text)
            )
            hits += int(matched)
            if not matched:
                misses.append(f"{field.field}(p.{field.page})")
                missing_total += 1

        char_est = int(len(chosen_text) / CHARS_PER_TOKEN_DIVISOR)
        refs_tok = role_toks.get("references", 0)
        appdx_tok = role_toks.get("appendix", 0)
        print(
            f"{paper.paper_key:<13} {len(raw_pages):>3} {len(toc):>3} "
            f"{raw_tok:>7,} {tier1_tok:>7,} {tier2_tok:>8,} "
            f"{refs_tok:>6,} {appdx_tok:>6,} {char_est:>7,} "
            f"{strategy:<16} {hits}/{len(paper.fields)}" + (f" MISS={misses}" if misses else "")
        )
        if verbose:
            for page_num, src, role, title in headings:
                print(f"    p.{page_num:>2} [{src:<14}] -> {role:<16} | {title[:70]}")

    return 1 if missing_total else 0


def main() -> None:
    """CLI entry point for the offline PDF section and token-size sanity check."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=int, default=DEFAULT_BODY_TOKEN_BUDGET)
    parser.add_argument("--verbose", action="store_true", help="Print every detected heading.")
    args = parser.parse_args()
    raise SystemExit(run_check(budget=args.budget, verbose=args.verbose))


if __name__ == "__main__":
    main()
