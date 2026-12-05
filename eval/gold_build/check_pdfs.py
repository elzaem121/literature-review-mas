"""Count how many of the screening-set gold includes the pipeline's PDF code can retrieve (BG3).

`python -m eval.gold_build.check_pdfs` downloads into a fresh temporary directory (never
`EVAL_DATA_DIR/pdfs/`, whose SHA-256s are pinned) in the order of `fetch_pdf`: the paper's own
`pdf_url`, then up to 5 other OpenAlex candidates. Each paper is counted once, by the first stage
that retrieved a PDF whose bytes start with `%PDF-`.
"""

from __future__ import annotations

import argparse
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from eval.harness.gold import DEFAULT_GOLD_DIR, load_pool, load_screening_gold
from src.llm.settings import get_settings
from src.pipeline.ingestion.node import MAX_FALLBACK_CANDIDATES
from src.pipeline.ingestion.pdf import PdfRoute, download_pdf_via, get_openalex_pdf_candidates

Stage = Literal["primary_ok", "fallback_locations_rescued", "citation_pdf_url_rescued", "failed"]
STAGES: tuple[Stage, ...] = (
    "primary_ok",
    "fallback_locations_rescued",
    "citation_pdf_url_rescued",
    "failed",
)
GOAL_ABOVE = 15


@dataclass(frozen=True)
class PdfCheck:
    """One gold include: the stage that retrieved its PDF and the URL that worked."""

    paper_key: str
    topic_id: str
    stage: Stage
    url: str | None


def _stage(route: PdfRoute, *, primary: bool) -> Stage:
    if route == "citation_pdf_url":
        return "citation_pdf_url_rescued"
    return "primary_ok" if primary else "fallback_locations_rescued"


def check_paper(
    paper_key: str,
    topic_id: str,
    *,
    openalex_id: str | None,
    doi: str | None,
    pdf_url: str | None,
    workdir: Path,
) -> PdfCheck:
    """Try the primary URL, then the OpenAlex fallbacks, as `fetch_pdf` does."""
    settings = get_settings()
    target = workdir / f"{paper_key}.pdf"
    tried: list[str] = []
    if pdf_url:
        tried.append(pdf_url)
        route = download_pdf_via(pdf_url, target)
        if route:
            return PdfCheck(paper_key, topic_id, _stage(route, primary=True), pdf_url)
    candidates = get_openalex_pdf_candidates(
        openalex_id, doi, email=settings.openalex_email, api_key=settings.openalex_api_key
    )
    for url in [u for u in candidates if u not in tried][:MAX_FALLBACK_CANDIDATES]:
        route = download_pdf_via(url, target)
        if route:
            return PdfCheck(paper_key, topic_id, _stage(route, primary=False), url)
    return PdfCheck(paper_key, topic_id, "failed", None)


def check_gold_includes(gold_dir: Path = DEFAULT_GOLD_DIR) -> list[PdfCheck]:
    """Check every screening-set gold include in a fresh temporary directory."""
    includes = sorted(
        (
            r
            for r in load_screening_gold(gold_dir)
            if r.in_screening_set and r.decision == "include"
        ),
        key=lambda r: (r.topic_id, r.paper_key),
    )
    pools = {
        (topic_id, paper.paper_key): paper
        for topic_id in {r.topic_id for r in includes}
        for paper in load_pool(gold_dir, topic_id)
    }
    with tempfile.TemporaryDirectory(prefix="check_pdfs_") as tmp:
        checks = []
        for item in includes:
            paper = pools[(item.topic_id, item.paper_key)]
            checks.append(
                check_paper(
                    item.paper_key,
                    item.topic_id,
                    openalex_id=paper.openalex_id,
                    doi=paper.doi,
                    pdf_url=paper.pdf_url,
                    workdir=Path(tmp),
                )
            )
    return checks


def summarize(checks: list[PdfCheck]) -> dict[str, int]:
    """Count papers per stage plus `retrievable` (every stage but `failed`) and `total`."""
    counts = Counter(check.stage for check in checks)
    summary = {stage: counts.get(stage, 0) for stage in STAGES}
    summary["retrievable"] = len(checks) - summary["failed"]
    summary["total"] = len(checks)
    return summary


def main() -> None:
    """Print one line per gold include and the per-stage summary against the `> 15/22` goal."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args()
    checks = check_gold_includes()
    for check in checks:
        print(f"{check.topic_id:<18} {check.paper_key:<14} {check.stage:<28} {check.url or '-'}")
    summary = summarize(checks)
    for stage in STAGES:
        print(f"{stage}: {summary[stage]}")
    verdict = "MET" if summary["retrievable"] > GOAL_ABOVE else "NOT MET"
    print(
        f"retrievable: {summary['retrievable']}/{summary['total']} (goal > {GOAL_ABOVE}): {verdict}"
    )


if __name__ == "__main__":
    main()
