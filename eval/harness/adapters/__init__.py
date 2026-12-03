"""Adapters wrap one pipeline version in the harness contract; scoring never sees the pipeline."""

from pathlib import Path
from typing import Any, Protocol

from eval.harness.adapters.full_paper import FullPaperThinkAdapter
from eval.harness.adapters.oracle import (
    OracleAdapter,
    OracleNoThinkAdapter,
    OracleRank1Adapter,
    OracleThinkAdapter,
)
from eval.harness.adapters.phase1 import Phase1Adapter, Phase1K2Adapter, Phase1K3Adapter
from eval.harness.adapters.placebo import PlaceboAdapter
from eval.harness.records import (
    ContextBlock,
    ContextMode,
    ExtractionOutput,
    Retrieval,
    ScreeningRecord,
    SearchRecord,
)
from eval.harness.topics import Topic


class Adapter(Protocol):
    """The harness contract, plus what a run records about the system."""

    name: str

    async def search(self, topic: Topic) -> SearchRecord:
        """Search for a topic and return the ranked papers with how the query was built."""
        ...

    async def screen(self, papers: list[dict[str, Any]], topic: Topic) -> list[ScreeningRecord]:
        """Screen papers; one record per paper, in input order."""
        ...

    def retrieve(
        self, paper_key: str, pages: list[str], *, pdf_path: Path | None = None
    ) -> Retrieval:
        """Build the extraction context blocks and per-field ranking from one paper's pages."""
        ...

    def messages(
        self,
        paper: dict[str, Any],
        blocks: list[ContextBlock],
        topic: Topic,
        *,
        mode: ContextMode = "fields",
    ) -> list[dict[str, str]]:
        """The exact messages `extract` sends for one paper and its context blocks."""
        ...

    async def extract(
        self,
        paper: dict[str, Any],
        blocks: list[ContextBlock],
        topic: Topic,
        *,
        mode: ContextMode = "fields",
    ) -> ExtractionOutput:
        """Extract the scored fields of one paper from its context blocks."""
        ...

    def provenance(self) -> dict[str, Any]:
        """The models, prompt versions and retrieval settings of this pipeline version."""
        ...


ADAPTERS: dict[str, type[Adapter]] = {
    Phase1Adapter.name: Phase1Adapter,
    Phase1K2Adapter.name: Phase1K2Adapter,
    Phase1K3Adapter.name: Phase1K3Adapter,
    OracleAdapter.name: OracleAdapter,
    OracleRank1Adapter.name: OracleRank1Adapter,
    OracleNoThinkAdapter.name: OracleNoThinkAdapter,
    OracleThinkAdapter.name: OracleThinkAdapter,
    FullPaperThinkAdapter.name: FullPaperThinkAdapter,
    PlaceboAdapter.name: PlaceboAdapter,
}


def get_adapter(name: str) -> Adapter:
    """Return a new adapter by name; an unknown name lists the known ones."""
    if name not in ADAPTERS:
        raise ValueError(f"Unknown adapter '{name}'; expected one of {sorted(ADAPTERS)}")
    return ADAPTERS[name]()
