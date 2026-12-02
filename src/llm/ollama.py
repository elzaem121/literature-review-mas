"""Plain HTTP helpers for Ollama's native API and the prompt guard; not an LLM client.

The context check reads each model's `num_ctx` from `/api/show`; the guard compares what a call used
with that `num_ctx`, so a prompt that Ollama silently cut short becomes an error.
"""

import asyncio
import logging
import re
from collections.abc import Iterable, Mapping
from typing import Literal

import requests
from openai import AsyncOpenAI

from src.llm.settings import FULL_BODY_MIN_CONTEXT_LENGTH, get_settings

REQUEST_TIMEOUT_S = 10
OPENAI_SUFFIX = "/v1"
LATEST_TAG = ":latest"
NUM_CTX_PARAMETER = re.compile(r"^num_ctx\s+(\d+)\s*$", re.MULTILINE)
OLLAMA_DEFAULT = "ollama_default"
# English prose holds about 4 characters per token and PDF text fewer; a prompt that Ollama reports
# as fewer tokens than its characters divided by this was cut, whatever count Ollama reports.
MAX_CHARS_PER_TOKEN = 6
MAKE_MODELS_HINT = "make ollama-models WHERE=<local|cluster>"

type ContextLength = int | Literal["ollama_default"]

logger = logging.getLogger(__name__)
_context_lengths: dict[str, ContextLength] = {}


class OllamaCheckError(RuntimeError):
    """Ollama is unreachable, or a configured model is not pulled or cannot answer."""


class OllamaContextError(OllamaCheckError):
    """A configured model sets no `num_ctx`, or one below the minimum."""


class PromptTruncatedError(RuntimeError):
    """A call used so many tokens that Ollama may have cut its prompt short."""


def native_root(base_url: str) -> str:
    """The server root of an OpenAI-compatible base URL: the URL without its trailing `/v1`."""
    return base_url.rstrip("/").removesuffix(OPENAI_SUFFIX)


def check_models(models: Iterable[str], base_url: str) -> dict[str, str]:
    """Return the Ollama digest of each configured model, or fail naming what is wrong."""
    root = native_root(base_url)
    try:
        response = requests.get(f"{root}/api/tags", timeout=REQUEST_TIMEOUT_S)
        response.raise_for_status()
        pulled = {entry["name"]: entry["digest"] for entry in response.json()["models"]}
    except requests.RequestException as exc:
        raise OllamaCheckError(f"Ollama is not reachable at {root}") from exc
    digests: dict[str, str] = {}
    for tag in models:
        name = tag if ":" in tag else f"{tag}{LATEST_TAG}"
        if name not in pulled:
            raise OllamaCheckError(
                f"Ollama model '{tag}' is not pulled (ollama pull {tag}, "
                f"or {MAKE_MODELS_HINT} for a derived model)"
            )
        digests[tag] = pulled[name]
    return digests


def configured_context_length(tag: str, base_url: str) -> ContextLength:
    """The `num_ctx` that the model's Modelfile sets, or "ollama_default" when it sets none."""
    try:
        response = requests.post(
            f"{native_root(base_url)}/api/show", json={"model": tag}, timeout=REQUEST_TIMEOUT_S
        )
    except requests.RequestException as exc:
        raise OllamaCheckError(f"cannot read the settings of Ollama model '{tag}': {exc}") from exc
    if response.status_code >= 400:
        raise OllamaCheckError(
            f"cannot read the settings of Ollama model '{tag}': {error_detail(response)}"
        )
    match = NUM_CTX_PARAMETER.search(response.json().get("parameters") or "")
    return int(match.group(1)) if match else OLLAMA_DEFAULT


def check_context_lengths(
    models: Iterable[str],
    base_url: str,
    minimum: int,
    *,
    model_minimums: Mapping[str, int] | None = None,
) -> dict[str, ContextLength]:
    """Check each model is pulled and sets a `num_ctx` of at least its required minimum."""
    tags = list(models)
    check_models(tags, base_url)
    found: dict[str, ContextLength] = {}
    for tag in tags:
        found[tag] = configured_context_length(tag, base_url)
        required = model_minimums.get(tag, minimum) if model_minimums else minimum
        _require_context_length(tag, found[tag], required)
    _context_lengths.clear()
    _context_lengths.update(found)
    return found


