"""Non-destructive full-mode placebo adapter (CD3, eval-only; `docs/designs/phase2b.md` CR5).

Relabels block IDs `[B1]` -> `[P1]` and replaces the chunk separator line while preserving exact
reading order, section headers, and chunk text. Never moves `eval/reference.json`.
"""

from pathlib import Path
from typing import Any

from eval.harness.adapters.phase1 import EXTRACTION_ERRORS, Phase1Adapter, _block_dicts
from eval.harness.records import (
    SCORED_FIELDS,
    ContextBlock,
    ContextMode,
    EvidenceRecord,
    ExtractionOutput,
    FieldRecord,
    Retrieval,
)
from eval.harness.topics import Topic
from src.llm.client import get_llm
from src.llm.prompts import extraction as extraction_prompt
from src.llm.settings import get_settings
from src.pipeline.extraction.evidence import has_evidence
from src.pipeline.extraction.node import _extraction_llm_kwargs
from src.pipeline.extraction.schemas import ExtractedPaperInfo

PLACEBO_CHUNK_SEPARATOR = "\n\n=== PASSAGE ===\n\n"
PLACEBO_FIELDS_SEPARATORS: dict[str, str] = {
    section: f"\n\n=== {section.upper()} PASSAGE ===\n\n"
    for section in extraction_prompt.CHUNK_SEPARATORS
}


def relabel_block_id(block_id: str) -> str:
    """Relabel a `Bn` block ID to `Pn` while leaving any other prefix unchanged."""
    if block_id.startswith("B") and block_id[1:].isdigit():
        return f"P{block_id[1:]}"
    return block_id


def _relabel_template(template: str) -> str:
    """Update block-ID examples in a prompt template from `Bn`/`B3` to `Pn`/`P3`."""
    return (
        template.replace("[Bn p.k]", "[Pn p.k]")
        .replace("`Bn`", "`Pn`")
        .replace('"Bn"', '"Pn"')
        .replace('"B3"', '"P3"')
    )


class PlaceboAdapter(Phase1Adapter):
    """Eval-only CD3 placebo: relabels `[Bn]` -> `[Pn]` and changes the chunk separator."""

    name = "placebo"

    def retrieve(
        self, paper_key: str, pages: list[str], *, pdf_path: Path | None = None
    ) -> Retrieval:
        """Retrieve identically to `Phase1Adapter`, then relabel `B<k>` -> `P<k>` in place."""
        base = super().retrieve(paper_key, pages, pdf_path=pdf_path)
        blocks = [
            block.model_copy(update={"block_id": relabel_block_id(block.block_id)})
            for block in base.blocks
        ]
        return base.model_copy(update={"blocks": blocks})

    def messages(
        self,
        paper: dict[str, Any],
        blocks: list[ContextBlock],
        topic: Topic,
        *,
        mode: ContextMode = "fields",
    ) -> list[dict[str, str]]:
        """Render extraction messages with `[Pn]` IDs and placebo separators (text untouched)."""
        system = _relabel_template(extraction_prompt.SYSTEM_PROMPT)
        block_dicts = _block_dicts(blocks)
        if mode == "full":
            full_context = PLACEBO_CHUNK_SEPARATOR.join(
                extraction_prompt.format_block(block, include_section=True) for block in block_dicts
            )
            user = _relabel_template(extraction_prompt.FULL_USER_PROMPT_TEMPLATE).format(
                research_question=topic.research_question,
                title=paper.get("title"),
                full_context=full_context,
            )
            return [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if mode != "fields":
            raise ValueError(
                f"Unsupported extraction context mode '{mode}'; expected 'fields' or 'full'"
            )
        by_section: dict[str, list[str]] = {section: [] for section in PLACEBO_FIELDS_SEPARATORS}
        for block in block_dicts:
            section = block["section"]
            if section in by_section:
                by_section[section].append(extraction_prompt.format_block(block))
        context = {
            section: separator.join(by_section[section])
            for section, separator in PLACEBO_FIELDS_SEPARATORS.items()
        }
        user = _relabel_template(extraction_prompt.USER_PROMPT_TEMPLATE).format(
            research_question=topic.research_question,
            title=paper.get("title"),
            method_context=context["method"],
            dataset_context=context["dataset"],
            task_context=context["task"],
            findings_context=context["main_findings"],
            limitations_context=context["limitations"],
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    async def extract(
        self,
        paper: dict[str, Any],
        blocks: list[ContextBlock],
        topic: Topic,
        *,
        mode: ContextMode = "fields",
    ) -> ExtractionOutput:
        """Extract using the placebo messages and production extraction LLM settings."""
        paper_key = paper["openalex_id"]
        messages = self.messages(paper, blocks, topic, mode=mode)
        try:
            result = await get_llm("extraction").chat.completions.create(
                model=get_settings().extraction_model,
                response_model=ExtractedPaperInfo,
                messages=messages,
                temperature=0,
                **_extraction_llm_kwargs(),
            )
        except EXTRACTION_ERRORS as exc:
            return ExtractionOutput(error=f"{type(exc).__name__}: {exc}")
        raw = result.model_dump()
        block_dicts = _block_dicts(blocks)
        fields: list[FieldRecord] = []
        for name in SCORED_FIELDS:
            entry = raw[name]
            matched = (
                has_evidence(block_dicts, entry["block_id"], entry["quote"])
                if entry["status"] == "found"
                else None
            )
            fields.append(
                FieldRecord(
                    paper_key=paper_key,
                    field=name,
                    status=entry["status"],
                    value=entry["value"] or "",
                    block_id=entry["block_id"],
                    quote=entry["quote"],
                    evidence=(
                        EvidenceRecord.model_validate(matched.to_dict())
                        if matched is not None
                        else None
                    ),
                )
            )
        return ExtractionOutput(fields=fields, raw=raw)

    def provenance(self) -> dict[str, Any]:
        """Record the non-destructive placebo perturbation in provenance."""
        base = super().provenance()
        base["context_settings"] = {
            **base.get("context_settings", {}),
            "placebo": "relabel_P_separator",
        }
        return base
