"""PDF download and OpenAlex candidate lookup, with `requests` stubbed (no network)."""

from pathlib import Path

import pytest
import requests

from src.pipeline.ingestion import pdf
from src.pipeline.ingestion.pdf import (
    MAX_HTML_BYTES,
    MAX_PDF_BYTES,
    download_pdf,
    find_citation_pdf_url,
    get_openalex_pdf_candidates,
    is_cached_pdf,
)

PDF_BYTES = b"%PDF-1.7 body"


class FakeResponse:
    """A streamed `requests` response; `url` is where redirects ended."""

    def __init__(self, body: bytes, content_type: str, url: str, status: int = 200):
        self.content = body
        self.status_code = status
        self.headers = {"Content-Type": content_type}
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, size: int):
        for start in range(0, len(self.content), size):
            yield self.content[start : start + size]


class FakeSession:
    """Serves canned responses by URL and records the URLs requested."""

    def __init__(self, responses: dict[str, FakeResponse]):
        self.responses = responses
        self.requested: list[str] = []
        self.headers: dict[str, str] = {}
        self.max_redirects = 30

    def get(self, url: str, **kwargs):
        self.requested.append(url)
        if url not in self.responses:
            raise requests.ConnectionError(url)
        return self.responses[url]


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch):
    def _serve(responses: dict[str, FakeResponse]) -> FakeSession:
        session = FakeSession(responses)
        monkeypatch.setattr(pdf.requests, "Session", lambda: session)
        return session

    return _serve


def _html(url: str, meta: str = "", **kwargs) -> FakeResponse:
    body = f"<html><head>{meta}</head><body>login</body></html>".encode()
    return FakeResponse(body, "text/html; charset=utf-8", url, **kwargs)


def test_a_real_pdf_is_written_and_the_session_is_capped_and_sends_browser_headers(
    serve, tmp_path: Path
):
    session = serve({"https://a.org/p.pdf": FakeResponse(PDF_BYTES, "application/pdf", "u")})

    assert download_pdf("https://a.org/p.pdf", tmp_path / "p.pdf") is True

    assert (tmp_path / "p.pdf").read_bytes() == PDF_BYTES
    assert session.max_redirects == 5
    assert "application/pdf" in session.headers["Accept"]
    assert session.headers["User-Agent"].startswith("Mozilla/5.0")


def test_a_pdf_content_type_without_the_magic_bytes_is_rejected(serve, tmp_path: Path):
    serve({"https://a.org/p.pdf": FakeResponse(b"<html>nope", "application/pdf", "u")})

    assert download_pdf("https://a.org/p.pdf", tmp_path / "p.pdf") is False
    assert not (tmp_path / "p.pdf").exists()


def test_the_magic_bytes_are_the_five_byte_prefix(tmp_path: Path):
    short, full = tmp_path / "short.pdf", tmp_path / "full.pdf"
    short.write_bytes(b"%PDF")
    full.write_bytes(b"%PDF-1.4")

    assert (is_cached_pdf(short), is_cached_pdf(full)) == (False, True)


def test_a_non_ok_status_or_a_transport_error_fails_without_raising(serve, tmp_path: Path):
    serve({"https://a.org/403": FakeResponse(b"", "text/html", "u", status=403)})

    assert download_pdf("https://a.org/403", tmp_path / "a.pdf") is False
    assert download_pdf("https://a.org/unreachable", tmp_path / "b.pdf") is False


def test_only_http_and_https_urls_are_fetched(serve, tmp_path: Path):
    session = serve({})

    assert download_pdf("file:///etc/passwd", tmp_path / "a.pdf") is False
    assert download_pdf("ftp://a.org/p.pdf", tmp_path / "b.pdf") is False
    assert session.requested == []


def test_the_citation_pdf_url_on_an_html_page_is_followed_once(serve, tmp_path: Path):
    meta = '<meta name="Citation_PDF_URL" content="/files/p.pdf">'
    session = serve(
        {
            "https://pub.org/article": _html("https://pub.org/article", meta),
            "https://pub.org/files/p.pdf": FakeResponse(PDF_BYTES, "application/pdf", "u"),
        }
    )

    assert download_pdf("https://pub.org/article", tmp_path / "p.pdf") is True
    assert session.requested == ["https://pub.org/article", "https://pub.org/files/p.pdf"]


