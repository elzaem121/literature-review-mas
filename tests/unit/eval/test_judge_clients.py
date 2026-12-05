import asyncio
from typing import Any

import pytest
from instructor.core.exceptions import InstructorRetryException
from pydantic import BaseModel, ValidationError

from eval.harness import judge_clients
from eval.harness.judge_clients import CLUSTER_JUDGES, REASONING_EFFORT, OllamaJudge
from eval.harness.judge_prompts import CorrectnessVerdict
from src.llm.ollama import PromptTruncatedError


class Completions:
    def __init__(self, outcome: Any) -> None:
        self.outcome = outcome
        self.kwargs: dict[str, Any] = {}

    async def create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class Llm:
    def __init__(self, outcome: Any) -> None:
        self.chat = type("Chat", (), {"completions": Completions(outcome)})()


def judge_with(outcome: Any) -> tuple[OllamaJudge, Completions]:
    judge = OllamaJudge("gpt-oss:20b-ctx16k", "http://localhost:11434/v1")
    judge._llm = Llm(outcome)
    return judge, judge._llm.chat.completions


def retry_error(cause: Exception) -> InstructorRetryException:
    error = InstructorRetryException(n_attempts=2, total_usage=0)
    error.__cause__ = cause
    return error


def ask(judge: OllamaJudge) -> BaseModel | None:
    return asyncio.run(judge.judge("system", "user", CorrectnessVerdict))


def test_a_judge_call_runs_at_temperature_zero_with_one_retry():
    verdict = CorrectnessVerdict(correct="yes", reason="same")
    judge, completions = judge_with(verdict)

    assert ask(judge) == verdict
    assert completions.kwargs["temperature"] == 0
    assert completions.kwargs["max_retries"] == 1
    assert completions.kwargs["max_tokens"] == 2048
    assert completions.kwargs["reasoning_effort"] == "low"
    assert completions.kwargs["model"] == "gpt-oss:20b-ctx16k"
    assert completions.kwargs["response_model"] is CorrectnessVerdict


def test_a_model_that_does_not_reason_is_sent_no_reasoning_effort():
    judge = OllamaJudge("phi4:14b-ctx16k", "http://localhost:11434/v1")
    judge._llm = Llm(CorrectnessVerdict(correct="yes", reason="same"))

    ask(judge)

    assert "reasoning_effort" not in judge._llm.chat.completions.kwargs


def test_an_answer_that_fails_validation_is_a_format_failure_not_an_error():
    try:
        CorrectnessVerdict.model_validate({"correct": "maybe"})
    except ValidationError as exc:
        cause = exc

    assert ask(judge_with(retry_error(cause))[0]) is None


def test_a_tripped_prompt_guard_is_raised_as_itself():
    cause = PromptTruncatedError("cut")

    with pytest.raises(PromptTruncatedError):
        ask(judge_with(retry_error(cause))[0])


def test_any_other_failure_is_not_hidden_as_a_format_failure():
    with pytest.raises(InstructorRetryException):
        ask(judge_with(retry_error(ConnectionError("down")))[0])


def test_gpt_oss_32k_is_registered_with_low_reasoning_and_requires_32k_context(
    monkeypatch: pytest.MonkeyPatch,
):
    assert CLUSTER_JUDGES["gpt-oss-20b-ctx32k"] == "gpt-oss:20b-ctx32k"
    assert REASONING_EFFORT["gpt-oss:20b-ctx32k"] == "low"
    seen: dict[str, Any] = {}

    def fake_check_ctx(models: list[str], base_url: str, minimum: int) -> dict[str, int]:
        seen["models"] = models
        seen["minimum"] = minimum
        return {m: 32768 for m in models}

    monkeypatch.setattr(judge_clients, "check_context_lengths", fake_check_ctx)
    monkeypatch.setattr(judge_clients, "check_models", lambda models, url: {m: "d" for m in models})
    monkeypatch.setattr(judge_clients, "identity", lambda tag, digests: "id32")
    monkeypatch.setattr(judge_clients, "ollama_version", lambda url: "0.40.14")

    judge = OllamaJudge("gpt-oss:20b-ctx32k", "http://localhost:11434/v1")
    judge.check()

    assert seen == {"models": ["gpt-oss:20b-ctx32k"], "minimum": 32768}
    assert judge.identity == "id32"


class Usage:
    prompt_tokens = 120
    completion_tokens = 7


class UsageCompletions(Completions):
    async def create_with_completion(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome, type("Completion", (), {"usage": Usage()})()


def usage_judge(outcome: Any) -> tuple[OllamaJudge, UsageCompletions]:
    judge = OllamaJudge("gpt-oss:20b-ctx32k", "http://localhost:11434/v1")
    completions = UsageCompletions(outcome)
    judge._llm = type("Llm", (), {"chat": type("Chat", (), {"completions": completions})()})()
    return judge, completions


def test_judge_with_usage_returns_the_verdict_and_the_reported_tokens():
    verdict = CorrectnessVerdict(correct="yes", reason="same")
    judge, completions = usage_judge(verdict)

    result = asyncio.run(judge.judge_with_usage("system", "user", CorrectnessVerdict))

    assert result == (verdict, 120, 7)
    assert completions.kwargs["temperature"] == 0
    assert completions.kwargs["reasoning_effort"] == "low"
    assert completions.kwargs["model"] == "gpt-oss:20b-ctx32k"


def test_judge_with_usage_reports_a_format_failure_as_none_and_raises_a_tripped_guard():
    try:
        CorrectnessVerdict.model_validate({"correct": "maybe"})
    except ValidationError as exc:
        cause = exc
    judge, _ = usage_judge(retry_error(cause))
    assert asyncio.run(judge.judge_with_usage("s", "u", CorrectnessVerdict)) == (None, 0, 0)

    guard, _ = usage_judge(retry_error(PromptTruncatedError("cut")))
    with pytest.raises(PromptTruncatedError):
        asyncio.run(guard.judge_with_usage("s", "u", CorrectnessVerdict))
