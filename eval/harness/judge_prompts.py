"""The judge prompts and answer schemas.

Faithfulness and correctness prompt SHAs are computed separately so a correctness prompt update
never invalidates faithfulness calibration or cached faithfulness verdicts.
"""

import hashlib
import json
from typing import Literal

from pydantic import BaseModel

PROMPT_VERSION = "v3"
CORRECTNESS_PROMPT_VERSION = "v3"

FIELD_DESCRIPTIONS: dict[str, str] = {
    "method": "The research method or study design used in the paper.",
    "dataset": (
        "The dataset, corpus, participants, sample, documents, or data source used in the paper."
    ),
    "task": "The main research objective, task, or analytical focus of the paper.",
    "main_findings": "The main findings or conclusions reported by the paper.",
    "limitations": "Limitations explicitly stated by the authors of the paper.",
}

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
- A "supported" verdict needs "support_quote": verbatim text copied character-for-character from \
the chunks (preserving exact words and capitalization — never copy the extracted value, never \
paraphrase, never add or change words, and never recapitalize a mid-sentence phrase). Copy one \
exact supporting sentence or short phrase from the chunks; if needed for multiple claims, join \
exact verbatim spans with " ... ". For "partial" and "unsupported", give the closest verbatim \
span, or an empty string if there is none.
- "reason" is one sentence.

Answer in JSON only, with the keys "verdict", "support_quote" and "reason".
"""

CORRECTNESS_SYSTEM_PROMPT = """\
You judge whether an extracted value for one paper field is correct against a gold reference value.
The gold quote and field description are given as context.

Rules:
- Judge the extracted value primarily against the gold value, using the gold quote and field \
description only as context. Do not use your own outside knowledge.
- "yes" (Correct): the extracted value has the same meaning as the gold value. Paraphrasing and \
extra non-contradictory detail are fine.
- "partial" (Partially correct): the extracted value matches part of the gold value (for example \
one of several items, or the core design without secondary details), but misses a key element, \
without contradicting the gold value.
- "no" (Incorrect): the extracted value names a different entity, gives a conflicting number or \
fact, makes a different claim, or contradicts the gold value. A different entity or conflicting \
number is "no", not "partial".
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
    """Whether one extracted value matches the gold value; `yes` and `partial` count as correct."""

    correct: Literal["yes", "partial", "no"]
    reason: str


def _sha_json(material: dict[str, object]) -> str:
    canonical = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def faithfulness_prompt_sha() -> str:
    """SHA-256 over the faithfulness system prompt and answer schema."""
    return _sha_json(
        {
            "faithfulness_system": FAITHFULNESS_SYSTEM_PROMPT,
            "faithfulness_schema": FaithfulnessVerdict.model_json_schema(),
        }
    )


def correctness_prompt_sha() -> str:
    """SHA-256 over the correctness system prompt, answer schema and field descriptions."""
    return _sha_json(
        {
            "correctness_system": CORRECTNESS_SYSTEM_PROMPT,
            "correctness_schema": CorrectnessVerdict.model_json_schema(),
            "field_descriptions": FIELD_DESCRIPTIONS,
        }
    )


def prompt_sha() -> str:
    """SHA-256 of the calibrated faithfulness prompt; recorded in `eval/judge.json`."""
    return faithfulness_prompt_sha()


def render_faithfulness_user(field: str, value: str, chunks: list[str]) -> str:
    """The user message of a faithfulness call: field, value and each chunk in its own block."""
    blocks = "\n\n".join(
        f"{CHUNK_HEADER.format(number=number)}\n{text}"
        for number, text in enumerate(chunks, start=1)
    )
    return f"Field: {field}\nExtracted value: {value}\n\nChunks:\n\n{blocks}"


def render_correctness_user(field: str, value: str, gold_value: str, gold_quote: str) -> str:
    """The user message of a correctness call: field, description, value, gold value and quote."""
    description = FIELD_DESCRIPTIONS[field]
    return (
        f"Field: {field}\n"
        f"Field description: {description}\n"
        f"Extracted value: {value}\n"
        f"Gold value: {gold_value}\n"
        f"Gold quote (context): {gold_quote}"
    )
