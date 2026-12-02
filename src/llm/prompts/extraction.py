"""Versioned prompts for the extraction role."""

from collections.abc import Sequence
from typing import Literal, NotRequired, TypedDict

PROMPT_VERSION = "v2"
FULL_PROMPT_VERSION = "v2-full"
FULL_CHUNK_SEPARATOR = "\n\n--- PAPER CHUNK ---\n\n"

ContextSection = Literal[
    "method", "dataset", "task", "main_findings", "limitations", "front", "full"
]
ContextMode = Literal["fields", "full"]


class ContextBlock(TypedDict):
    """One chunk as it appears in the extraction prompt."""

    block_id: str
    section: ContextSection
    rank: int | None
    page: int
    ordinal: int
    text: str
    section_title: NotRequired[str | None]
    section_role: NotRequired[str | None]


SYSTEM_PROMPT = """\
You are an academic extraction agent.

Your task is to extract structured information about one research paper using ONLY the numbered text blocks provided in the user prompt.

Core evidence rule (for `method`, `dataset`, `task`, `main_findings`, `limitations`):
- Every block has a header `[Bn p.k]` where `Bn` is its `block_id` and `p.k` is its page number.
- Before filling a field, locate the exact passage in the provided blocks that explicitly states the answer.
- Set `"status": "found"` ONLY when you can copy a verbatim `quote` from one block that directly supports `value`.
  - `block_id`: the exact ID from that block's header (e.g. `"B3"`, without brackets or page number).
  - `quote`: an exact, word-for-word substring copied from that block (one phrase or 1-2 sentences; do not paraphrase or edit words; use `...` only to omit middle words within the same passage).
  - `value`: a concise answer supported strictly by that quote and block. Never add numbers, populations, datasets, names, or details that are not in the blocks.
- If no provided block explicitly states the field, or you cannot copy a verbatim supporting quote from a block, set:
  `"status": "not_found"`, `"value": ""`, `"block_id": null`, `"quote": null`.
- Do NOT return `"status": "found"` with absence phrases such as `"not specified"`, `"not explicitly specified"`, or `"no empirical dataset"`; use `"status": "not_found"` instead.
- Do NOT use general knowledge, and do NOT treat the paper title or research question as evidence for a `"found"` field.

Field guidance:
1. `paper_type` (plain string): Classify the paper from the blocks (e.g. empirical study, qualitative interview study, quantitative study, mixed-methods study, literature review, conceptual paper, case study).
2. `method` (evidence object): The research method or study design explicitly used in the paper.
3. `dataset` (evidence object): The dataset, corpus, participants, sample, documents, or data source used in the paper. If the paper is conceptual/theoretical or has no empirical dataset, return `"status": "not_found"`.
4. `task` (evidence object): The main research objective, task, or analytical focus of the paper.
5. `main_findings` (evidence object): The main findings or conclusions explicitly reported in the blocks.
6. `limitations` (evidence object): Limitations explicitly stated by the authors. Do not infer generic limitations (such as small sample size, self-report bias, or limited generalizability) unless explicitly stated as limitations in the blocks.
7. `relevance_to_research_question` (plain string): Briefly explain how the paper relates to the research question based on the blocks.
8. `confidence` (plain string): Exactly one of `"high"`, `"medium"`, or `"low"`.

Self-check before answering:
- For every field with `"status": "found"`, verify that `block_id` matches a provided block header, `quote` appears verbatim in that block, and every claim in `value` is supported by the blocks. If not, change it to `"status": "not_found"` with `"value": ""`, `"block_id": null`, `"quote": null`.
- Ensure `paper_type`, `method`, and `dataset` are consistent (e.g. do not invent empirical data for a conceptual paper or literature review).

Return ONLY valid JSON matching the required schema. Do not return markdown, lists, or extra text."""

