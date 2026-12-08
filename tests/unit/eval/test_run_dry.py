"""The whole eval run on the fixture gold set, with the fake LLM, fake embedder and a temp folder.

Every expected number was worked out by hand from the fixture gold (tests/fixtures/eval/gold),
the scripted screening answers below, and the fake extraction answer (limitations "not specified").
"""

import asyncio
import json
import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
import openai
import pytest

from eval.harness import run as run_module
from eval.harness.ollama_models import identity
from eval.harness.run import RunSummary, run_eval
from eval.harness.score import score_run
from src.llm.fake import Messages, get_fake_answers, set_fake_answers
from src.llm.ollama import OllamaCheckError
from src.llm.settings import get_settings
from src.pipeline.screening.screening_schemas import PaperScreeningResult, ScreeningDecision

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "eval"
SEARCH_SIZE = 3
FAIL = "fail"
# Each title's screening answer in the first and the second pass over the screening set.
SCRIPT: dict[str, tuple[str, str]] = {
    "Social Media Use and Everyday Identity Work Among Teenagers": ("include", "include"),
    "Study Two on Group Chats": ("uncertain", "include"),
    "Study Four on Gaming": ("include", "include"),
    "Study Five on Streaming": ("exclude", "exclude"),
    "Study Six on Messaging": (FAIL, FAIL),
    "Online Communities and Young Adults": ("include", "include"),
    "Study Two on Moderation": ("exclude", "exclude"),
    "Study Three on Trust": ("include", "exclude"),
    "Study Four on Support": ("exclude", "exclude"),
    "Study Five on Reputation": ("include", "include"),
}


def script_screening(script: dict[str, tuple[str, str]], failure: Exception | None = None):
    """A fake screener that answers each title as scripted, by how often it was asked before."""
    calls: Counter[str] = Counter()

    def screen(messages: Messages) -> PaperScreeningResult:
        prompt = messages[-1]["content"]
        title = next(title for title in script if f"Title: {title}\n" in prompt)
        answer = script[title][calls[title]]
        calls[title] += 1
        if answer == FAIL:
            raise failure or RuntimeError("Simulated LLM API error")
        return PaperScreeningResult(
            decision=ScreeningDecision(answer),
            confidence_score=8,
            relevance_score=5,
            reasoning=f"Scripted {answer} for {title}.",
        )

    return screen


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    shutil.copytree(FIXTURES, tmp_path / "fx", ignore=shutil.ignore_patterns("runs"))
    return tmp_path / "fx"


