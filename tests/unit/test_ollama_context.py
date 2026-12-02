from typing import Any

import pytest
import requests

from src.llm import ollama
from src.llm.ollama import (
    OllamaCheckError,
    OllamaContextError,
    PromptTruncatedError,
    check_context_lengths,
    check_prompt_fits,
    check_prompt_not_cut,
    context_length_for,
    ollama_version,
)
from src.llm.settings import get_settings

BASE_URL = "http://localhost:11434/v1"
MODEL = "qwen2.5-coder:7b-ctx16k"


class FakeResponse:
    def __init__(self, payload: Any, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self) -> Any:
        return self._payload


@pytest.fixture(autouse=True)
def empty_cache():
    ollama._context_lengths.clear()
    yield
    ollama._context_lengths.clear()


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """An Ollama that serves the given models; each maps a tag to its `parameters` text."""
    parameters: dict[str, str] = {MODEL: "num_ctx                        16384"}

    def get(url: str, timeout: float) -> FakeResponse:
        if url.endswith("/api/version"):
            return FakeResponse({"version": "0.9.9"})
        return FakeResponse({"models": [{"name": tag, "digest": "d"} for tag in parameters]})

    def post(url: str, json: dict[str, Any], timeout: float) -> FakeResponse:
        return FakeResponse({"parameters": parameters[json["model"]]})

    monkeypatch.setattr(ollama.requests, "get", get)
    monkeypatch.setattr(ollama.requests, "post", post)
    return parameters


def test_a_model_with_a_large_enough_num_ctx_passes_and_is_returned(server: dict[str, str]):
    assert check_context_lengths([MODEL], BASE_URL, 16384) == {MODEL: 16384}


def test_model_minimums_requires_32k_for_extraction_while_allowing_16k_for_other_models(
    server: dict[str, str],
):
    server["qwen3.6:27b-ctx32k"] = "num_ctx 32768"
    assert check_context_lengths(
        [MODEL, "qwen3.6:27b-ctx32k"],
        BASE_URL,
        16384,
        model_minimums={"qwen3.6:27b-ctx32k": 32768},
    ) == {MODEL: 16384, "qwen3.6:27b-ctx32k": 32768}

    server["qwen3.6:27b-ctx16k"] = "num_ctx 16384"
    with pytest.raises(OllamaContextError, match="has num_ctx 16384, below 32768"):
        check_context_lengths(
            [MODEL, "qwen3.6:27b-ctx16k"],
            BASE_URL,
            16384,
            model_minimums={"qwen3.6:27b-ctx16k": 32768},
        )


def test_a_model_without_num_ctx_is_refused_with_the_server_wide_setting_noted(
    server: dict[str, str],
):
    server["qwen2.5-coder:7b"] = "stop <|im_end|>"

    with pytest.raises(OllamaContextError) as error:
        check_context_lengths(["qwen2.5-coder:7b"], BASE_URL, 16384)

    assert str(error.value) == (
        "Ollama model 'qwen2.5-coder:7b' sets no num_ctx; it needs at least 16384. "
        "Run make ollama-models WHERE=<local|cluster>. "
        "A server-wide OLLAMA_CONTEXT_LENGTH is not visible to this check."
    )


def test_a_model_with_a_num_ctx_below_the_minimum_is_refused(server: dict[str, str]):
    server[MODEL] = "num_ctx 2048"

    with pytest.raises(OllamaContextError) as error:
        check_context_lengths([MODEL], BASE_URL, 16384)

    assert str(error.value) == (
        f"Ollama model '{MODEL}' has num_ctx 2048, below 16384. "
        "Run make ollama-models WHERE=<local|cluster>."
    )


