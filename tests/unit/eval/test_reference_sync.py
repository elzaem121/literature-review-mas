"""Backlog #47: `eval/reference.json` names the run of the last `keep` row in experiments_2b.md."""

import re
from pathlib import Path

import pytest

from eval.harness.compare import load_reference

REPO_ROOT = Path(__file__).resolve().parents[3]
EXPERIMENTS = REPO_ROOT / "docs" / "experiments_2b.md"
RUN_ID = re.compile(r"\d{8}T\d{6}-[a-z0-9_-]+-[0-9a-f]+")
KEPT = ("keep", "accept fix")
DECISION_COLUMN = -2
CHANGE_COLUMN = 3


def cells(row: str) -> list[str]:
    """The cells of one Markdown table row; an escaped pipe stays inside its cell."""
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", row.strip())[1:-1]]


def last_kept_run(text: str) -> str:
    """The run ID in the Change column of the last row whose decision starts with keep."""
    found = None
    for line in text.splitlines():
        if not line.startswith("| "):
            continue
        row = cells(line)
        if len(row) < 10:
            continue
        decision = row[DECISION_COLUMN].replace("**", "").lower()
        match = RUN_ID.search(row[CHANGE_COLUMN])
        if decision.startswith(KEPT) and match:
            found = match.group(0)
    if found is None:
        raise ValueError("experiments_2b.md has no keep or accept fix row with a run ID")
    return found


def test_the_reference_is_the_run_of_the_last_kept_experiment():
    kept = last_kept_run(EXPERIMENTS.read_text(encoding="utf-8"))

    assert load_reference().reference_run == kept, (
        "eval/reference.json and the last keep row of docs/experiments_2b.md disagree"
    )


def test_the_last_kept_row_is_found_by_decision_and_run_id():
    header = ["ID", "Date", "Block", "Change", "Metric", "Before", "After", "Other"]

    def row(change: str, decision: str) -> str:
        return "| " + " | ".join(["X", "d", "B", change, *"mbao", decision, "c"]) + " |"

    table = "\n".join(
        [
            "| " + " | ".join([*header, "Decision", "Commit"]) + " |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            row("first `20261201T070129-phase1-c071bef`", "accept fix"),
            row("second `20261203T163148-phase1-8a13fd8`", "**keep** (x)"),
            row("`20261204T144734-phase1-e89e4de`", "**no change**"),
            row("keep without an id", "keep"),
        ]
    )

    assert last_kept_run(table) == "20261203T163148-phase1-8a13fd8"


def test_a_table_without_a_kept_row_is_an_error():
    with pytest.raises(ValueError, match="no keep or accept fix row"):
        last_kept_run("| a | b |\n")
