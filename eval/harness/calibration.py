"""The faithfulness calibration set (`docs/designs/phase2b.md` A4): build, label, score a judge.

`python -m eval.harness.calibration build|top-up N|status`. The set lives in the data folder under
`labeling/calibration_v1/`: `items/<item_id>.json`, `labels.csv` (the owner fills it), `items.html`
(what the owner reads), `key.json` (each item's kind and source, hidden from the owner) and
`meta.json`.
"""

import argparse
import csv
import html
import random
import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, TypeAdapter

from eval.gold_build.files import labeling_dir, read_csv, read_json, write_csv, write_json
from eval.harness.data_dir import data_dir, outputs_dir
from eval.harness.gold import DEFAULT_GOLD_DIR, load_extraction_gold
from eval.harness.judge_prompts import prompt_sha
from eval.harness.records import (
    SCORED_FIELDS,
    CalibrationItem,
    CalibrationResult,
    ExtractionOutput,
    Judgment,
    RetrievedChunk,
)
from eval.harness.text import joined_runs, normalize_ws, quote_on_page, rebuild_context

SEED = 20261128
CALIBRATION_NAME = "calibration_v1"
ITEM_COUNT = 30
NATURAL_COUNT = 16
LEAVE_ONE_OUT_COUNT = 6
SWAP_COUNT = 4
MIN_UNFAITHFUL = 8
MIN_HARD = 5
# Hard means a natural, leave-one-out or perturbed item; swaps between papers are easy.
HARD_KINDS = ("natural", "leave_one_out", "perturbation")
LABEL_COLUMNS = ["item_id", "label", "uninformative", "note"]
LABEL_VALUES = ("supported", "partial", "unsupported")
YES_VALUES = ("yes", "y", "true", "1", "x")
QUOTE_END_CHARS = 25
MAX_NAMED_UNLABELLED = 5
FIRST_NUMBER = re.compile(r"\d+(?:\.\d+)?")
TABLE_KEYS = (
    "faithful_faithful",
    "faithful_unfaithful",
    "unfaithful_faithful",
    "unfaithful_unfaithful",
    "format_failure",
)

Kind = Literal["natural", "leave_one_out", "swap", "perturbation"]


class ItemKey(BaseModel):
    """What an item is, hidden from the owner: its kind and where its value and chunks came from."""

    kind: Kind
    source_run: str
    paper_key: str
    field: str


class OwnerLabel(BaseModel):
    """The owner's label of one item; a generic value marked `uninformative` counts as faithful."""

    label: Literal["supported", "partial", "unsupported"]
    uninformative: bool = False

    @property
    def faithful(self) -> bool:
        """Whether the owner counts the value as faithful."""
        return self.label == "supported" or self.uninformative


@dataclass(frozen=True)
class CalibrationPaths:
    """The files of the calibration set inside the data folder."""

    root: Path
    items: Path
    labels: Path
    key: Path
    meta: Path
    review: Path
    judgments: Path


@dataclass(frozen=True)
class OwnerCounts:
    """How many items the owner labelled, how many unfaithful, and how many of those are hard."""

    n: int
    unfaithful: int
    hard: int


@dataclass(frozen=True)
class RunData:
    """The saved retrieval and extraction of one run, restricted to papers that were extracted."""

    run_id: str
    retrieval: dict[str, list[RetrievedChunk]]
    extraction: dict[str, ExtractionOutput]

    def found(self) -> Iterator[tuple[str, str, str]]:
        """The (paper key, field, value) of every found value, in paper and field order."""
        for paper_key in sorted(self.extraction):
            for record in self.extraction[paper_key].fields:
                if record.status == "found":
                    yield paper_key, record.field, record.value

    def context(self, paper_key: str) -> list[str]:
        """The chunk texts the extraction model saw for the paper."""
        return rebuild_context(self.retrieval[paper_key])


def paths_for(data_root: Path) -> CalibrationPaths:
    """The calibration set's paths under `<data>/labeling/calibration_v1/`."""
    root = labeling_dir(data_root) / CALIBRATION_NAME
    return CalibrationPaths(
        root=root,
        items=root / "items",
        labels=root / "labels.csv",
        key=root / "key.json",
        meta=root / "meta.json",
        review=root / "items.html",
        judgments=root / "judgments",
    )