def test_a_model_that_is_not_pulled_is_named_before_any_num_ctx_is_read(
    server: dict[str, str], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(ollama.requests, "post", lambda *a, **k: pytest.fail("read num_ctx"))

    with pytest.raises(OllamaCheckError) as error:
        check_context_lengths([MODEL, "mistral:7b"], BASE_URL, 16384)

    assert str(error.value) == (
        "Ollama model 'mistral:7b' is not pulled (ollama pull mistral:7b, "
        "or make ollama-models WHERE=<local|cluster> for a derived model)"
    )


def test_an_unreachable_server_is_reported_with_its_url(monkeypatch: pytest.MonkeyPatch):
    def get(url: str, timeout: float) -> FakeResponse:
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(ollama.requests, "get", get)

    with pytest.raises(OllamaCheckError, match="Ollama is not reachable at http://localhost:11434"):
        check_context_lengths([MODEL], BASE_URL, 16384)


def test_a_minimum_of_zero_turns_the_check_off_and_the_guard_off_for_an_unset_model(
    server: dict[str, str], caplog: pytest.LogCaptureFixture
):
    server["qwen2.5-coder:7b"] = ""

    found = check_context_lengths(["qwen2.5-coder:7b", MODEL], BASE_URL, 0)

    assert found == {"qwen2.5-coder:7b": "ollama_default", MODEL: 16384}
    assert context_length_for("qwen2.5-coder:7b", BASE_URL) is None
    assert context_length_for(MODEL, BASE_URL) == 16384
    assert [r.getMessage() for r in caplog.records].count(
        "Ollama model 'qwen2.5-coder:7b' sets no num_ctx; the prompt guard is off for it"
    ) == 1


def test_a_later_check_replaces_the_cached_lengths(server: dict[str, str]):
    server["other:1b"] = "num_ctx 32768"
    check_context_lengths([MODEL], BASE_URL, 16384)

    check_context_lengths(["other:1b"], BASE_URL, 16384)

    assert ollama._context_lengths == {"other:1b": 32768}


def test_the_context_length_is_read_on_a_miss_with_the_configured_minimum(
    server: dict[str, str],
):
    assert get_settings().min_context_length == 16384
    assert context_length_for(MODEL, BASE_URL) == 16384

    server[MODEL] = "num_ctx 2048"  # not read again: the cache answers
    assert context_length_for(MODEL, BASE_URL) == 16384


def test_a_miss_for_a_model_below_the_minimum_raises(server: dict[str, str]):
    server[MODEL] = "num_ctx 2048"

    with pytest.raises(OllamaContextError):
        context_length_for(MODEL, BASE_URL)


def test_the_version_comes_from_the_version_endpoint(server: dict[str, str]):
    assert ollama_version(BASE_URL) == "0.9.9"


def test_an_unreadable_version_is_reported(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(ollama.requests, "get", lambda url, timeout: FakeResponse({}, 200))

    with pytest.raises(OllamaCheckError, match="cannot read the Ollama version"):
        ollama_version(BASE_URL)


@pytest.mark.parametrize(
    ("prompt", "completion", "raises"),
    [(1000, 99, False), (1000, 100, True), (1200, 0, True), (100, 0, False)],
)
def test_the_prompt_fits_below_num_ctx_minus_the_margin(prompt: int, completion: int, raises: bool):
    if raises:
        with pytest.raises(PromptTruncatedError, match="extraction call to 'm'.*num_ctx 1356"):
            check_prompt_fits("extraction", "m", prompt, completion, 1356, 256)
    else:
        check_prompt_fits("extraction", "m", prompt, completion, 1356, 256)


@pytest.mark.parametrize(
    ("reported", "characters", "raises"),
    [(8194, 107_800, True), (8194, 49_164, False), (8194, 49_170, True), (8194, 32_000, False)],
)
def test_a_count_below_the_characters_over_six_means_the_prompt_was_cut(
    reported: int, characters: int, raises: bool
):
    if raises:
        with pytest.raises(PromptTruncatedError, match=f"sent {characters} characters.*{reported}"):
            check_prompt_not_cut("extraction", "m", reported, characters)
    else:
        check_prompt_not_cut("extraction", "m", reported, characters)