USER_PROMPT_TEMPLATE = """\
Research question:
{research_question}

Paper title:
{title}

Retrieved blocks (each starts with `[block_id page]`):

Method-related chunks:
{method_context}

Dataset-related chunks:
{dataset_context}

Task-related chunks:
{task_context}

Findings-related chunks:
{findings_context}

Limitations-related chunks:
{limitations_context}

Return JSON with EXACTLY these keys and structure:

{{
  "paper_type": "...",
  "method": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "dataset": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "task": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "main_findings": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "limitations": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "relevance_to_research_question": "...",
  "confidence": "medium"
}}

Rules:
- Use ONLY the provided blocks above; never invent facts or copy from the title alone.
- For each of `method`, `dataset`, `task`, `main_findings`, and `limitations`:
  - `status` must be `"found"` or `"not_found"`.
  - When `"found"`, `value` must be one string (not a list), `block_id` must be the exact block ID (e.g. `"B3"`), and `quote` must be copied word for word from that block.
  - When `"not_found"`, set `"value": ""`, `"block_id": null`, and `"quote": null`.
- For `limitations`, use only the limitations-related chunks. If no limitation is explicitly stated there, return `"status": "not_found"`.
- `confidence` must be `"high"`, `"medium"`, or `"low"`."""

CHUNK_SEPARATORS: dict[str, str] = {
    "method": "\n\n--- METHOD CHUNK ---\n\n",
    "dataset": "\n\n--- DATASET CHUNK ---\n\n",
    "task": "\n\n--- TASK CHUNK ---\n\n",
    "main_findings": "\n\n--- FINDINGS CHUNK ---\n\n",
    "limitations": "\n\n--- LIMITATIONS CHUNK ---\n\n",
}

FULL_USER_PROMPT_TEMPLATE = """\
Research question:
{research_question}

Paper title:
{title}

Paper blocks (each starts with `[block_id page | section]` or `[block_id page]`, in reading order; `block_id` stays strictly `"Bn"`, e.g. `"B3"`):

{full_context}

Return JSON with EXACTLY these keys and structure:

{{
  "paper_type": "...",
  "method": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "dataset": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "task": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "main_findings": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "limitations": {{
    "status": "found" or "not_found",
    "value": "...",
    "block_id": "Bn" or null,
    "quote": "..." or null
  }},
  "relevance_to_research_question": "...",
  "confidence": "medium"
}}

Rules:
- Use ONLY the provided blocks above; never invent facts or copy from the title alone.
- For each of `method`, `dataset`, `task`, `main_findings`, and `limitations`:
  - `status` must be `"found"` or `"not_found"`.
  - When `"found"`, `value` must be one string (not a list), `block_id` must be the exact block ID (strictly `"Bn"`, e.g. `"B3"`, without brackets, page, or section), and `quote` must be copied word for word from that block.
  - When `"not_found"`, set `"value": ""`, `"block_id": null`, and `"quote": null`.
- `confidence` must be `"high"`, `"medium"`, or `"low"`."""


def format_block(block: ContextBlock, *, include_section: bool = False) -> str:
    """Render one context block prefixed with `[Bn p.k]` or `[Bn p.k | section]`."""
    title = block.get("section_title") if include_section else None
    if title:
        header = f"[{block['block_id']} p.{block['page']} | {title}]"
    else:
        header = f"[{block['block_id']} p.{block['page']}]"
    return f"{header}\n{block['text']}"


def build_messages(
    research_question: str,
    title: str | None,
    blocks: Sequence[ContextBlock],
    mode: ContextMode = "fields",
) -> list[dict[str, str]]:
    """Return the system and user messages for one paper's extraction call."""
    if mode == "full":
        full_context = FULL_CHUNK_SEPARATOR.join(
            format_block(block, include_section=True) for block in blocks
        )
        user_prompt = FULL_USER_PROMPT_TEMPLATE.format(
            research_question=research_question,
            title=title,
            full_context=full_context,
        )
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]
    if mode != "fields":
        raise ValueError(
            f"Unsupported extraction context mode '{mode}'; expected 'fields' or 'full'"
        )
    by_section: dict[str, list[str]] = {section: [] for section in CHUNK_SEPARATORS}
    for block in blocks:
        section = block["section"]
        if section in by_section:
            by_section[section].append(format_block(block))
    context = {
        section: separator.join(by_section[section])
        for section, separator in CHUNK_SEPARATORS.items()
    }
    user_prompt = USER_PROMPT_TEMPLATE.format(
        research_question=research_question,
        title=title,
        method_context=context["method"],
        dataset_context=context["dataset"],
        task_context=context["task"],
        findings_context=context["main_findings"],
        limitations_context=context["limitations"],
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]
