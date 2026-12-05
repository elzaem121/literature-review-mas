"""The cluster judge client. Judges are eval-only: nothing here is reached through `get_llm`."""

from typing import Protocol

import instructor
from instructor.core.exceptions import InstructorRetryException
from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from eval.harness.ollama_models import identity
from src.llm.ollama import (
    PromptTruncatedError,
    check_context_lengths,
    check_models,
    install_prompt_guard,
    ollama_version,
)
from src.llm.settings import FULL_BODY_MIN_CONTEXT_LENGTH, get_settings

OLLAMA_API_KEY = "local-ollama-key"
JUDGE_ROLE = "judge"
# One retry of a verdict that fails JSON validation; more would hide a judge that cannot follow it.
JUDGE_MAX_RETRIES = 1
# A verdict is a few dozen tokens; a longer answer is a judge that is not answering (gpt-oss at its
# default reasoning effort spent 8,794 tokens on one item), and counts as a format failure.
JUDGE_MAX_TOKENS = 2048
# Models that reason before answering, and the effort they get; others are sent no such option.
REASONING_EFFORT = {
    "gpt-oss:20b-ctx16k": "low",
    "gpt-oss:20b-ctx32k": "low",
}
# Judge ID (used in paths) -> Ollama tag, in the order they are tried (`phase2b.md` S3).
CLUSTER_JUDGES = {
    "gpt-oss-20b-ctx16k": "gpt-oss:20b-ctx16k",
    "gpt-oss-20b-ctx32k": "gpt-oss:20b-ctx32k",
    "phi4-14b-ctx16k": "phi4:14b-ctx16k",
}


class Judge(Protocol):
    """What the judge step needs from a judge: its model tag, identity and one answer call."""

    tag: str
    identity: str

    async def judge[T: BaseModel](self, system: str, user: str, schema: type[T]) -> T | None:
        """Answer one call with a `schema` verdict, or None when the answer fails validation."""
        ...


class OllamaJudge:
    """A judge model on the cluster's Ollama; `check` must run before the first call."""

    def __init__(self, tag: str, base_url: str) -> None:
        self.tag = tag
        self.base_url = base_url
        self.identity = ""
        self.ollama_version = ""
        effort = REASONING_EFFORT.get(tag)
        self._options = {"reasoning_effort": effort} if effort else {}
        client = AsyncOpenAI(base_url=base_url, api_key=OLLAMA_API_KEY)
        install_prompt_guard(client, JUDGE_ROLE, base_url, get_settings().truncation_margin_tokens)
        self._llm = instructor.from_openai(client, mode=instructor.Mode.JSON)

    def check(self) -> None:
        """Check the model is pulled with a large `num_ctx`; read its identity and the version."""
        minimum = get_settings().min_context_length
        if minimum > 0 and self.tag.endswith("-ctx32k"):
            minimum = max(minimum, FULL_BODY_MIN_CONTEXT_LENGTH)
        check_context_lengths([self.tag], self.base_url, minimum)
        digests = check_models([self.tag], self.base_url)
        self.identity = identity(self.tag, digests)
        self.ollama_version = ollama_version(self.base_url)

    async def judge_with_usage[T: BaseModel](
        self, system: str, user: str, schema: type[T]
    ) -> tuple[T | None, int, int]:
        """Like `judge`, plus the prompt and completion tokens Ollama reports (0 on a failure)."""
        try:
            result, completion = await self._llm.chat.completions.create_with_completion(
                model=self.tag,
                response_model=schema,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0,
                max_tokens=JUDGE_MAX_TOKENS,
                max_retries=JUDGE_MAX_RETRIES,
                **self._options,
            )
        except InstructorRetryException as exc:
            if isinstance(exc.__cause__, PromptTruncatedError):
                raise exc.__cause__ from exc
            if isinstance(exc.__cause__, ValueError):  # a ValidationError or invalid JSON
                return None, 0, 0
            raise
        except ValidationError:
            return None, 0, 0
        usage = completion.usage
        return result, usage.prompt_tokens, usage.completion_tokens

    async def judge[T: BaseModel](self, system: str, user: str, schema: type[T]) -> T | None:
        """Answer one call at temperature 0; None if the answer fails validation after one retry."""
        try:
            return await self._llm.chat.completions.create(
                model=self.tag,
                response_model=schema,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0,
                max_tokens=JUDGE_MAX_TOKENS,
                max_retries=JUDGE_MAX_RETRIES,
                **self._options,
            )
        except InstructorRetryException as exc:
            if isinstance(exc.__cause__, PromptTruncatedError):
                raise exc.__cause__ from exc
            if isinstance(exc.__cause__, ValueError):  # a ValidationError or invalid JSON
                return None
            raise
        except ValidationError:
            return None
