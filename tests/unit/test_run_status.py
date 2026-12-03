import asyncio

import pytest
import requests

from src.db.models import Run
from src.db.repository import normalize_doi
from src.llm.prompts import extraction, screening, search


@pytest.fixture
def api():
    """The API module; imported after the test profile is set, since import reads the settings."""
    from src.api import main

    return main


def _run(status: str, **result) -> Run:
    return Run(
        status=status,
        current_step="screening",
        status_message="Screening papers",
        result={"provenance": {}, **result},
    )


@pytest.mark.parametrize("status", ["pending", "running"])
def test_unfinished_runs_report_their_stored_step_and_partial_payload(api, status: str):
    run = _run(status, raw_papers_count=5)

    response = api.compose_status(run)

    assert (response.current_step, response.status_message) == ("screening", "Screening papers")
    assert response.raw_papers_count == 5
    assert response.screening_results is None


def _pending_run(api, monkeypatch: pytest.MonkeyPatch, profile: str):
    """Switch to `profile` and store a pending run; return the repository and the run id."""
    from src.db.repository import get_repository
    from src.llm.settings import get_settings

    monkeypatch.setenv("PROFILE", profile)
    get_settings.cache_clear()
    repository = get_repository()
    return repository, repository.create_run("question", {}, {"profile": profile})


def test_a_failed_context_check_ends_the_run_failed_with_its_message(
    api, monkeypatch: pytest.MonkeyPatch
):
    from src.llm.ollama import OllamaContextError

    def refuse(models: list[str], base_url: str, minimum: int, *, model_minimums=None):
        raise OllamaContextError("Ollama model 'm' has num_ctx 2048, below 16384.")

    monkeypatch.setattr(api, "check_context_lengths", refuse)
    repository, run_id = _pending_run(api, monkeypatch, "local")

    asyncio.run(api.run_graph_in_background(run_id, {"status_message": "start"}))

    run = repository.get_run(run_id)
    assert run.status == "failed"
    assert run.status_message == "Pipeline failed: Ollama model 'm' has num_ctx 2048, below 16384."


def test_context_full_body_requires_32k_for_extraction_model_at_run_start(
    api, monkeypatch: pytest.MonkeyPatch
):
    seen: dict = {}

    def capture(models, base_url, minimum, *, model_minimums=None):
        seen.update(models=models, minimum=minimum, model_minimums=model_minimums)
        return dict.fromkeys(models, 32768)

    async def no_steps(initial_state):
        return
        yield

    monkeypatch.setenv("CONTEXT_FULL_BODY", "true")
    monkeypatch.setenv("EXTRACTION_MODEL", "qwen3.6:27b-ctx32k")
    monkeypatch.setattr(api, "check_context_lengths", capture)
    monkeypatch.setattr(api.workflow_app, "astream", no_steps)
    repository, run_id = _pending_run(api, monkeypatch, "local")

    asyncio.run(api.run_graph_in_background(run_id, {"status_message": "start"}))

    assert repository.get_run(run_id).status == "completed"
    assert seen["minimum"] == 16384
    assert seen["model_minimums"] == {"qwen3.6:27b-ctx32k": 32768}


def test_the_test_profile_makes_no_http_call_to_check_the_context(
    api, monkeypatch: pytest.MonkeyPatch
):
    def fail(*args, **kwargs):
        pytest.fail("the test profile must not call Ollama")

    async def no_steps(initial_state):
        return
        yield

    monkeypatch.setattr(requests, "get", fail)
    monkeypatch.setattr(requests, "post", fail)
    monkeypatch.setattr(api.workflow_app, "astream", no_steps)
    repository, run_id = _pending_run(api, monkeypatch, "test")

    asyncio.run(api.run_graph_in_background(run_id, {"status_message": "start"}))

    assert repository.get_run(run_id).status == "completed"


def test_status_returns_the_provenance_stored_on_the_run(api):
    run = _run("running")
    run.result["provenance"] = {"profile": "test"}

    assert api.compose_status(run).provenance == {"profile": "test"}


def test_completed_run_returns_the_full_payload(api):
    run = _run(
        "completed",
        raw_papers_count=5,
        screening_results={"included_papers": [{"paper": {"title": "A"}}]},
        extracted_papers=[{"paper": {"title": "A"}}],
    )

    response = api.compose_status(run)

    assert response.current_step == "completed"
    assert len(response.screening_results.included_papers) == 1
    assert response.extracted_papers == [{"paper": {"title": "A"}}]


def test_failed_run_reports_error_with_the_stored_message(api):
    run = _run("failed")
    run.status_message = "Pipeline failed: boom"

    response = api.compose_status(run)

    assert (response.current_step, response.status_message) == ("error", "Pipeline failed: boom")


def test_interrupted_run_tells_the_user_to_start_a_new_run(api):
    response = api.compose_status(_run("interrupted"))

    assert response.current_step == "interrupted"
    assert response.status_message == api.INTERRUPTED_MESSAGE
    assert "start a new run" in api.INTERRUPTED_MESSAGE


def test_payload_holds_only_the_fields_a_step_produced(api):
    state = {"raw_papers": [{}, {}], "current_step": "search", "status_message": "x"}

    assert api.build_payload(state) == {"raw_papers_count": 2}
    assert api.build_payload({"extracted_papers": []}) == {"extracted_papers": []}


def test_provenance_records_models_prompt_versions_and_profile(api):
    provenance = api.build_provenance()

    assert provenance == {
        "models": {
            "search": "qwen2.5-coder:7b-ctx16k",
            "screening": "qwen2.5-coder:7b-ctx16k",
            "extraction": "qwen3.6:35b-a3b-ctx32k",
        },
        "prompt_versions": {
            "search": search.PROMPT_VERSION,
            "screening": screening.PROMPT_VERSION,
            "extraction": extraction.PROMPT_VERSION,
        },
        "profile": "test",
    }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://doi.org/10.1000/ABC", "10.1000/abc"),
        ("http://doi.org/10.1000/abc", "10.1000/abc"),
        ("https://dx.doi.org/10.1000/abc", "10.1000/abc"),
        ("http://dx.doi.org/10.1000/ABC", "10.1000/abc"),
        ("10.1000/ABC", "10.1000/abc"),
        ("", None),
        (None, None),
    ],
)
def test_normalize_doi(raw: str | None, expected: str | None):
    assert normalize_doi(raw) == expected
