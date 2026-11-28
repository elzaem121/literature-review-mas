import asyncio
from typing import Any

import numpy as np
import pytest
from instructor.core.exceptions import InstructorRetryException
from openai.resources.chat.completions import AsyncCompletions
from openai.types.chat import ChatCompletion
from pydantic import BaseModel

from src.llm import ollama
from src.llm.client import (
    INSTRUCTOR_MAX_RETRIES,
    SDK_MAX_RETRIES,
    get_embedder,
    get_llm,
)
from src.llm.ollama import PromptTruncatedError
from src.llm.settings import get_settings
from src.pipeline.screening.screening_schemas import PaperScreeningResult, ScreeningDecision


def test_unknown_role_raises():
    with pytest.raises(ValueError, match="Unknown LLM role 'router'"):
        get_llm("router")


def test_test_profile_returns_the_fake_llm():
    llm = get_llm("screening")
    messages = [{"role": "user", "content": "Abstract: a plain abstract"}]

    result = asyncio.run(
        llm.chat.completions.create(
            model="any",
            response_model=PaperScreeningResult,
            messages=messages,
        )
    )

    assert result.decision == ScreeningDecision.INCLUDE


def test_local_profile_builds_an_ollama_client_with_sdk_retries(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PROFILE", "local")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama.invalid:11434/v1")
    get_settings.cache_clear()

    llm = get_llm("extraction")

    assert llm.client.max_retries == SDK_MAX_RETRIES
    assert str(llm.client.base_url).startswith("http://ollama.invalid:11434/v1")


def test_local_client_applies_the_instructor_retry_count_to_every_call(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("PROFILE", "local")
    get_settings.cache_clear()
    llm = get_llm("search")
    seen: dict = {}

    async def capture(**kwargs):
        seen.update(kwargs)

    llm.create_fn = capture
    asyncio.run(
        llm.chat.completions.create(model="any", response_model=PaperScreeningResult, messages=[])
    )

    assert seen["max_retries"] == INSTRUCTOR_MAX_RETRIES


class Answer(BaseModel):
    value: int


def completion(content: str, prompt_tokens: int, completion_tokens: int) -> ChatCompletion:
    return ChatCompletion.model_validate(
        {
            "id": "c",
            "object": "chat.completion",
            "created": 0,
            "model": "m",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": content},
                }
            ],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        }
    )


class RawOpenAI:
    """Stands in for the SDK's create: answers every call with `answer` and records the calls."""

    def __init__(self) -> None:
        self.answer: tuple[str, int, int] | None = None  # content, prompt and completion tokens
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> ChatCompletion:
        self.calls.append(kwargs)
        assert self.answer is not None
        return completion(*self.answer)  # a new object per call: Instructor edits `usage`


@pytest.fixture
def raw(monkeypatch: pytest.MonkeyPatch) -> RawOpenAI:
    """The local profile with num_ctx 1356 for every model and a margin of 256 (limit 1100)."""
    monkeypatch.setenv("PROFILE", "local")
    get_settings.cache_clear()
    monkeypatch.setattr(ollama, "context_length_for", lambda model, base_url: 1356)
    stand_in = RawOpenAI()
    monkeypatch.setattr(AsyncCompletions, "create", stand_in.create)
    return stand_in


def ask(role: str = "extraction", **kwargs) -> Answer:
    llm = get_llm(role, **kwargs)
    return asyncio.run(
        llm.chat.completions.create(
            model="m", response_model=Answer, messages=[{"role": "user", "content": "q"}]
        )
    )


def test_the_guard_passes_a_call_below_the_limit_and_returns_the_parsed_model(raw):
    raw.answer = ('{"value": 7}', 1000, 99)

    assert ask() == Answer(value=7)


def test_the_guard_raises_when_prompt_plus_output_reach_num_ctx_minus_the_margin(raw):
    raw.answer = ('{"value": 7}', 1000, 100)

    with pytest.raises(PromptTruncatedError, match="extraction call to 'm'"):
        ask()

    assert len(raw.calls) == 1  # a tripped guard is not retried


def test_the_guard_raises_when_the_reported_count_is_far_below_the_characters_sent(
    raw, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(ollama, "context_length_for", lambda model, base_url: 16384)
    # Ollama 0.40.14 reports num_ctx / 2 + 2 for a prompt it cut: below the num_ctx limit.
    raw.answer = ('{"value": 7}', 8194, 5)

    with pytest.raises(PromptTruncatedError, match=r"sent \d+ characters.*only 8194 prompt tokens"):
        asyncio.run(
            get_llm("extraction").chat.completions.create(
                model="m",
                response_model=Answer,
                messages=[{"role": "user", "content": "x" * 107_800}],
            )
        )


def test_a_validation_retry_is_judged_on_each_attempts_own_counts(raw):
    # Three attempts of 600 + 0 tokens add up to 1800, above the 1100 limit, but each is below it.
    raw.answer = ('{"value": "not a number"}', 600, 0)

    with pytest.raises(InstructorRetryException) as error:
        ask()

    assert not isinstance(error.value.__cause__, PromptTruncatedError)
    assert len(raw.calls) == INSTRUCTOR_MAX_RETRIES + 1


def test_without_the_guard_nothing_is_installed(raw, monkeypatch: pytest.MonkeyPatch):
    raw.answer = ('{"value": 7}', 5000, 5000)
    monkeypatch.setattr(ollama, "context_length_for", lambda m, u: pytest.fail("guard ran"))

    assert ask(guard=False) == Answer(value=7)


def test_fake_embedder_is_deterministic_and_normalized():
    embedder = get_embedder()

    first = embedder.encode(["alpha", "beta"], convert_to_numpy=True)
    again = embedder.encode(["alpha"], convert_to_numpy=True)

    assert first.shape == (2, 384)
    assert first.dtype == np.float32
    assert np.allclose(first[0], again[0])
    assert not np.allclose(first[0], first[1])
    assert np.allclose(np.linalg.norm(first, axis=1), 1.0, atol=1e-5)