@pytest.fixture
def ollama(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """A reachable Ollama that serves every model; the list records what each check asked for."""
    asked: list[list[str]] = []

    def check_models(models: list[str], base_url: str) -> dict[str, str]:
        asked.append(list(models))
        return {model: "sha256:fixture" for model in models}

    monkeypatch.setattr(run_module, "precheck_models", check_models)
    monkeypatch.setattr(run_module, "check_models", check_models)
    monkeypatch.setattr(
        run_module,
        "check_context_lengths",
        lambda models, base_url, minimum, *, model_minimums=None: {
            model: (model_minimums or {}).get(model, minimum) for model in models
        },
    )
    monkeypatch.setattr(run_module, "ollama_version", lambda base_url: "0.9.9")
    return asked


@pytest.fixture(autouse=True)
def scripted_screener(monkeypatch: pytest.MonkeyPatch) -> None:
    set_fake_answers({**get_fake_answers(), PaperScreeningResult: script_screening(SCRIPT)})
    monkeypatch.setattr(
        run_module,
        "tokenizer_prompt_tokens",
        lambda messages, tokenizer_id="": sum(len(m["content"]) for m in messages) // 4,
    )


def run(workspace: Path, *, retrieval_only: bool = False, **options: Any) -> RunSummary:
    return asyncio.run(
        run_eval(
            "phase1",
            workspace / "data",
            gold_dir=workspace / "gold",
            topics_dir=workspace / "topics",
            results_dir=workspace / "results",
            search_size=SEARCH_SIZE,
            retrieval_only=retrieval_only,
            **options,
        )
    )


def read(path: Path) -> Any:
    return json.loads(path.read_text("utf-8"))


def test_a_complete_run_saves_its_outputs_and_the_scored_results(
    workspace: Path, ollama: list[list[str]]
):
    summary = run(workspace)

    assert summary.status == "complete"
    assert re.fullmatch(r"\d{8}T\d{6}-phase1-[0-9a-f]{7,}", summary.run_id)
    run_dir = workspace / "data" / "outputs" / summary.run_id
    assert sorted(path.name for path in run_dir.iterdir()) == [
        "context.json",
        "errors.md",
        "extraction.json",
        "provenance.json",
        "retrieval.json",
        "screening_1.json",
        "screening_2.json",
        "timings.json",
    ]
    assert summary.results_path == workspace / "results" / f"{summary.run_id}.json"
    assert read(summary.results_path)["run_id"] == summary.run_id


def test_a_retrieval_only_run_skips_ollama_and_writes_provenance_retrieval_and_context(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
):
    def fail(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Ollama must not be called in a retrieval-only run")

    monkeypatch.setattr(run_module, "check_context_lengths", fail)
    monkeypatch.setattr(run_module, "precheck_models", fail)
    monkeypatch.setattr(run_module, "check_models", fail)

    summary = run(workspace, retrieval_only=True)

    assert summary.status == "retrieval_only"
    assert summary.results_path is None
    assert not (workspace / "results").exists()
    run_dir = workspace / "data" / "outputs" / summary.run_id
    assert sorted(path.name for path in run_dir.iterdir()) == [
        "context.json",
        "provenance.json",
        "retrieval.json",
    ]
    provenance = read(run_dir / "provenance.json")
    assert provenance["status"] == "retrieval_only"
    assert provenance["ollama_digests"] == {}
    assert provenance["context_length"] is None
    assert provenance["context_settings"] == {
        "context_full_body": True,
        "full_body_max_tokens": 27500,
        "full_body_chars_per_token": 3.2,
        "extraction_reasoning_effort": "none",
        "screening_reasoning_effort": "none",
    }
    context = read(run_dir / "context.json")
    assert sorted(context) == ["WA1", "WB1"]
    assert context["WA1"]["mode"] == "full"
    assert context["WA1"]["tier"] == "no_refs"
    assert context["WA1"]["prompt_tokens"] > 0


def test_the_provenance_records_the_system_and_the_frozen_inputs(
    workspace: Path, ollama: list[list[str]]
):
    summary = run(workspace)

    provenance = read(workspace / "data" / "outputs" / summary.run_id / "provenance.json")
    assert provenance["status"] == "complete"
    assert provenance["incomplete_reason"] is None
    assert provenance["adapter"] == "phase1"
    assert provenance["models"] == {
        "search": "qwen2.5-coder:7b-ctx16k",
        "screening": "qwen2.5-coder:7b-ctx16k",
        "extraction": "qwen3.6:35b-a3b-ctx32k",
    }
    assert provenance["ollama_digests"] == {
        "qwen2.5-coder:7b-ctx16k": "sha256:fixture",
        "qwen3.6:35b-a3b-ctx32k": "sha256:fixture",
    }
    assert provenance["context_length"] == 32768
    assert provenance["context_lengths"] == {
        "qwen2.5-coder:7b-ctx16k": 16384,
        "qwen3.6:35b-a3b-ctx32k": 32768,
    }
    assert provenance["model_identities"] == {
        "qwen2.5-coder:7b-ctx16k": identity("qwen2.5-coder:7b-ctx16k", {}),
        "qwen3.6:35b-a3b-ctx32k": identity("qwen3.6:35b-a3b-ctx32k", {}),
    }
    assert provenance["ollama_version"] == "0.9.9"
    assert provenance["gold_version"] == "gold"
    assert provenance["snapshot_retrieved_at"] == {
        "ta_mini": "2026-11-23T10:00:00Z",
        "tb_mini": "2026-11-23T10:00:00Z",
    }
    assert provenance["git_commit"] == summary.run_id.rsplit("-", 1)[1]
    assert (provenance["chunker_version"], provenance["retrieval_top_k"]) == ("v2", 5)


def test_the_run_prints_its_progress_per_stage(
    workspace: Path, ollama: list[list[str]], capsys: pytest.CaptureFixture[str]
):
    run(workspace)

    lines = capsys.readouterr().out.splitlines()
    stages = [line for line in lines if not line.startswith("screening pass") or "done" in line]
    assert lines[0] == "checking models: qwen2.5-coder:7b-ctx16k, qwen3.6:35b-a3b-ctx32k"
    assert lines[1] == "models ready, context length 32768"
    assert [line for line in lines if line.startswith("screening pass 1/2:")] == [
        "screening pass 1/2: ta_mini, 5 papers",
        "screening pass 1/2: tb_mini, 5 papers",
    ]
    assert (
        len([line for line in stages if re.fullmatch(r"screening pass \d/2 done in \d+ s", line)])
        == 2
    )
    assert any(
        re.fullmatch(r"extraction paper 1/\d+ done: retrieval \d+ s, extraction \d+ s", line)
        for line in lines
    )
    assert lines[-1] == "scoring"


def test_the_models_are_checked_once_before_and_once_after_the_run(
    workspace: Path, ollama: list[list[str]]
):
    run(workspace)

    assert ollama == [
        ["qwen2.5-coder:7b-ctx16k", "qwen3.6:35b-a3b-ctx32k"],
        ["qwen3.6:35b-a3b-ctx32k"],
        ["qwen2.5-coder:7b-ctx16k", "qwen3.6:35b-a3b-ctx32k"],
    ]


def test_the_screening_numbers_match_the_hand_computed_expectation(
    workspace: Path, ollama: list[list[str]]
):
    results = read(run(workspace).results_path)

    ta = results["screening"]["topics"]["ta_mini"]
    assert ta["table"] == {
        "include": {"include": 1, "exclude": 0, "uncertain": 1, "failed": 1},
        "exclude": {"include": 1, "exclude": 0, "uncertain": 0, "failed": 0},
        "uncertain": {"include": 0, "exclude": 1, "uncertain": 0, "failed": 0},
    }
    assert ta["include_recall"] == {"k": 1, "n": 3, "rate": 1 / 3}
    assert ta["hard_errors"] == {"k": 1, "n": 4, "rate": 0.25}
    assert ta["failed"] == 1
    tb = results["screening"]["topics"]["tb_mini"]
    assert tb["include_recall"]["k"] == 2
    assert tb["exclude_recall"] == {"k": 1, "n": 2, "rate": 0.5}
    assert tb["hard_errors"] == {"k": 2, "n": 5, "rate": 0.4}
    pooled = results["screening"]["pooled"]
    assert pooled["include_recall"] == {"k": 3, "n": 6, "rate": 0.5}
    assert pooled["exclude_recall"] == {"k": 1, "n": 3, "rate": 1 / 3}
    assert pooled["hard_errors"] == {"k": 3, "n": 9, "rate": 1 / 3}
    assert pooled["failed"] == 1
    assert pooled["gold_uncertain_outcomes"] == {
        "include": 0,
        "exclude": 1,
        "uncertain": 0,
        "failed": 0,
    }


def test_the_second_screening_pass_gives_the_noise_and_a_failed_call_is_counted(
    workspace: Path, ollama: list[list[str]]
):
    results = read(run(workspace).results_path)

    assert results["noise"] == {"flips_total": 2, "flips_gold_include": 1}
    assert results["failures"] == {"screening_1": 1, "screening_2": 1, "extraction": 0}


def test_search_retrieval_and_extraction_are_scored_on_the_gold_papers(
    workspace: Path, ollama: list[list[str]]
):
    results = read(run(workspace).results_path)

    assert results["search"]["precision_at_10"]["topics"]["ta_mini"] == {
        "k": 2,
        "n": 3,
        "rate": 2 / 3,
    }
    assert results["search"]["precision_at_10"]["topics"]["tb_mini"]["k"] == 1
    # Full-body default sends all non-reference chunks in reading order (`prompt_recall` = 7/7).
    assert results["context"]["prompt_recall"]["pooled"] == {"k": 7, "n": 7, "rate": 1.0}
    found = results["extraction"]["found"]
    assert {name: (v["k"], v["n"]) for name, v in found["fields"].items()} == {
        "method": (1, 1),
        "dataset": (1, 1),
        "task": (1, 1),
        "main_findings": (2, 2),
        "limitations": (0, 2),
    }
    assert found["pooled"] == {"k": 5, "n": 7, "rate": 5 / 7}


def test_the_saved_records_hold_the_chunks_and_the_raw_extraction_output(
    workspace: Path, ollama: list[list[str]]
):
    summary = run(workspace)

    run_dir = workspace / "data" / "outputs" / summary.run_id
    retrieval = read(run_dir / "retrieval.json")
    assert sorted(retrieval) == ["WA1", "WB1"]
    context = read(run_dir / "context.json")
    assert sorted(context) == ["WA1", "WB1"]
    assert context["WA1"]["mode"] == "full" and len(context["WA1"]["blocks"]) > 0
    extraction = read(run_dir / "extraction.json")
    assert extraction["WA1"]["raw"]["paper_type"] == "qualitative interview study"
    assert len(read(run_dir / "screening_1.json")) == 10
    timings = read(run_dir / "timings.json")
    assert timings["screening_papers"] == 10
    assert len(timings["screening_pass_s"]) == 2
    assert sorted(timings["retrieval_s"]) == sorted(timings["extraction_s"]) == ["WA1", "WB1"]


def test_rescoring_the_saved_outputs_reproduces_the_results_file(
    workspace: Path, ollama: list[list[str]]
):
    summary = run(workspace)
    first = summary.results_path.read_bytes()

    score_run(
        workspace / "data" / "outputs" / summary.run_id,
        workspace / "gold",
        workspace / "results",
        search_size=SEARCH_SIZE,
    )

    assert summary.results_path.read_bytes() == first


def test_errors_md_lists_the_wrong_outputs_with_the_models_reasoning(
    workspace: Path, ollama: list[list[str]]
):
    summary = run(workspace)

    errors = (workspace / "data" / "outputs" / summary.run_id / "errors.md").read_text("utf-8")
    assert "Scripted uncertain for Study Two on Group Chats." in errors
    assert "`WA6` (ta_mini) Study Six on Messaging\n  gold `include`, model `failed`" in errors
    assert "`WA4` (ta_mini) Study Four on Gaming\n  gold `exclude`, model `include`" in errors


def test_a_connection_error_during_the_run_makes_it_incomplete_and_unscored(
    workspace: Path, ollama: list[list[str]]
):
    refused = openai.APIConnectionError(request=httpx.Request("POST", "http://localhost/v1"))
    script = {**SCRIPT, "Study Six on Messaging": (FAIL, FAIL)}
    set_fake_answers(
        {**get_fake_answers(), PaperScreeningResult: script_screening(script, refused)}
    )

    summary = run(workspace)

    assert summary.status == "incomplete"
    assert summary.results_path is None
    assert "calls failed on the infrastructure" in summary.incomplete_reason
    assert not (workspace / "results").exists()
    provenance = read(workspace / "data" / "outputs" / summary.run_id / "provenance.json")
    assert provenance["status"] == "incomplete"
    assert provenance["incomplete_reason"] == summary.incomplete_reason


def test_ollama_failing_after_the_run_makes_it_incomplete(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
):
    def precheck_models(models: list[str], base_url: str) -> dict[str, str]:
        return dict.fromkeys(models, "sha256:fixture")

    def check_models(models: list[str], base_url: str) -> dict[str, str]:
        raise OllamaCheckError("Ollama is not reachable at http://localhost:11434")

    monkeypatch.setattr(run_module, "precheck_models", precheck_models)
    monkeypatch.setattr(run_module, "check_models", check_models)
    monkeypatch.setattr(
        run_module,
        "check_context_lengths",
        lambda models, base_url, minimum, *, model_minimums=None: {
            model: (model_minimums or {}).get(model, minimum) for model in models
        },
    )
    monkeypatch.setattr(run_module, "ollama_version", lambda base_url: "0.9.9")

    summary = run(workspace)

    assert summary.status == "incomplete"
    assert summary.incomplete_reason == (
        "the check after the run failed: Ollama is not reachable at http://localhost:11434"
    )
    assert summary.results_path is None


def test_an_unreachable_model_before_the_run_stops_it_without_saving_anything(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
):
    def precheck_models(models: list[str], base_url: str) -> dict[str, str]:
        raise OllamaCheckError("Ollama model 'qwen2.5-coder:7b' is not pulled")

    monkeypatch.setattr(run_module, "precheck_models", precheck_models)
    monkeypatch.setattr(
        run_module,
        "check_context_lengths",
        lambda models, base_url, minimum, *, model_minimums=None: {
            model: (model_minimums or {}).get(model, minimum) for model in models
        },
    )

    with pytest.raises(OllamaCheckError, match="not pulled"):
        run(workspace)

    assert not (workspace / "data" / "outputs").exists()


def test_the_run_refuses_to_touch_the_library(
    workspace: Path, ollama: list[list[str]], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("REPOSITORY_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/unused")
    get_settings.cache_clear()

    with pytest.raises(RuntimeError, match="needs REPOSITORY_BACKEND=memory"):
        run(workspace)

    assert ollama == []


def test_page_text_from_another_pdf_than_the_gold_file_stops_the_run(
    workspace: Path, ollama: list[list[str]]
):
    page_file = workspace / "data" / "pages" / "WA1.json"
    data = read(page_file)
    data["pdf_sha256"] = "0" * 64
    page_file.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="page text of WA1 is from another PDF"):
        run(workspace)


def test_time_guard_stops_extraction_after_a_slow_paper_and_marks_run_incomplete(
    workspace: Path, ollama: list[list[str]], monkeypatch: pytest.MonkeyPatch
):
    from eval.harness.adapters.phase1 import Phase1Adapter

    calls: list[str] = []

    async def slow_extract(self, paper, blocks, topic, *, mode="fields"):
        calls.append(paper["openalex_id"])
        await asyncio.sleep(0.05)
        raise AssertionError("should have been cancelled by time guard")

    monkeypatch.setattr(Phase1Adapter, "extract", slow_extract)

    summary = asyncio.run(
        run_eval(
            "phase1",
            workspace / "data",
            gold_dir=workspace / "gold",
            topics_dir=workspace / "topics",
            results_dir=workspace / "results",
            search_size=SEARCH_SIZE,
            max_extraction_s=0.01,
        )
    )

    assert summary.status == "incomplete"
    assert "time guard tripped on WA1" in (summary.incomplete_reason or "")
    assert summary.results_path is None
    assert calls == ["WA1"]
    run_dir = workspace / "data" / "outputs" / summary.run_id
    extraction = read(run_dir / "extraction.json")
    assert list(extraction) == ["WA1"]
    assert "TimeGuardError" in extraction["WA1"]["error"]


def test_extraction_model_warms_up_after_screening_when_it_differs(
    workspace: Path, ollama: list[list[str]], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("EXTRACTION_MODEL", "other-extractor:27b")
    get_settings.cache_clear()

    summary = run(workspace)

    assert summary.status == "complete"
    assert ollama == [
        ["other-extractor:27b", "qwen2.5-coder:7b-ctx16k"],
        ["other-extractor:27b"],
        ["other-extractor:27b", "qwen2.5-coder:7b-ctx16k"],
    ]


def test_verified_pdf_returns_none_when_absent_path_on_match_and_raises_on_mismatch(
    tmp_path: Path,
):
    import hashlib
    from types import SimpleNamespace

    from eval.harness.run import verified_pdf

    content = b"%PDF-1.4 fake bytes"
    good_hash = hashlib.sha256(content).hexdigest()
    paper = SimpleNamespace(paper_key="W1", pdf_sha256=good_hash)

    assert verified_pdf(tmp_path, paper) is None

    pdf_file = tmp_path / "pdfs" / "W1.pdf"
    pdf_file.parent.mkdir(parents=True)
    pdf_file.write_bytes(content)
    assert verified_pdf(tmp_path, paper) == pdf_file

    bad_paper = SimpleNamespace(paper_key="W1", pdf_sha256="0" * 64)
    with pytest.raises(ValueError, match="PDF of W1 is from another file"):
        verified_pdf(tmp_path, bad_paper)


def test_run_eval_requires_32k_for_extraction_model_when_context_full_body_is_true(
    workspace: Path, ollama: list[list[str]], monkeypatch: pytest.MonkeyPatch
):
    seen: dict[str, Any] = {}

    def capture_ctx(models, base_url, minimum, *, model_minimums=None):
        seen.update(models=models, minimum=minimum, model_minimums=model_minimums)
        return dict.fromkeys(models, 32768)

    monkeypatch.setattr(run_module, "check_context_lengths", capture_ctx)
    monkeypatch.setenv("CONTEXT_FULL_BODY", "true")
    monkeypatch.setenv("EXTRACTION_MODEL", "qwen3.6:27b-ctx32k")
    get_settings.cache_clear()

    summary = run(workspace)

    assert summary.status == "complete"
    assert seen["minimum"] == 16384
    assert seen["model_minimums"] == {"qwen3.6:27b-ctx32k": 32768}
    context = read(workspace / "data" / "outputs" / summary.run_id / "context.json")
    assert context["WA1"]["mode"] == "full"
    assert context["WA1"]["tier"] == "no_refs"


def write_search_judgments(run_dir: Path, decision: str) -> None:
    """Judge every top result of the live search that is not in the gold pool."""
    snapshots = read(run_dir / "search.json")
    topics = {
        topic_id: {
            paper["openalex_id"]: {"decision": decision, "source": "judge"}
            for paper in snapshot["papers"]
        }
        for topic_id, snapshot in snapshots.items()
    }
    (run_dir / "search_judgments.json").write_text(
        json.dumps({"topics": topics, "totals": {}}), encoding="utf-8"
    )


def test_a_run_search_run_saves_the_live_search_and_waits_for_the_search_judge(
    workspace: Path, ollama: list[list[str]], fake_surface: None, capsys: pytest.CaptureFixture[str]
):
    summary = run(workspace, run_search=True)

    run_dir = workspace / "data" / "outputs" / summary.run_id
    assert summary.status == "complete"
    assert summary.results_path is None
    assert f"Next: make eval-search-judge RUN={summary.run_id}" in capsys.readouterr().out
    search = read(run_dir / "search.json")
    assert sorted(search) == ["ta_mini", "tb_mini"]
    assert search["ta_mini"]["search_prompt_version"] == "v1"
    assert search["ta_mini"]["fallback_used"] is False
    assert len(search["ta_mini"]["papers"]) == 5
    timings = read(run_dir / "timings.json")
    assert sorted(timings["search_s"]) == ["ta_mini", "tb_mini"]

    write_search_judgments(run_dir, "include")
    results = score_run(run_dir, workspace / "gold", workspace / "results", search_size=SEARCH_SIZE)

    scored = read(results)
    assert scored["search"]["live"] is True
    assert scored["search"]["precision_at_10"]["pooled"]["n"] == 6
    assert scored["search"]["precision_at_10"]["pooled"]["k"] == 6
    assert scored["latency_budget_s"] > 0


def test_a_default_run_never_touches_live_search(workspace: Path, ollama: list[list[str]]):
    summary = run(workspace)

    run_dir = workspace / "data" / "outputs" / summary.run_id
    assert not (run_dir / "search.json").exists()
    assert read(run_dir / "timings.json")["search_s"] is None
    assert read(summary.results_path)["search"]["live"] is False


def test_a_search_only_run_saves_the_search_and_skips_screening_and_extraction(
    workspace: Path, ollama: list[list[str]], fake_surface: None
):
    summary = run(workspace, search_only=True)

    run_dir = workspace / "data" / "outputs" / summary.run_id
    assert summary.status == "search_only"
    assert sorted(path.name for path in run_dir.iterdir()) == [
        "provenance.json",
        "search.json",
        "timings.json",
    ]
    assert ollama == [["qwen2.5-coder:7b-ctx16k"]] * len(ollama)
    assert read(run_dir / "provenance.json")["status"] == "search_only"

    write_search_judgments(run_dir, "exclude")
    scored = read(score_run(run_dir, workspace / "gold", workspace / "results", search_size=3))
    assert scored["status"] == "search_only"
    assert sorted(scored) == ["provenance", "run_id", "search", "status"]
    # the top result of ta_mini is the gold include WA1 (matched by title); the rest are judged out
    assert scored["search"]["precision_at_10"]["pooled"]["k"] == 1
    assert not (run_dir / "errors.md").exists()


def test_a_search_that_returns_too_few_papers_makes_the_run_incomplete(
    workspace: Path, ollama: list[list[str]], fake_surface: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        "src.pipeline.search.api_client.OpenAlexClient.execute_retrieval",
        lambda self, *args, **kwargs: [],
    )

    summary = run(workspace, search_only=True)

    assert summary.status == "incomplete"
    assert "returned 0 papers, fewer than the top 3" in summary.incomplete_reason
    assert summary.results_path is None


def test_live_search_cannot_be_combined_with_retrieval_only(workspace: Path):
    with pytest.raises(ValueError, match="live search cannot be combined"):
        run(workspace, retrieval_only=True, run_search=True)
