"""Freeze screening-set gold includes, measure 3-tier 32k fit, and write `unseen.json`.

`python -m eval.gold_build.includes_text` downloads any missing screening-set gold-include PDFs
to `EVAL_DATA_DIR/pdfs/<paper_key>.pdf` alongside `pages/<paper_key>.json`, evaluates CR1+CR2's
3-tier subtractive builder (`27_500` / `3.2`), prints the real-world Tier 1/2/3 split, and writes
the 5 unseen papers (`unseen.json`) picked in paper-key order (2 from t1, 2 from t2, 1 from t3).
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from eval.gold_build.extraction_prepare import PDFS, Downloader, freeze_paper
from eval.gold_build.files import write_json
from eval.harness.data_dir import data_dir
from eval.harness.gold import (
    DEFAULT_GOLD_DIR,
    UnseenPaper,
    load_extraction_gold,
    load_pool,
    load_screening_gold,
)
from src.db.records import StoredChunk
from src.llm.settings import get_settings
from src.pipeline.ingestion.chunking import chunk_structured_pages
from src.pipeline.ingestion.pdf import download_pdf, extract_structured_pages
from src.pipeline.retrieval.context import (
    EXCLUDED_TIER2_ROLES,
    ContextTier,
    select_full_body_tier,
)

DEFAULT_UNSEEN_QUOTAS: dict[str, int] = {
    "t1_social_media": 2,
    "t2_llm_mas_eval": 2,
    "t3_mobile_money": 1,
}
TIER3_GATE_RATE = 0.15


@dataclass(frozen=True)
class IncludeFitRecord:
    """One screening-set gold include's download status and 3-tier 32k fit measurement."""

    paper_key: str
    topic_id: str
    pdf_url: str | None
    pdf_sha256: str | None
    in_extraction_gold: bool
    pages: int = 0
    chunks: int = 0
    est_tokens: int = 0
    tier: ContextTier | None = None
    error: str | None = None


@dataclass(frozen=True)
class IncludesFitReport:
    """Summary of all screening-set gold includes, their Tier 1/2/3 split, and unseen pick."""

    records: tuple[IncludeFitRecord, ...]
    unseen: tuple[UnseenPaper, ...]
    tier_counts: dict[str, int]
    available: int
    total: int

    @property
    def tier3_rate(self) -> float:
        """Share of available gold includes that fall back to Tier 3 (`fields`)."""
        return self.tier_counts.get("fields", 0) / self.available if self.available else 0.0


def pick_unseen_papers(
    records: list[IncludeFitRecord],
    quotas: Mapping[str, int] = DEFAULT_UNSEEN_QUOTAS,
) -> list[UnseenPaper]:
    """Pick unseen downloadable gold includes in ascending `paper_key` order per topic quota."""
    eligible = sorted(
        (
            r
            for r in records
            if not r.in_extraction_gold
            and r.error is None
            and r.pdf_url is not None
            and r.pdf_sha256 is not None
        ),
        key=lambda r: (r.topic_id, r.paper_key),
    )
    by_topic: dict[str, list[IncludeFitRecord]] = {}
    for record in eligible:
        by_topic.setdefault(record.topic_id, []).append(record)

    picked: list[UnseenPaper] = []
    for topic_id, count in quotas.items():
        for record in by_topic.get(topic_id, [])[:count]:
            picked.append(
                UnseenPaper(
                    paper_key=record.paper_key,
                    topic_id=record.topic_id,
                    pdf_url=record.pdf_url or "",
                    pdf_sha256=record.pdf_sha256 or "",
                )
            )
    return picked


