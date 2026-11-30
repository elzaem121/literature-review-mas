"""Load `context.json` and check whether a gold quote appears anywhere in a paper's prompt."""

from collections.abc import Sequence
from pathlib import Path

from pydantic import TypeAdapter

from eval.harness.records import ContextBlock, PaperContext
from eval.harness.text import joined_runs, quote_on_page

CONTEXT_FILE = "context.json"
CONTEXT_TYPE = TypeAdapter(dict[str, PaperContext])


def load_context(run_dir: Path) -> dict[str, PaperContext] | None:
    """Read `<run_dir>/context.json`, or return None when the run was recorded without it."""
    path = run_dir / CONTEXT_FILE
    if not path.is_file():
        return None
    return CONTEXT_TYPE.validate_json(path.read_text(encoding="utf-8"))


def require_context(run_dir: Path) -> dict[str, PaperContext]:
    """Read `<run_dir>/context.json`; fail clearly when it is missing."""
    context = load_context(run_dir)
    if context is None:
        raise ValueError(
            f"run {run_dir.name} has no {CONTEXT_FILE}; backfill it with "
            f"`python -m eval.harness.context_tools backfill {run_dir.name}`"
        )
    return context


def prompt_hit(blocks: Sequence[ContextBlock], quote: str) -> bool:
    """Whether the gold quote appears anywhere in the paper's prompt blocks, neighbours joined."""
    return any(quote_on_page(quote, text) for text in joined_runs(blocks))