def perturb_first_number(value: str) -> str | None:
    """Change the first number: an integer n becomes n + 1, a decimal gains 1 in its first place."""
    match = FIRST_NUMBER.search(value)
    if not match:
        return None
    number = match.group()
    changed = Decimal(number) + (Decimal("0.1") if "." in number else Decimal(1))
    return value[: match.start()] + str(changed) + value[match.end() :]


def _holds_quote(quote: str, text: str) -> bool:
    """Whether the chunk holds the start or the end of the quote (a quote may span two chunks)."""
    wanted = normalize_ws(quote)
    ends = {wanted[:QUOTE_END_CHARS], wanted[-QUOTE_END_CHARS:]}
    return any(end in normalize_ws(text) for end in ends)


def _quote_present(quote: str, chunks: list[RetrievedChunk]) -> bool:
    return any(quote_on_page(quote, text) for text in joined_runs(chunks))


def remove_quote_holders(chunks: list[RetrievedChunk], quote: str) -> list[str] | None:
    """The paper's chunk texts without the chunks that hold the quote, removed in rank order.

    None when the quote is not in the chunks to begin with, or no removal of holders takes it out.
    """
    if not _quote_present(quote, chunks):
        return None
    field_order = {name: position for position, name in enumerate(SCORED_FIELDS)}
    holders = [
        chunk
        for chunk in sorted(chunks, key=lambda c: (c.rank, field_order[c.field]))
        if _holds_quote(quote, chunk.text)
    ]
    kept = list(chunks)
    for holder in holders:
        kept = [c for c in kept if (c.page, c.ordinal) != (holder.page, holder.ordinal)]
        if not _quote_present(quote, kept):
            return rebuild_context(kept)
    return None


def _load_run(data_root: Path, run_id: str) -> RunData:
    run_dir = outputs_dir(data_root, run_id)
    retrieval = TypeAdapter(dict[str, list[RetrievedChunk]]).validate_json(
        (run_dir / "retrieval.json").read_text(encoding="utf-8")
    )
    extraction = TypeAdapter(dict[str, ExtractionOutput]).validate_json(
        (run_dir / "extraction.json").read_text(encoding="utf-8")
    )
    return RunData(run_id, retrieval, extraction)


def _gold_quotes(gold_dir: Path) -> dict[tuple[str, str], str]:
    return {
        (paper.paper_key, field.field): field.quote
        for paper in load_extraction_gold(gold_dir)
        for field in paper.fields
    }


Candidate = tuple[ItemKey, CalibrationItem]


def _candidate(
    kind: Kind, run_id: str, paper: str, field: str, value: str, chunks: list[str]
) -> Candidate:
    key = ItemKey(kind=kind, source_run=run_id, paper_key=paper, field=field)
    return key, CalibrationItem(item_id="", field=field, value=value, chunks=chunks)


def _natural(k2: RunData, rng: random.Random) -> list[Candidate]:
    found = list(k2.found())
    rng.shuffle(found)
    return [
        _candidate("natural", k2.run_id, paper, field, value, k2.context(paper))
        for paper, field, value in found
    ]


def _leave_one_out(
    runs: list[RunData], quotes: dict[tuple[str, str], str], rng: random.Random
) -> list[Candidate]:
    pool = [(run, paper, field, value) for run in runs for paper, field, value in run.found()]
    rng.shuffle(pool)
    candidates: list[Candidate] = []
    for run, paper, field, value in pool:
        quote = quotes.get((paper, field))
        chunks = remove_quote_holders(run.retrieval[paper], quote) if quote else None
        if chunks is not None:
            candidates.append(_candidate("leave_one_out", run.run_id, paper, field, value, chunks))
    return candidates


def _swaps(base: RunData, rng: random.Random) -> list[Candidate]:
    papers = sorted(base.extraction)
    rng.shuffle(papers)
    candidates: list[Candidate] = []
    for position, paper in enumerate(papers):
        other = papers[(position + 1) % len(papers)]
        found = [(field, value) for p, field, value in base.found() if p == paper]
        if other == paper or not found:
            continue
        field, value = rng.choice(found)
        candidates.append(_candidate("swap", base.run_id, paper, field, value, base.context(other)))
    return candidates


