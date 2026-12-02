"""Offline sanity check: `src` PyMuPDF v2 sections, 3-tier 32k fit, and strict `prompt_hit`."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from eval.harness.context import prompt_hit
from eval.harness.data_dir import data_dir
from eval.harness.gold import DEFAULT_GOLD_DIR, load_extraction_gold
from eval.harness.records import ContextBlock
from eval.harness.tokens import DEFAULT_TOKENIZER, _load_tokenizer
from src.db.records import StoredChunk
from src.llm.settings import DEFAULT_FULL_BODY_CHARS_PER_TOKEN, DEFAULT_FULL_BODY_MAX_TOKENS
from src.pipeline.ingestion.chunking import chunk_structured_pages
from src.pipeline.ingestion.pdf import extract_pages_from_pdf, extract_structured_pages
from src.pipeline.retrieval.context import (
    EXCLUDED_TIER1_ROLES,
    EXCLUDED_TIER2_ROLES,
    select_full_body_tier,
)


def _count_tokens(text: str, tokenizer: Any) -> int:
    return len(tokenizer.encode(text, add_special_tokens=False)) if text.strip() else 0


def run_check(
    *,
    data_root: Path | None = None,
    gold_dir: Path = DEFAULT_GOLD_DIR,
    max_tokens: int = DEFAULT_FULL_BODY_MAX_TOKENS,
    chars_per_token: float = DEFAULT_FULL_BODY_CHARS_PER_TOKEN,
    verbose: bool = False,
) -> int:
    """Verify `src` v2 section parsing, 3-tier fit (6/6 Tier 1-2), and strict 29/29 `prompt_hit`."""
    root = data_root or data_dir()
    pdf_dir = root / "pdfs"
    tokenizer = _load_tokenizer(DEFAULT_TOKENIZER)
    gold_papers = load_extraction_gold(gold_dir)

    print(
        f"{'Paper':<13} {'Pg':>3} {'RawTok':>7} {'NoRefs':>7} {'BodyOnly':>8} "
        f"{'Refs':>6} {'Appdx':>6} {'EstTok':>7} {'Tier32k':<18} {'Quotes'}"
    )
    print("-" * 100)

    missing_total = 0
    tier3_count = 0
    for paper in gold_papers:
        pdf_path = pdf_dir / f"{paper.paper_key}.pdf"
        if not pdf_path.is_file():
            raise FileNotFoundError(f"Missing frozen PDF: {pdf_path}")

        raw_pages = extract_pages_from_pdf(pdf_path)
        structured = extract_structured_pages(pdf_path)
        chunks = chunk_structured_pages(structured)
        stored = [
            StoredChunk(c.page, c.ordinal, c.text, c.section_title, c.section_role) for c in chunks
        ]
        tier, selected = select_full_body_tier(
            stored, max_tokens=max_tokens, chars_per_token=chars_per_token
        )
        if tier == "fields":
            tier3_count += 1

        raw_tok = _count_tokens("\n\n".join(raw_pages), tokenizer)
        by_role: dict[str, list[str]] = {}
        for chunk in stored:
            by_role.setdefault(chunk.section_role or "none", []).append(chunk.text)
        role_toks = {
            role: _count_tokens("".join(parts), tokenizer) for role, parts in by_role.items()
        }

        tier1_text = "".join(c.text for c in stored if c.section_role not in EXCLUDED_TIER1_ROLES)
        tier2_text = "".join(c.text for c in stored if c.section_role not in EXCLUDED_TIER2_ROLES)
        tier1_tok = _count_tokens(tier1_text, tokenizer)
        tier2_tok = _count_tokens(tier2_text, tokenizer)

        selected_text = "".join(c.text for c in selected)
        est_tok = int(len(selected_text) / chars_per_token)
        if tier == "no_refs":
            strategy = f"tier1({tier1_tok:,})"
        elif tier == "body_only":
            strategy = f"tier2({tier2_tok:,})"
        else:
            strategy = f"TIER3({tier2_tok:,})"

        blocks = [
            ContextBlock(
                block_id=f"B{number}",
                section="full",
                rank=None,
                page=c.page,
                ordinal=c.ordinal,
                text=c.text,
                section_title=c.section_title,
                section_role=c.section_role,
            )
            for number, c in enumerate(selected, start=1)
        ]

        hits = 0
        misses: list[str] = []
        for field in paper.fields:
            matched = prompt_hit(blocks, field.quote)
            hits += int(matched)
            if not matched:
                misses.append(f"{field.field}(p.{field.page})")
                missing_total += 1

        print(
            f"{paper.paper_key:<13} {len(raw_pages):>3} "
            f"{raw_tok:>7,} {tier1_tok:>7,} {tier2_tok:>8,} "
            f"{role_toks.get('references', 0):>6,} {role_toks.get('appendix', 0):>6,} "
            f"{est_tok:>7,} {strategy:<18} {hits}/{len(paper.fields)}"
            + (f" MISS={misses}" if misses else "")
        )
        if verbose:
            for sp in structured:
                for line in sp.lines:
                    if line.is_heading:
                        print(
                            f"    p.{sp.page:>2} [{line.heading_source:<14}] "
                            f"-> {line.section_role:<16} | {line.section_title[:70]}"
                        )

    return 1 if (missing_total or tier3_count) else 0


def main() -> None:
    """CLI entry point for the offline `src` v2 section and token-size sanity check."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_FULL_BODY_MAX_TOKENS)
    parser.add_argument("--chars-per-token", type=float, default=DEFAULT_FULL_BODY_CHARS_PER_TOKEN)
    parser.add_argument("--verbose", action="store_true", help="Print every detected heading.")
    args = parser.parse_args()
    raise SystemExit(
        run_check(
            max_tokens=args.max_tokens,
            chars_per_token=args.chars_per_token,
            verbose=args.verbose,
        )
    )


if __name__ == "__main__":
    main()
