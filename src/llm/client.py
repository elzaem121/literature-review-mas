"""The only place LLM and embedding clients are built."""

from collections.abc import Awaitable, Callable
from functools import lru_cache
from typing import Any

import instructor
from instructor.core.client import AsyncInstructor
from instructor.core.exceptions import InstructorRetryException
from openai import AsyncOpenAI

from src.llm.fake import FakeEmbedder, FakeLLM, get_fake_answers
from src.llm.ollama import PromptTruncatedError, install_prompt_guard
from src.llm.settings import get_settings
from src.llm.tracing import maybe_wrap_openai

WIRED_ROLES = ("search", "screening", "extraction")
OLLAMA_API_KEY = "local-ollama-key"
SDK_MAX_RETRIES = 3
INSTRUCTOR_MAX_RETRIES = 2


def get_llm(role: str, *, guard: bool = True) -> AsyncInstructor | FakeLLM:
    """Return the Instructor-patched async client for a role (unknown roles raise).

    On the local profile, `guard` makes a call raise `PromptTruncatedError` when its tokens reach
    the model's `num_ctx` minus the margin.
    """
    if role not in WIRED_ROLES:
        raise ValueError(f"Unknown LLM role '{role}'; expected one of {WIRED_ROLES}")
    settings = get_settings()
    if settings.profile == "test":
        return FakeLLM(get_fake_answers())
    client = AsyncOpenAI(
        base_url=settings.ollama_base_url, api_key=OLLAMA_API_KEY, max_retries=SDK_MAX_RETRIES
    )
    client = maybe_wrap_openai(client)
    if guard:
        install_prompt_guard(
            client, role, settings.ollama_base_url, settings.truncation_margin_tokens
        )
    llm = instructor.from_openai(client, mode=instructor.Mode.JSON)
    llm.create = _with_retries(llm.create)
    return llm


def _with_retries(create: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """Wrap Instructor's `create` with the retry count; a tripped guard re-raises as itself."""

    async def create_with_retries(**kwargs: Any) -> Any:
        try:
            return await create(max_retries=INSTRUCTOR_MAX_RETRIES, **kwargs)
        except InstructorRetryException as exc:
            if isinstance(exc.__cause__, PromptTruncatedError):
                raise exc.__cause__ from exc
            raise

    return create_with_retries


def get_embedder() -> Any:
    """Return the embedder: MiniLM in-process on `local`, a deterministic fake on `test`."""
    settings = get_settings()
    if settings.profile == "test":
        return FakeEmbedder()
    return _load_sentence_transformer(settings.embedding_model)


@lru_cache
def _load_sentence_transformer(model_name: str) -> Any:
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)