def test_the_follow_up_is_not_followed_again_and_must_be_a_pdf(serve, tmp_path: Path):
    meta = '<meta name="citation_pdf_url" content="https://pub.org/next">'
    session = serve(
        {
            "https://pub.org/article": _html("https://pub.org/article", meta),
            "https://pub.org/next": _html("https://pub.org/next", meta),
        }
    )

    assert download_pdf("https://pub.org/article", tmp_path / "p.pdf") is False
    assert session.requested == ["https://pub.org/article", "https://pub.org/next"]


def test_an_html_page_without_the_meta_tag_fails(serve, tmp_path: Path):
    session = serve({"https://pub.org/a": _html("https://pub.org/a")})

    assert download_pdf("https://pub.org/a", tmp_path / "p.pdf") is False
    assert session.requested == ["https://pub.org/a"]


def test_a_citation_pdf_url_with_a_non_http_scheme_is_ignored():
    html = b'<meta name="citation_pdf_url" content="javascript:alert(1)">'

    assert find_citation_pdf_url(html, "https://pub.org/a") is None
    assert find_citation_pdf_url(
        b"<meta name='citation_pdf_url' content='x.pdf'>", "https://p.org/a/"
    ) == ("https://p.org/a/x.pdf")


def test_an_oversize_html_page_or_pdf_is_rejected(serve, tmp_path: Path):
    big_html = FakeResponse(b"<html>" + b"x" * MAX_HTML_BYTES, "text/html", "u")
    big_pdf = FakeResponse(PDF_BYTES + b"x" * MAX_PDF_BYTES, "application/pdf", "u")
    serve({"https://a.org/h": big_html, "https://a.org/p": big_pdf})

    assert download_pdf("https://a.org/h", tmp_path / "h.pdf") is False
    assert download_pdf("https://a.org/p", tmp_path / "p.pdf") is False


WORK = {
    "best_oa_location": {"pdf_url": "https://best.org/a.pdf"},
    "locations": [
        {"pdf_url": "https://publisher.com/a.pdf", "landing_page_url": "https://publisher.com/a"},
        {"pdf_url": "https://arxiv.org/pdf/1", "landing_page_url": "https://arxiv.org/abs/1"},
        {"pdf_url": "https://best.org/a.pdf", "landing_page_url": None},
        {"pdf_url": "ftp://old.org/a.pdf", "landing_page_url": "https://hal.science/x"},
    ],
    "open_access": {"oa_url": "https://oa.org/a"},
}


class WorkResponse:
    def __init__(self, work: dict | None, status: int = 200):
        self.work, self.status_code = work, status

    def json(self):
        return self.work


def test_candidates_are_ordered_best_location_repositories_first_then_oa_then_landing(
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[tuple[str, dict]] = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return WorkResponse(WORK)

    monkeypatch.setattr(pdf.requests, "get", fake_get)

    candidates = get_openalex_pdf_candidates(
        "https://openalex.org/W1", "10.1/A", email="me@x.org", api_key="k"
    )

    assert candidates == [
        "https://best.org/a.pdf",
        "https://arxiv.org/pdf/1",
        "https://publisher.com/a.pdf",
        "https://oa.org/a",
        "https://publisher.com/a",
        "https://arxiv.org/abs/1",
        "https://hal.science/x",
    ]
    url, kwargs = calls[0]
    assert url == "https://api.openalex.org/works/W1"
    assert kwargs["params"] == {"mailto": "me@x.org"}
    assert kwargs["headers"] == {"Authorization": "Bearer k"}


def test_the_doi_is_the_key_when_there_is_no_openalex_id(monkeypatch: pytest.MonkeyPatch):
    urls: list[str] = []
    monkeypatch.setattr(
        pdf.requests, "get", lambda url, **kw: (urls.append(url), WorkResponse({}))[1]
    )

    assert get_openalex_pdf_candidates(None, "https://doi.org/10.1/A") == []
    assert urls == ["https://api.openalex.org/works/https://doi.org/10.1/a"]
    assert get_openalex_pdf_candidates(None, None) == []


@pytest.mark.parametrize("failure", ["status", "transport"])
def test_a_failed_lookup_returns_no_candidates(monkeypatch: pytest.MonkeyPatch, failure: str):
    def fake_get(url, **kwargs):
        if failure == "transport":
            raise requests.ConnectionError("down")
        return WorkResponse(None, status=404)

    monkeypatch.setattr(pdf.requests, "get", fake_get)

    assert get_openalex_pdf_candidates("W1", None) == []
