"""Unit tests for `eval/gold_build/includes_text.py` (3-tier fit and `unseen.json` pick)."""

import json
from pathlib import Path

import fitz

from eval.gold_build.includes_text import (
    IncludeFitRecord,
    format_report,
    freeze_and_measure_includes,
    pick_unseen_papers,
)
from eval.harness.gold import load_unseen_papers
from src.llm.settings import get_settings


def _write_pdf(path: Path, pages: list[list[tuple[str, float]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    for lines in pages:
        page = doc.new_page()
        y = 50.0
        for text, size in lines:
            page.insert_text((50.0, y), text, fontsize=size)
            y += size * 1.4
    doc.save(path)
    doc.close()


def _write_gold_fixture(tmp_path: Path) -> Path:
    gold_dir = tmp_path / "gold"
    (gold_dir / "t1").mkdir(parents=True)
    (gold_dir / "t2").mkdir(parents=True)
    (gold_dir / "t3").mkdir(parents=True)

    screening = [
        # t1: W10 (gold), W11, W12, W13 (all includes), W14 (exclude)
        *[
            {
                "topic_id": "t1",
                "paper_key": key,
                "in_search_set": True,
                "in_screening_set": True,
                "answers": {},
                "decision": "exclude" if key == "W14" else "include",
            }
            for key in ("W10", "W11", "W12", "W13", "W14")
        ],
        # t2: W20, W21, W22 (W21 has no pdf_url)
        *[
            {
                "topic_id": "t2",
                "paper_key": key,
                "in_search_set": True,
                "in_screening_set": True,
                "answers": {},
                "decision": "include",
            }
            for key in ("W20", "W21", "W22")
        ],
        # t3: W30, W31
        *[
            {
                "topic_id": "t3",
                "paper_key": key,
                "in_search_set": True,
                "in_screening_set": True,
                "answers": {},
                "decision": "include",
            }
            for key in ("W30", "W31")
        ],
    ]
    (gold_dir / "screening.json").write_text(json.dumps(screening), encoding="utf-8")
    (gold_dir / "extraction.json").write_text(
        json.dumps(
            [
                {
                    "paper_key": "W10",
                    "topic_id": "t1",
                    "pdf_url": "https://example.invalid/W10.pdf",
                    "pdf_sha256": "deadbeef",
                    "fields": [],
                }
            ]
        ),
        encoding="utf-8",
    )

    def pool_entry(key: str, has_url: bool = True) -> dict:
        return {
            "paper_key": key,
            "title": f"Title {key}",
            "abstract": "Abstract.",
            "pdf_url": f"https://example.invalid/{key}.pdf" if has_url else None,
            "origin": "search",
        }

    (gold_dir / "t1" / "pool.json").write_text(
        json.dumps([pool_entry(k) for k in ("W10", "W11", "W12", "W13", "W14")]),
        encoding="utf-8",
    )
    (gold_dir / "t2" / "pool.json").write_text(
        json.dumps([pool_entry("W20"), pool_entry("W21", has_url=False), pool_entry("W22")]),
        encoding="utf-8",
    )
    (gold_dir / "t3" / "pool.json").write_text(
        json.dumps([pool_entry("W30"), pool_entry("W31")]),
        encoding="utf-8",
    )
    return gold_dir


def test_pick_unseen_papers_picks_in_paper_key_order_excluding_gold_and_unavailable():
    records = [
        IncludeFitRecord("W10", "t1", "u", "h10", in_extraction_gold=True, tier="no_refs"),
        IncludeFitRecord("W13", "t1", "u", "h13", in_extraction_gold=False, tier="no_refs"),
        IncludeFitRecord("W11", "t1", "u", "h11", in_extraction_gold=False, tier="body_only"),
        IncludeFitRecord("W12", "t1", "u", "h12", in_extraction_gold=False, tier="no_refs"),
        IncludeFitRecord("W20", "t2", "u", None, in_extraction_gold=False, error="download failed"),
        IncludeFitRecord("W22", "t2", "u", "h22", in_extraction_gold=False, tier="no_refs"),
        IncludeFitRecord("W21", "t2", "u", "h21", in_extraction_gold=False, tier="no_refs"),
        IncludeFitRecord("W31", "t3", "u", "h31", in_extraction_gold=False, tier="no_refs"),
        IncludeFitRecord("W30", "t3", "u", "h30", in_extraction_gold=False, tier="fields"),
    ]

    picked = pick_unseen_papers(records, quotas={"t1": 2, "t2": 2, "t3": 1})

    assert [(p.topic_id, p.paper_key, p.pdf_sha256) for p in picked] == [
        ("t1", "W11", "h11"),
        ("t1", "W12", "h12"),
        ("t2", "W21", "h21"),
        ("t2", "W22", "h22"),
        ("t3", "W30", "h30"),
    ]


def test_freeze_and_measure_includes_classifies_all_three_tiers_and_writes_unseen(
    tmp_path: Path, monkeypatch
):
    gold_dir = _write_gold_fixture(tmp_path)
    data_root = tmp_path / "data"
    # Tiny token budget so we can hit Tier 1, Tier 2, and Tier 3 cleanly with small PDFs.
    monkeypatch.setenv("FULL_BODY_MAX_TOKENS", "120")
    monkeypatch.setenv("FULL_BODY_CHARS_PER_TOKEN", "1.0")
    get_settings.cache_clear()

    def fake_download(url: str, output_path: Path) -> bool:
        key = output_path.stem
        if key == "W12":
            # Tier 2: body <= 120 chars, appendix pushes Tier 1 over 120 chars.
            _write_pdf(
                output_path,
                [
                    [
                        ("Abstract", 14.0),
                        ("Short body text.", 10.0),
                        ("References", 14.0),
                        ("Ref line.", 10.0),
                        ("Appendix", 14.0),
                        ("A" * 50, 10.0),
                        ("A" * 50, 10.0),
                        ("A" * 50, 10.0),
                    ]
                ],
            )
            return True
        if key == "W30":
            # Tier 3: body itself exceeds 120 chars.
            _write_pdf(
                output_path,
                [
                    [
                        ("Abstract", 14.0),
                        ("B" * 50, 10.0),
                        ("B" * 50, 10.0),
                        ("B" * 50, 10.0),
                    ]
                ],
            )
            return True
        if key == "W31":
            return False  # simulate failed download
        _write_pdf(output_path, [[("Abstract", 14.0), (f"Short text for {key}.", 10.0)]])
        return True

    report = freeze_and_measure_includes(
        data_root,
        gold_dir=gold_dir,
        download=fake_download,
        quotas={"t1": 2, "t2": 2, "t3": 1},
    )

    assert report.total == 9
    assert report.available == 7  # W21 no pdf_url, W31 download failed
    assert report.tier_counts == {"no_refs": 5, "body_only": 1, "fields": 1}
    assert len(report.unseen) == 5
    assert [p.paper_key for p in report.unseen] == ["W11", "W12", "W20", "W22", "W30"]

    saved = load_unseen_papers(gold_dir)
    assert saved == list(report.unseen)
    for unseen_paper in saved:
        assert (data_root / "pdfs" / f"{unseen_paper.paper_key}.pdf").is_file()
        assert (data_root / "pages" / f"{unseen_paper.paper_key}.json").is_file()

    rendered = format_report(report)
    assert "Fit 32k (Tier 1+2): 6/7" in rendered
    assert "Tier 3 fields: 1" in rendered
    assert "W11 (t1)" in rendered
