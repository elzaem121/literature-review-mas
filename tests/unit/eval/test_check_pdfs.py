"""Stage attribution of the BG3 PDF check, with the downloader and the OpenAlex lookup stubbed."""

from pathlib import Path

import pytest

from eval.gold_build import check_pdfs
from eval.gold_build.check_pdfs import PdfCheck, check_paper, summarize


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """`routes` maps a URL to how it downloads; `candidates` is the OpenAlex lookup result."""

    class Web:
        routes: dict[str, str] = {}
        candidates: list[str] = []
        downloaded: list[str] = []

    state = Web()
    state.routes, state.candidates, state.downloaded = {}, [], []

    def fake_download(url, path):
        state.downloaded.append(url)
        return state.routes.get(url)

    monkeypatch.setenv("OPENALEX_EMAIL", "test@example.org")
    monkeypatch.setattr(check_pdfs, "download_pdf_via", fake_download)
    monkeypatch.setattr(check_pdfs, "get_openalex_pdf_candidates", lambda *a, **k: state.candidates)
    return state


def _check(tmp_path: Path, pdf_url: str | None = "https://a.org/p") -> PdfCheck:
    return check_paper("k", "t1", openalex_id="W1", doi="10.1/a", pdf_url=pdf_url, workdir=tmp_path)


def test_a_working_primary_url_is_primary_ok(web, tmp_path: Path):
    web.routes = {"https://a.org/p": "direct"}

    assert _check(tmp_path).stage == "primary_ok"
    assert web.downloaded == ["https://a.org/p"]


def test_a_primary_page_with_citation_pdf_url_counts_as_citation_rescue(web, tmp_path: Path):
    web.routes = {"https://a.org/p": "citation_pdf_url"}

    assert _check(tmp_path).stage == "citation_pdf_url_rescued"


def test_a_direct_fallback_location_is_a_location_rescue_and_skips_the_primary_url(
    web, tmp_path: Path
):
    web.candidates = ["https://a.org/p", "https://b.org/x.pdf"]
    web.routes = {"https://b.org/x.pdf": "direct"}

    result = _check(tmp_path)

    assert (result.stage, result.url) == ("fallback_locations_rescued", "https://b.org/x.pdf")
    assert web.downloaded == ["https://a.org/p", "https://b.org/x.pdf"]


def test_a_fallback_landing_page_with_citation_pdf_url_is_a_citation_rescue(web, tmp_path: Path):
    web.candidates = ["https://b.org/landing"]
    web.routes = {"https://b.org/landing": "citation_pdf_url"}

    assert _check(tmp_path).stage == "citation_pdf_url_rescued"


def test_only_five_fallbacks_are_tried_and_no_primary_url_is_allowed(web, tmp_path: Path):
    web.candidates = [f"https://b.org/{i}" for i in range(9)]

    result = _check(tmp_path, pdf_url=None)

    assert result.stage == "failed"
    assert web.downloaded == web.candidates[:5]


def test_the_summary_counts_each_stage_and_the_retrievable_total():
    checks = [
        PdfCheck("a", "t1", "primary_ok", "u"),
        PdfCheck("b", "t1", "primary_ok", "u"),
        PdfCheck("c", "t2", "fallback_locations_rescued", "u"),
        PdfCheck("d", "t2", "failed", None),
    ]

    assert summarize(checks) == {
        "primary_ok": 2,
        "fallback_locations_rescued": 1,
        "citation_pdf_url_rescued": 0,
        "failed": 1,
        "retrievable": 3,
        "total": 4,
    }