def _perturbations(base: RunData, rng: random.Random) -> list[Candidate]:
    pool = [
        (paper, field, changed)
        for paper, field, value in base.found()
        if (changed := perturb_first_number(value))
    ]
    rng.shuffle(pool)
    return [
        _candidate("perturbation", base.run_id, paper, field, changed, base.context(paper))
        for paper, field, changed in pool
    ]


def _used(keys: dict[str, ItemKey], kind: Kind) -> set[tuple[str, str, str]]:
    return {(k.source_run, k.paper_key, k.field) for k in keys.values() if k.kind == kind}


def _unused(candidates: list[Candidate], used: set[tuple[str, str, str]]) -> list[Candidate]:
    return [c for c in candidates if (c[0].source_run, c[0].paper_key, c[0].field) not in used]


def _take(candidates: list[Candidate], count: int, what: str) -> list[Candidate]:
    if len(candidates) < count:
        raise ValueError(f"only {len(candidates)} {what} items can be built, {count} are needed")
    return candidates[:count]


def _pools(
    data_root: Path, gold_dir: Path, k2_run: str, base_run: str
) -> dict[Kind, list[Candidate]]:
    """Every candidate item per kind, in a fixed seeded order."""
    k2, base = _load_run(data_root, k2_run), _load_run(data_root, base_run)
    quotes = _gold_quotes(gold_dir)
    return {
        "natural": _natural(k2, random.Random(f"{SEED}:natural")),
        "leave_one_out": _leave_one_out([base, k2], quotes, random.Random(f"{SEED}:leave_one_out")),
        "swap": _swaps(base, random.Random(f"{SEED}:swap")),
        "perturbation": _perturbations(base, random.Random(f"{SEED}:perturbation")),
    }


def _write_items(paths: CalibrationPaths, numbered: list[tuple[str, Candidate]]) -> None:
    for item_id, (_, item) in numbered:
        write_json(
            paths.items / f"{item_id}.json",
            item.model_copy(update={"item_id": item_id}).model_dump(),
        )


def build(data_root: Path, gold_dir: Path, k2_run: str, base_run: str) -> CalibrationPaths:
    """Build the 30-item calibration set and the blank label sheet; refuses if a set exists."""
    paths = paths_for(data_root)
    if paths.root.exists():
        raise ValueError(
            f"{paths.root} already exists and may hold labels; move it away to start over"
        )
    pools = _pools(data_root, gold_dir, k2_run, base_run)
    chosen = (
        _take(pools["natural"], NATURAL_COUNT, "natural")
        + pools["leave_one_out"][:LEAVE_ONE_OUT_COUNT]
        + _take(pools["swap"], SWAP_COUNT, "swap")
    )
    chosen += _take(pools["perturbation"], ITEM_COUNT - len(chosen), "number-perturbation")
    random.Random(f"{SEED}:order").shuffle(chosen)
    numbered = [(f"i{number:02d}", candidate) for number, candidate in enumerate(chosen, start=1)]
    _write_items(paths, numbered)
    write_json(paths.key, {item_id: key.model_dump() for item_id, (key, _) in numbered})
    write_json(
        paths.meta,
        {"seed": SEED, "k2_run": k2_run, "base_run": base_run, "prompt_sha": prompt_sha()},
    )
    write_csv(paths.labels, LABEL_COLUMNS, [_blank_row(item_id) for item_id, _ in numbered])
    write_review(paths)
    return paths


def _blank_row(item_id: str) -> dict[str, str]:
    return {"item_id": item_id, "label": "", "uninformative": "", "note": ""}


