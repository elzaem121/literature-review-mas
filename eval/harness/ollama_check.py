"""Checks against Ollama's native API; this is not an LLM client, it only asks for one token."""

from collections.abc import Iterable

import requests

from src.llm.ollama import OllamaCheckError, check_models, error_detail, native_root

# The first request to a model has to load it into memory, which takes much longer than a listing.
LOAD_TIMEOUT_S = 300
PROBE_PROMPT = "Hello"
INFRASTRUCTURE_ERROR_MARKERS = ("connection error", "timed out", "connection refused")


def precheck_models(models: Iterable[str], base_url: str) -> dict[str, str]:
    """Check the models are pulled, then make each answer a one-token request; return digests."""
    digests = check_models(models, base_url)
    root = native_root(base_url)
    for tag in digests:
        _answer_one_token(root, tag)
    return digests


def _answer_one_token(root: str, tag: str) -> None:
    """Make one model load and generate a single token, so a model that cannot load is caught."""
    try:
        response = requests.post(
            f"{root}/api/generate",
            json={
                "model": tag,
                "prompt": PROBE_PROMPT,
                "stream": False,
                "options": {"num_predict": 1},
            },
            timeout=LOAD_TIMEOUT_S,
        )
    except requests.RequestException as exc:
        raise OllamaCheckError(
            f"Ollama model '{tag}' did not answer a one-token request: {exc}"
        ) from exc
    if response.status_code >= 400:
        raise OllamaCheckError(
            f"Ollama model '{tag}' did not answer a one-token request: {error_detail(response)}"
        )


def is_infrastructure_error(error_text: str) -> bool:
    """Whether a failed call's error text points at Ollama or the network, not at the model."""
    lowered = error_text.lower()
    return any(marker in lowered for marker in INFRASTRUCTURE_ERROR_MARKERS)
