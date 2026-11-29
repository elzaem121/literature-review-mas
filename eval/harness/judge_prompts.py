"""The judge prompts and answer schemas. Changing any of them changes `prompt_sha()`."""

import hashlib
import json
from typing import Literal

from pydantic import BaseModel

PROMPT_VERSION = "v2"

# The labelling guideline (owner decision 2026-11-29). The owner labels by it and the judge prompt
# repeats it word for word, so both apply the same line between supported and partial.
SUPPORTED_RULE = "the chunks state the value, or its meaning is clearly implied by what they say"
PARTIAL_RULE = (
    "reaching the value needs an inference leap, or the value adds a detail (such as a number, "
    "name, scope or qualifier) that the chunks do not give"
)
UNSUPPORTED_RULE = "the chunks do not address the value, or they contradict it"

FAITHFULNESS_SYSTEM_PROMPT = f"""\
You check whether one extracted value is supported by the text chunks it was extracted from.

Rules:
- Judge only from the chunks you are given. The paper's title and the research question are not \
given, and your own knowledge does not count as support.
- "supported": {SUPPORTED_RULE}.
- "partial": {PARTIAL_RULE}.
- "unsupported": {UNSUPPORTED_RULE}.
- Split the value into its atomic claims (numbers, names, populations, measures) and check each \
claim against the chunks. A claim that the chunks clearly imply counts as matched. If any claim \
does not match the chunks, the verdict is "partial" even when the other claims match; it is \
"unsupported" only when no claim matches.
- A generic value (for example "empirical study") is "supported" only if the chunks are \
consistent with it.
- A "supported" verdict needs "support_quote": one span copied word for word from the chunks. For \
"partial" and "unsupported", give the closest span, or an empty string if there is none.
- "reason" is one sentence.

Answer in JSON only, with the keys "verdict", "support_quote" and "reason".
"""

CORRECTNESS_SYSTEM_PROMPT = """\
You compare an extracted value with a reference quote from the paper.

Rules:
- Compare the value with the quote only. Do not use your own knowledge.
- "yes": the value has the same meaning as the quote.
- "partial": the value is incomplete, or partly wrong.
- "no": the value does not match the quote.
- "reason" is one sentence.

Answer in JSON only, with the keys "correct" and "reason".
"""

CHUNK_HEADER = "--- CHUNK {number} ---"


class FaithfulnessVerdict(BaseModel):
    """Whether the chunks support one value; `partial` and `unsupported` are unfaithful."""

    verdict: Literal["supported", "partial", "unsupported"]
    support_quote: str
    reason: str


class CorrectnessVerdict(BaseModel):
    """Whether one extracted value matches the gold quote; `partial` counts as not correct."""

    correct: Literal["yes", "partial", "no"]
    reason: str


def prompt_sha() -> str:
    """SHA-256 over both system prompts and both answer schemas; recorded in `eval/judge.json`."""
    material = {
        "faithfulness_system": FAITHFULNESS_SYSTEM_PROMPT,
        "correctness_system": CORRECTNESS_SYSTEM_PROMPT,
        "faithfulness_schema": FaithfulnessVerdict.model_json_schema(),
        "correctness_schema": CorrectnessVerdict.model_json_schema(),
    }
    canonical = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def render_faithfulness_user(field: str, value: str, chunks: list[str]) -> str:
    """The user message of a faithfulness call: field, value and each chunk in its own block."""
    blocks = "\n\n".join(
        f"{CHUNK_HEADER.format(number=number)}\n{text}"
        for number, text in enumerate(chunks, start=1)
    )
    return f"Field: {field}\nExtracted value: {value}\n\nChunks:\n\n{blocks}"


def render_correctness_user(field: str, value: str, gold_quote: str) -> str:
    """The user message of a correctness call: the field, the value and the gold quote."""
    return f"Field: {field}\nExtracted value: {value}\nReference quote: {gold_quote}"