def top_up(data_root: Path, gold_dir: Path, count: int) -> list[str]:
    """Add `count` items: leftover leave-one-out items first, then number perturbations."""
    paths = paths_for(data_root)
    meta = read_json(paths.meta)
    keys = load_key(paths.key)
    pools = _pools(data_root, gold_dir, meta["k2_run"], meta["base_run"])
    spare = _unused(pools["leave_one_out"], _used(keys, "leave_one_out"))
    spare += _unused(pools["perturbation"], _used(keys, "perturbation"))
    added = _take(spare, count, "top-up")
    first = max(int(item_id[1:]) for item_id in keys) + 1
    numbered = [(f"i{number:02d}", c) for number, c in enumerate(added, start=first)]
    _write_items(paths, numbered)
    write_json(
        paths.key,
        {
            **{i: k.model_dump() for i, k in keys.items()},
            **{i: k.model_dump() for i, (k, _) in numbered},
        },
    )
    with paths.labels.open("a", encoding="utf-8", newline="") as file:
        csv.DictWriter(file, fieldnames=LABEL_COLUMNS).writerows(_blank_row(i) for i, _ in numbered)
    write_review(paths)
    return [item_id for item_id, _ in numbered]


def load_key(path: Path) -> dict[str, ItemKey]:
    """`key.json` as item id to key."""
    return TypeAdapter(dict[str, ItemKey]).validate_python(read_json(path))


def load_items(items_dir: Path) -> list[CalibrationItem]:
    """Every item of the set in id order."""
    return [
        CalibrationItem.model_validate(read_json(path)) for path in sorted(items_dir.glob("*.json"))
    ]


def load_labels(path: Path) -> dict[str, OwnerLabel]:
    """The owner's labels by item id; refuses while any label is empty or not a valid word."""
    labels: dict[str, OwnerLabel] = {}
    unlabelled: list[str] = []
    for row in read_csv(path, LABEL_COLUMNS):
        word = row["label"].strip().lower()
        if not word:
            unlabelled.append(row["item_id"])
            continue
        if word not in LABEL_VALUES:
            raise ValueError(
                f"{path.name}: {row['item_id']} has label '{row['label']}', "
                f"expected one of {list(LABEL_VALUES)}"
            )
        labels[row["item_id"]] = OwnerLabel(
            label=word, uninformative=row["uninformative"].strip().lower() in YES_VALUES
        )
    if unlabelled:
        shown = ", ".join(unlabelled[:MAX_NAMED_UNLABELLED])
        more = ", ..." if len(unlabelled) > MAX_NAMED_UNLABELLED else ""
        raise ValueError(f"{len(unlabelled)} items are still unlabelled in {path}: {shown}{more}")
    return labels


def owner_counts(labels: dict[str, OwnerLabel], key: dict[str, ItemKey]) -> OwnerCounts:
    """The labelled, unfaithful and hard unfaithful items, by the owner's labels."""
    unfaithful = [item_id for item_id, label in labels.items() if not label.faithful]
    hard = [item_id for item_id in unfaithful if key[item_id].kind in HARD_KINDS]
    return OwnerCounts(len(labels), len(unfaithful), len(hard))


def shortfall(counts: OwnerCounts) -> str:
    """What the labelled set lacks (at least 8 unfaithful and 5 hard unfaithful values), or ''."""
    missing = max(MIN_UNFAITHFUL - counts.unfaithful, MIN_HARD - counts.hard, 0)
    if not missing:
        return ""
    return (
        f"{counts.unfaithful} unfaithful (need {MIN_UNFAITHFUL}) and {counts.hard} hard unfaithful "
        f"(need {MIN_HARD}); run `python -m eval.harness.calibration top-up {missing}` "
        "and label the new items"
    )