def freeze_and_measure_includes(
    data_root: Path,
    *,
    gold_dir: Path = DEFAULT_GOLD_DIR,
    download: Downloader = download_pdf,
    quotas: Mapping[str, int] = DEFAULT_UNSEEN_QUOTAS,
    write_unseen: bool = True,
) -> IncludesFitReport:
    """Freeze downloadable gold includes, classify their 32k tier, and pick unseen papers."""
    settings = get_settings()
    screening = load_screening_gold(gold_dir)
    extraction_keys = {paper.paper_key for paper in load_extraction_gold(gold_dir)}
    includes = sorted(
        (r for r in screening if r.in_screening_set and r.decision == "include"),
        key=lambda r: (r.topic_id, r.paper_key),
    )
    topic_ids = sorted({r.topic_id for r in includes})
    pools = {
        (topic_id, paper.paper_key): paper
        for topic_id in topic_ids
        for paper in load_pool(gold_dir, topic_id)
    }

    records: list[IncludeFitRecord] = []
    for item in includes:
        pool_paper = pools[(item.topic_id, item.paper_key)]
        in_gold = item.paper_key in extraction_keys
        if not pool_paper.pdf_url:
            records.append(
                IncludeFitRecord(
                    paper_key=item.paper_key,
                    topic_id=item.topic_id,
                    pdf_url=None,
                    pdf_sha256=None,
                    in_extraction_gold=in_gold,
                    error="no pdf_url",
                )
            )
            continue
        try:
            page_text = freeze_paper(item.paper_key, pool_paper.pdf_url, data_root, download)
            pdf_path = data_root / PDFS / f"{item.paper_key}.pdf"
            structured = extract_structured_pages(pdf_path)
            chunks = chunk_structured_pages(structured)
            if not chunks:
                raise ValueError(f"{item.paper_key}: structured parser produced no chunks")
        except (ValueError, RuntimeError, OSError) as exc:
            records.append(
                IncludeFitRecord(
                    paper_key=item.paper_key,
                    topic_id=item.topic_id,
                    pdf_url=pool_paper.pdf_url,
                    pdf_sha256=None,
                    in_extraction_gold=in_gold,
                    error=str(exc),
                )
            )
            continue

        stored = [
            StoredChunk(c.page, c.ordinal, c.text, c.section_title, c.section_role) for c in chunks
        ]
        tier, selected = select_full_body_tier(
            stored,
            max_tokens=settings.full_body_max_tokens,
            chars_per_token=settings.full_body_chars_per_token,
        )
        measured = (
            selected
            if selected
            else [c for c in stored if c.section_role not in EXCLUDED_TIER2_ROLES] or stored
        )
        est_tokens = int(sum(len(c.text) for c in measured) / settings.full_body_chars_per_token)
        records.append(
            IncludeFitRecord(
                paper_key=item.paper_key,
                topic_id=item.topic_id,
                pdf_url=pool_paper.pdf_url,
                pdf_sha256=page_text.pdf_sha256,
                in_extraction_gold=in_gold,
                pages=len(page_text.pages),
                chunks=len(chunks),
                est_tokens=est_tokens,
                tier=tier,
            )
        )

    unseen = pick_unseen_papers(records, quotas=quotas)
    if write_unseen:
        write_json(gold_dir / "unseen.json", [paper.model_dump(mode="json") for paper in unseen])

    counts = Counter(r.tier for r in records if r.tier is not None)
    tier_counts = {
        "no_refs": counts.get("no_refs", 0),
        "body_only": counts.get("body_only", 0),
        "fields": counts.get("fields", 0),
    }
    return IncludesFitReport(
        records=tuple(records),
        unseen=tuple(unseen),
        tier_counts=tier_counts,
        available=sum(tier_counts.values()),
        total=len(records),
    )


def format_report(report: IncludesFitReport) -> str:
    """Format the per-paper table, Tier 1/2/3 summary, and unseen pick for stdout."""
    unseen_keys = {paper.paper_key for paper in report.unseen}
    lines = [
        f"{'Paper':<14} {'Topic':<16} {'Pg':>3} {'Chunks':>6} {'EstTok':>7} {'Tier':<10} {'Tag'}",
        "-" * 78,
    ]
    for record in report.records:
        tag = (
            "gold"
            if record.in_extraction_gold
            else ("unseen" if record.paper_key in unseen_keys else "")
        )
        if record.error:
            lines.append(
                f"{record.paper_key:<14} {record.topic_id:<16} {'-':>3} {'-':>6} {'-':>7} "
                f"{'UNAVAIL':<10} {record.error}"
            )
            continue
        lines.append(
            f"{record.paper_key:<14} {record.topic_id:<16} {record.pages:>3} "
            f"{record.chunks:>6} {record.est_tokens:>7,} {record.tier or '-':<10} {tag}"
        )
    lines.append("-" * 78)
    avail = report.available
    t1 = report.tier_counts["no_refs"]
    t2 = report.tier_counts["body_only"]
    t3 = report.tier_counts["fields"]
    fit_total = t1 + t2
    pct = (lambda n: f"{100 * n / avail:.1f}%") if avail else (lambda _: "0.0%")
    lines.append(
        f"Available PDFs: {avail}/{report.total} | "
        f"Fit 32k (Tier 1+2): {fit_total}/{avail} ({pct(fit_total)}) | "
        f"Tier 1 no_refs: {t1} ({pct(t1)}), Tier 2 body_only: {t2} ({pct(t2)}), "
        f"Tier 3 fields: {t3} ({pct(t3)})"
    )
    gate = "TRIGGERED (>= 15%)" if report.tier3_rate >= TIER3_GATE_RATE else "NOT triggered (< 15%)"
    lines.append(f"Step R2 CR-R2/CR-R3 gate: {gate}")
    lines.append(
        "Unseen pick ("
        + str(len(report.unseen))
        + "): "
        + ", ".join(f"{p.paper_key} ({p.topic_id})" for p in report.unseen)
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for freezing screening-set gold includes and reporting 32k fit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-write-unseen",
        action="store_true",
        help="Report fit rates without writing `unseen.json`.",
    )
    args = parser.parse_args(argv)
    report = freeze_and_measure_includes(
        data_dir(),
        gold_dir=DEFAULT_GOLD_DIR,
        write_unseen=not args.no_write_unseen,
    )
    print(format_report(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