def _require_context_length(tag: str, num_ctx: ContextLength, minimum: int) -> None:
    """Raise when a model's `num_ctx` is unset or below `minimum`; a `minimum` of 0 allows both."""
    if minimum == 0:
        if num_ctx == OLLAMA_DEFAULT:
            logger.warning("Ollama model '%s' sets no num_ctx; the prompt guard is off for it", tag)
        return
    if num_ctx == OLLAMA_DEFAULT:
        raise OllamaContextError(
            f"Ollama model '{tag}' sets no num_ctx; it needs at least {minimum}. "
            f"Run {MAKE_MODELS_HINT}. A server-wide OLLAMA_CONTEXT_LENGTH is not visible to "
            "this check."
        )
    if num_ctx < minimum:
        raise OllamaContextError(
            f"Ollama model '{tag}' has num_ctx {num_ctx}, below {minimum}. Run {MAKE_MODELS_HINT}."
        )


def context_length_for(model: str, base_url: str) -> int | None:
    """The model's checked `num_ctx`, reading it on a miss; None when it sets none (guard off)."""
    if model not in _context_lengths:
        settings = get_settings()
        minimum = settings.min_context_length
        if minimum > 0 and settings.context_full_body and model == settings.extraction_model:
            minimum = max(minimum, FULL_BODY_MIN_CONTEXT_LENGTH)
        check_context_lengths([model], base_url, minimum)
    num_ctx = _context_lengths[model]
    return None if num_ctx == OLLAMA_DEFAULT else num_ctx


def ollama_version(base_url: str) -> str:
    """The Ollama server's version, from `/api/version`."""
    root = native_root(base_url)
    try:
        response = requests.get(f"{root}/api/version", timeout=REQUEST_TIMEOUT_S)
        response.raise_for_status()
        return str(response.json()["version"])
    except (requests.RequestException, KeyError) as exc:
        raise OllamaCheckError(f"cannot read the Ollama version at {root}: {exc}") from exc


def check_prompt_fits(
    role: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    num_ctx: int,
    margin: int,
) -> None:
    """Raise `PromptTruncatedError` when one attempt's tokens reach `num_ctx` minus the margin."""
    if prompt_tokens + completion_tokens >= num_ctx - margin:
        raise PromptTruncatedError(
            f"{role} call to '{model}' used {prompt_tokens} prompt and {completion_tokens} "
            f"completion tokens, within {margin} of num_ctx {num_ctx}; "
            "Ollama may have cut the prompt short"
        )


def check_prompt_not_cut(role: str, model: str, prompt_tokens: int, prompt_chars: int) -> None:
    """Raise when Ollama reports fewer prompt tokens than the message characters can fit in."""
    if prompt_tokens < prompt_chars / MAX_CHARS_PER_TOKEN:
        raise PromptTruncatedError(
            f"{role} call to '{model}' sent {prompt_chars} characters but Ollama reports only "
            f"{prompt_tokens} prompt tokens; Ollama cut the prompt short"
        )


def _message_characters(messages: list[dict]) -> int:
    """The number of characters in the content of all messages."""
    return sum(len(str(message["content"])) for message in messages)


def install_prompt_guard(client: AsyncOpenAI, role: str, base_url: str, margin: int) -> None:
    """Make each call on the client raise `PromptTruncatedError` when its tokens near `num_ctx`."""
    completions = client.chat.completions
    create = completions.create

    async def guarded_create(**kwargs):
        response = await create(**kwargs)
        model = kwargs["model"]
        num_ctx = await asyncio.to_thread(context_length_for, model, base_url)
        if num_ctx is not None and response.usage is not None:
            usage = response.usage
            check_prompt_fits(
                role, model, usage.prompt_tokens, usage.completion_tokens, num_ctx, margin
            )
            check_prompt_not_cut(
                role, model, usage.prompt_tokens, _message_characters(kwargs["messages"])
            )
        return response

    completions.create = guarded_create


def error_detail(response: requests.Response) -> str:
    """Ollama's own error message from an error response, else the status code."""
    try:
        return str(response.json()["error"])
    except (ValueError, KeyError, TypeError):
        return f"HTTP {response.status_code}"