def _ceil_ratio(numerator: int, denominator: int) -> int:
    return -(-numerator // denominator)


def judge_faithful(judgment: Judgment) -> bool | None:
    """Whether the judge counts the value as faithful; None for a format failure."""
    if judgment.verdict is None:
        return None
    return judgment.verdict.verdict == "supported" and not judgment.flags  # type: ignore[union-attr]


def agreement(
    labels: dict[str, OwnerLabel], verdicts: dict[str, Judgment], key: dict[str, ItemKey]
) -> CalibrationResult:
    """Score a judge's verdicts (by item id) against the owner's labels with the S3 gate."""
    table = dict.fromkeys(TABLE_KEYS, 0)
    caught_by_kind: dict[str, list[bool]] = {}
    for item_id, label in labels.items():
        faithful = judge_faithful(verdicts[item_id])
        if faithful is None:
            table["format_failure"] += 1
        else:
            owner, judged = (
                ("faithful" if flag else "unfaithful") for flag in (label.faithful, faithful)
            )
            table[f"{owner}_{judged}"] += 1
        if not label.faithful:
            caught_by_kind.setdefault(key[item_id].kind, []).append(faithful is False)
    counts = owner_counts(labels, key)
    agree = table["faithful_faithful"] + table["unfaithful_unfaithful"]
    caught = table["unfaithful_unfaithful"]
    hard_caught = sum(sum(caught_by_kind.get(kind, [])) for kind in HARD_KINDS)
    return CalibrationResult(
        n=counts.n,
        agree=agree,
        unfaithful=counts.unfaithful,
        caught=caught,
        hard=counts.hard,
        hard_caught=hard_caught,
        table=table,
        recall_by_kind={
            kind: sum(hits) / len(hits) for kind, hits in sorted(caught_by_kind.items())
        },
        format_failures=table["format_failure"],
        passed=(
            agree >= _ceil_ratio(26 * counts.n, 30)
            and caught >= _ceil_ratio(7 * counts.unfaithful, 8)
            and hard_caught >= _ceil_ratio(4 * counts.hard, 5)
        ),
    )


REVIEW_HEAD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Calibration items</title>
<style>
body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;
line-height:1.45}
.item{border:1px solid #bbb;border-radius:6px;padding:1rem;margin:1.5rem 0}
.value{font-size:1.1rem;background:#fff6d6;padding:.5rem;border-radius:4px}
pre{white-space:pre-wrap;background:#f3f3f3;padding:.5rem;border-radius:4px;margin:.4rem 0}
summary{cursor:pointer;font-weight:600}
</style></head><body>
<h1>Calibration items</h1>
<p>For each item: is the <b>value</b> supported by the <b>chunks</b> shown, and by nothing else?
Ignore the paper's title and what you know about the paper. Write the verdict in
<code>labels.csv</code>, one row per item id.</p>
"""


def write_review(paths: CalibrationPaths) -> None:
    """Write `items.html`, the page the owner reads while filling `labels.csv`."""
    parts = [REVIEW_HEAD]
    for item in load_items(paths.items):
        chunks = "".join(
            f"<small>chunk {number}</small><pre>{html.escape(chunk)}</pre>"
            for number, chunk in enumerate(item.chunks, start=1)
        )
        parts.append(
            f'<div class="item" id="{item.item_id}">'
            f"<h2>{item.item_id} &middot; field: {item.field}</h2>"
            f'<p class="value">{html.escape(item.value)}</p>'
            f"<details open><summary>{len(item.chunks)} chunks</summary>{chunks}</details></div>"
        )
    paths.review.write_text("".join(parts) + "</body></html>\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """Command line entry point: build, top-up and status."""
    parser = argparse.ArgumentParser(
        description="Build and check the faithfulness calibration set."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    build_parser = commands.add_parser("build")
    build_parser.add_argument("--k2-run", required=True)
    build_parser.add_argument("--base-run", required=True)
    top_up_parser = commands.add_parser("top-up")
    top_up_parser.add_argument("count", type=int)
    commands.add_parser("status")
    args = parser.parse_args(argv)
    try:
        paths = paths_for(data_dir())
        if args.command == "build":
            build(data_dir(), DEFAULT_GOLD_DIR, args.k2_run, args.base_run)
            print(f"built {ITEM_COUNT} items in {paths.root}\nprompt SHA {prompt_sha()}")
        elif args.command == "top-up":
            added = top_up(data_dir(), DEFAULT_GOLD_DIR, args.count)
            print(f"added {', '.join(added)}; label them in {paths.labels}")
        else:
            counts = owner_counts(load_labels(paths.labels), load_key(paths.key))
            print(
                f"{counts.n} labelled, {counts.unfaithful} unfaithful, "
                f"{counts.hard} hard unfaithful"
            )
            print(shortfall(counts) or "the labelled set is large enough")
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print("Now back up the data folder: make eval-sync")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
