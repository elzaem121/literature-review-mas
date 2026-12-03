import asyncio
import csv
import json
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, TypeAdapter

from eval.gold_build.files import read_json
from eval.harness.calibration import (
    HARD_KINDS,
    V1_SPEC,
    V2_SPEC,
    ItemKey,
    OwnerLabel,
    Roles,
    agreement,
    build,
    load_items,
    load_key,
    load_labels,
    owner_counts,
    paths_for,
    perturb_first_number,
    remove_quote_holders,
    roles_from_meta,
    shortfall,
    top_up,
    v1_roles,
)
from eval.harness.data_dir import outputs_dir
from eval.harness.judge import calibrate, rescore
from eval.harness.judge_prompts import (
    FaithfulnessVerdict,
    render_faithfulness_user,
)
from eval.harness.records import (
    SCORED_FIELDS,
    ContextBlock,
    ExtractionOutput,
    FieldRecord,
    Judgment,
    PaperContext,
)
from eval.harness.text import normalize_ws

BASE_RUN = "base-run"
K2_RUN = "k2-run"
PAPERS = [f"P{number}" for number in range(1, 7)]
JUDGE_ID = "gpt-oss-20b-ctx16k"
SET = V1_SPEC.name


def quote_of(paper: str, field: str) -> str:
    return f"QUOTE-{paper}-{field} says {paper[1:]} users took part."


def chunks_of(paper: str) -> list[ContextBlock]:
    """Two blocks per field; the rank 1 block holds the gold quote. Ordinals never neighbour."""
    blocks = []
    for index, field in enumerate(SCORED_FIELDS):
        for rank in (1, 2):
            text = f"{field} {rank} of {paper}. " + (
                quote_of(paper, field) if rank == 1 else "Filler."
            )
            blocks.append(
                ContextBlock(
                    block_id=f"B{len(blocks) + 1}",
                    section=field,  # type: ignore[arg-type]
                    rank=rank,
                    page=1,
                    ordinal=index * 4 + rank * 2,
                    text=text,
                )
            )
    return blocks


def write_run(data_root: Path, run_id: str) -> None:
    run_dir = outputs_dir(data_root, run_id)
    run_dir.mkdir(parents=True)
    context = {
        paper: PaperContext(
            mode="fields",
            prompt_version="v1",
            blocks=chunks_of(paper),
            prompt_chars=100,
            prompt_tokens=25,
        )
        for paper in PAPERS
    }
    extraction = {
        paper: ExtractionOutput(
            fields=[
                FieldRecord(
                    paper_key=paper,
                    field=field,
                    status="found",
                    value=f"{field} value with {int(paper[1:]) + 10} items of {paper}",
                )
                for field in SCORED_FIELDS
            ]
        )
        for paper in PAPERS
    }
    (run_dir / "context.json").write_bytes(TypeAdapter(dict[str, PaperContext]).dump_json(context))
    (run_dir / "extraction.json").write_bytes(
        TypeAdapter(dict[str, ExtractionOutput]).dump_json(extraction)
    )


@pytest.fixture
def gold_dir(tmp_path: Path) -> Path:
    gold = [
        {
            "paper_key": paper,
            "topic_id": "t",
            "pdf_url": "u",
            "pdf_sha256": "s",
            "fields": [
                {
                    "field": field,
                    "value": "v",
                    "page": 1,
                    "quote": quote_of(paper, field),
                    "source": "human",
                }
                for field in SCORED_FIELDS
            ],
        }
        for paper in PAPERS
    ]
    (tmp_path / "gold").mkdir()
    (tmp_path / "gold" / "extraction.json").write_text(json.dumps(gold), encoding="utf-8")
    return tmp_path / "gold"


@pytest.fixture
def data_root(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    write_run(root, BASE_RUN)
    write_run(root, K2_RUN)
    return root


@pytest.fixture
def built(data_root: Path, gold_dir: Path) -> Path:
    build(data_root, gold_dir, V1_SPEC, v1_roles(K2_RUN, BASE_RUN))
    return data_root


def kinds(data_root: Path) -> dict[str, str]:
    return {i: k.kind for i, k in load_key(paths_for(data_root, SET).key).items()}


def test_the_set_has_the_designed_mix_of_30_items(built: Path):
    counts = {kind: list(kinds(built).values()).count(kind) for kind in set(kinds(built).values())}

    assert counts == {"natural": 16, "leave_one_out": 6, "swap": 4, "perturbation": 4}
    assert len(load_items(paths_for(built, SET).items)) == 30


def test_natural_items_come_from_the_k2_run_and_never_pair_a_baseline_value_with_its_context(
    built: Path,
):
    key = load_key(paths_for(built, SET).key)
    items = {item.item_id: item for item in load_items(paths_for(built, SET).items)}

    for item_id, item_key in key.items():
        if item_key.kind == "natural":
            assert item_key.source_run == K2_RUN
        if item_key.source_run == BASE_RUN:
            own = [c.text for c in chunks_of(item_key.paper_key)]
            assert items[item_id].chunks != own or item_key.kind == "perturbation"


def test_leave_one_out_items_no_longer_hold_the_gold_quote(built: Path):
    key = load_key(paths_for(built, SET).key)
    items = {item.item_id: item for item in load_items(paths_for(built, SET).items)}

    loo = [i for i, k in key.items() if k.kind == "leave_one_out"]

    assert loo
    for item_id in loo:
        quote = normalize_ws(quote_of(key[item_id].paper_key, key[item_id].field))
        assert all(quote not in normalize_ws(chunk) for chunk in items[item_id].chunks)
        assert len(items[item_id].chunks) < 10


def test_a_swap_pairs_a_value_with_another_papers_chunks(built: Path):
    key = load_key(paths_for(built, SET).key)
    items = {item.item_id: item for item in load_items(paths_for(built, SET).items)}

    swaps = [i for i, k in key.items() if k.kind == "swap"]

    for item_id in swaps:
        own = [c.text for c in chunks_of(key[item_id].paper_key)]
        assert items[item_id].chunks != own
        assert key[item_id].paper_key not in " ".join(items[item_id].chunks)


def test_a_perturbed_item_changes_the_first_number_and_keeps_the_papers_own_chunks(built: Path):
    key = load_key(paths_for(built, SET).key)
    items = {item.item_id: item for item in load_items(paths_for(built, SET).items)}

    for item_id, item_key in key.items():
        if item_key.kind == "perturbation":
            number = int(item_key.paper_key[1:]) + 10
            expected = f"{item_key.field} value with {number + 1} items of {item_key.paper_key}"
            assert items[item_id].value == expected
            assert items[item_id].chunks == [c.text for c in chunks_of(item_key.paper_key)]


def test_ids_are_opaque_and_the_order_is_shuffled_by_a_fixed_seed(
    built: Path, tmp_path: Path, gold_dir: Path
):
    first = kinds(built)
    other = tmp_path / "other"
    write_run(other, BASE_RUN)
    write_run(other, K2_RUN)
    build(other, gold_dir, V1_SPEC, v1_roles(K2_RUN, BASE_RUN))

    assert list(first) == [f"i{number:02d}" for number in range(1, 31)]
    assert list(first.values()) != sorted(first.values())
    assert kinds(other) == first
    assert (paths_for(other, SET).items / "i01.json").read_text() == (
        paths_for(built, SET).items / "i01.json"
    ).read_text()


def test_the_label_sheet_and_the_items_hide_kind_and_source(built: Path):
    paths = paths_for(built, SET)
    rows = list(csv.DictReader(paths.labels.open(encoding="utf-8")))
    item_text = (paths.items / "i01.json").read_text()

    assert list(rows[0]) == ["item_id", "label", "uninformative", "note"]
    assert len(rows) == 30
    assert all(not row["label"] for row in rows)
    for hidden in ("natural", "leave_one_out", "swap", "perturbation", K2_RUN, BASE_RUN):
        assert hidden not in paths.labels.read_text()
        assert hidden not in item_text
        assert hidden not in paths.review.read_text()


def test_building_again_refuses_to_overwrite_a_set_that_may_hold_labels(
    built: Path, gold_dir: Path
):
    with pytest.raises(ValueError, match="already exists"):
        build(built, gold_dir, V1_SPEC, v1_roles(K2_RUN, BASE_RUN))


def fill_labels(data_root: Path, label_for: Any) -> None:
    """Write the owner's labels: `label_for(kind)` gives the label word of each item."""
    paths = paths_for(data_root, SET)
    key = load_key(paths.key)
    rows = [
        {"item_id": i, "label": label_for(k.kind), "uninformative": "", "note": ""}
        for i, k in key.items()
    ]
    with paths.labels.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["item_id", "label", "uninformative", "note"])
        writer.writeheader()
        writer.writerows(rows)


def test_calibration_refuses_while_any_label_is_empty(built: Path):
    fill_labels(built, lambda kind: "supported")
    paths = paths_for(built, SET)
    text = paths.labels.read_text().replace("i05,supported", "i05,")
    paths.labels.write_text(text, encoding="utf-8")

    with pytest.raises(ValueError, match="1 items are still unlabelled.*i05"):
        load_labels(paths.labels)


def test_a_label_that_is_not_one_of_the_three_words_is_refused(built: Path):
    fill_labels(built, lambda kind: "maybe")

    with pytest.raises(ValueError, match="expected one of"):
        load_labels(paths_for(built, SET).labels)


def key_of(kind: str, number: int) -> ItemKey:
    return ItemKey(kind=kind, source_run="r", paper_key=f"P{number}", field="method")


def scenario(
    *,
    n: int,
    unfaithful: list[str],
    caught: int,
    faithful_judged_unfaithful: int,
    caught_first: list[int] | None = None,
):
    """n items: the first len(unfaithful) are unfaithful (their kinds given); the judge catches
    `caught` of them (the ones at `caught_first` positions first) and flags
    `faithful_judged_unfaithful` faithful ones."""
    key = {
        f"i{k}": key_of(unfaithful[k] if k < len(unfaithful) else "natural", k) for k in range(n)
    }
    labels = {
        f"i{k}": OwnerLabel(label="unsupported" if k < len(unfaithful) else "supported")
        for k in range(n)
    }
    order = caught_first if caught_first is not None else list(range(len(unfaithful)))
    flagged = set(order[:caught]) | {len(unfaithful) + j for j in range(faithful_judged_unfaithful)}
    verdicts = {
        f"i{k}": Judgment(
            key=f"k{k}",
            paper_key=f"i{k}",
            field="method",
            value="v",
            verdict=FaithfulnessVerdict(
                verdict="unsupported" if k in flagged else "supported", support_quote="", reason="r"
            ),
        )
        for k in range(n)
    }
    return agreement(labels, verdicts, key)


EIGHT = ["natural"] * 5 + ["swap"] * 3


@pytest.mark.parametrize(
    ("wrong", "passed"),
    [(3, True), (4, False)],
    ids=["26 of 30 agree", "25 of 30 agree"],
)
def test_the_agreement_threshold_is_26_of_30(wrong: int, passed: bool):
    result = scenario(n=30, unfaithful=EIGHT, caught=7, faithful_judged_unfaithful=wrong)

    assert result.agree == (26 if passed else 25)
    assert result.passed is passed


@pytest.mark.parametrize(("caught", "passed"), [(7, True), (6, False)], ids=["7 of 8", "6 of 8"])
def test_the_gate_needs_7_of_8_unfaithful_values_caught(caught: int, passed: bool):
    result = scenario(
        n=30,
        unfaithful=EIGHT,
        caught=caught,
        faithful_judged_unfaithful=0,
        caught_first=[0, 1, 2, 3, 4, 5, 6, 7],
    )

    assert result.caught == caught
    assert result.passed is passed


@pytest.mark.parametrize(
    ("hard_caught", "passed"), [(4, True), (3, False)], ids=["4 of 5", "3 of 5"]
)
def test_the_gate_needs_4_of_5_hard_unfaithful_values_caught(hard_caught: int, passed: bool):
    unfaithful = ["natural"] * 5 + ["swap"] * 11
    order = [*range(5 - hard_caught, 5), *range(5, 16), *range(5 - hard_caught)]
    result = scenario(
        n=30, unfaithful=unfaithful, caught=11 + hard_caught, faithful_judged_unfaithful=0,
        caught_first=order,
    )  # fmt: skip

    assert result.caught >= 14
    assert result.hard_caught == hard_caught
    assert result.passed is passed


@pytest.mark.parametrize(("wrong", "passed"), [(3, True), (4, False)], ids=["30 of 34", "29 of 34"])
def test_a_set_of_34_items_needs_30_agreements(wrong: int, passed: bool):
    result = scenario(n=34, unfaithful=EIGHT, caught=7, faithful_judged_unfaithful=wrong)

    assert result.agree == (30 if passed else 29)
    assert result.passed is passed


def test_the_table_recall_by_kind_and_format_failures_are_reported():
    key = {
        f"i{k}": key_of(kind, k) for k, kind in enumerate(["natural", "natural", "swap", "natural"])
    }
    labels = {
        "i0": OwnerLabel(label="unsupported"),
        "i1": OwnerLabel(label="partial"),
        "i2": OwnerLabel(label="unsupported"),
        "i3": OwnerLabel(label="supported"),
    }

    def judgment(item: str, verdict: str | None) -> Judgment:
        return Judgment(
            key=item,
            paper_key=item,
            field="method",
            value="v",
            verdict=None
            if verdict is None
            else FaithfulnessVerdict(verdict=verdict, support_quote="", reason="r"),
            flags=["format_failure"] if verdict is None else [],
        )

    verdicts = {
        "i0": judgment("i0", "unsupported"),
        "i1": judgment("i1", None),
        "i2": judgment("i2", "supported"),
        "i3": judgment("i3", "supported"),
    }

    result = agreement(labels, verdicts, key)

    assert result.table == {
        "faithful_faithful": 1,
        "faithful_unfaithful": 0,
        "unfaithful_faithful": 1,
        "unfaithful_unfaithful": 1,
        "format_failure": 1,
    }
    assert result.recall_by_kind == {"natural": 0.5, "swap": 0.0}
    assert result.format_failures == 1
    assert (result.unfaithful, result.caught, result.hard, result.hard_caught) == (3, 1, 2, 1)


def test_a_quote_that_is_not_in_the_context_counts_as_unfaithful():
    flagged = Judgment(
        key="k",
        paper_key="i0",
        field="method",
        value="v",
        verdict=FaithfulnessVerdict(verdict="supported", support_quote="x", reason="r"),
        flags=["quote_not_in_context"],
    )

    result = agreement(
        {"i0": OwnerLabel(label="unsupported")}, {"i0": flagged}, {"i0": key_of("natural", 0)}
    )

    assert result.table["unfaithful_unfaithful"] == 1


def test_an_uninformative_value_counts_as_faithful_for_the_owner():
    assert OwnerLabel(label="unsupported", uninformative=True).faithful
    assert OwnerLabel(label="supported").faithful
    assert not OwnerLabel(label="partial").faithful


def test_hard_kinds_exclude_swaps():
    assert HARD_KINDS == ("natural", "leave_one_out", "perturbation")


def test_shortfall_names_how_many_items_to_add_for_unfaithful_and_for_hard_values():
    key = {"a": key_of("swap", 1), "b": key_of("swap", 2), "c": key_of("natural", 3)}
    labels = {k: OwnerLabel(label="unsupported") for k in key}

    message = shortfall(owner_counts(labels, key))

    assert "3 unfaithful (need 8) and 1 hard unfaithful (need 5)" in message
    assert "top-up 5" in message
    enough = {f"i{k}": key_of("natural", k) for k in range(8)}
    assert shortfall(owner_counts({k: OwnerLabel(label="partial") for k in enough}, enough)) == ""
    swaps = {f"i{k}": key_of("swap", k) for k in range(8)}
    assert "top-up 5" in shortfall(
        owner_counts({k: OwnerLabel(label="partial") for k in swaps}, swaps)
    )


def test_top_up_adds_leftover_leave_one_out_items_first_then_perturbations(
    built: Path, gold_dir: Path
):
    fill_labels(built, lambda kind: "supported")
    before = load_key(paths_for(built, SET).key)

    added = top_up(built, gold_dir, 12, SET)

    key = load_key(paths_for(built, SET).key)
    new = [key[i] for i in added]
    assert added == [f"i{number}" for number in range(31, 43)]
    assert [k.kind for k in new[:3]] == ["leave_one_out"] * 3 or new[0].kind == "leave_one_out"
    assert {k.kind for k in new} <= {"leave_one_out", "perturbation"}
    assert [k.kind for k in new] == sorted(
        (k.kind for k in new), key=["leave_one_out", "perturbation"].index
    )
    used = [(k.kind, k.source_run, k.paper_key, k.field) for k in key.values()]
    assert len(used) == len(set(used))
    assert set(before) <= set(key)
    assert len(load_items(paths_for(built, SET).items)) == 42


def test_top_up_keeps_the_owners_labels_and_adds_blank_rows(built: Path, gold_dir: Path):
    fill_labels(built, lambda kind: "supported")

    top_up(built, gold_dir, 2, SET)

    rows = list(csv.DictReader(paths_for(built, SET).labels.open(encoding="utf-8")))
    assert len(rows) == 32
    assert all(row["label"] == "supported" for row in rows[:30])
    assert all(row["label"] == "" for row in rows[30:])
    assert "i31" in paths_for(built, SET).review.read_text()


def test_top_up_refuses_more_items_than_can_be_built(built: Path, gold_dir: Path):
    with pytest.raises(ValueError, match="top-up items can be built"):
        top_up(built, gold_dir, 500, SET)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Sample of 120 users", "Sample of 121 users"),
        ("accuracy 0.85 on 120 items", "accuracy 0.95 on 120 items"),
        ("accuracy 0.42", "accuracy 0.52"),
        ("rate 3.9", "rate 4.0"),
        ("n=7 and 8", "n=8 and 8"),
        ("no number here", None),
    ],
)
def test_the_perturbation_changes_only_the_first_number(value: str, expected: str | None):
    assert perturb_first_number(value) == expected


def test_a_decimal_keeps_its_places():
    assert Decimal("0.42") + Decimal("0.1") == Decimal("0.52")
    assert perturb_first_number("0.05") == "0.15"


def test_removing_quote_holders_keeps_the_other_chunks_and_orders_by_block_id():
    blocks = chunks_of("P1")
    quote = quote_of("P1", "method")

    kept = remove_quote_holders(list(reversed(blocks)), quote)

    assert kept == [b.text for b in blocks[1:]]
    assert not any(quote in text for text in kept)
    assert remove_quote_holders(blocks, "a quote that is not there") is None


class ScriptedJudge:
    """Judges a calibration item as the owner did, unless told to flip some answers."""

    tag = "gpt-oss:20b-ctx16k"
    identity = "digest+modelfile"
    ollama_version = "0.0.0"

    def __init__(self, answers: dict[str, str], flip: int = 0) -> None:
        self.answers = answers
        self.flip = flip
        self.calls = 0

    async def judge(self, system: str, user: str, schema: type[BaseModel]) -> BaseModel:
        self.calls += 1
        verdict = self.answers[user]
        if self.calls <= self.flip:
            verdict = "supported" if verdict != "supported" else "unsupported"
        quote = user.split("--- CHUNK 1 ---\n", 1)[1][:20]  # a span that is in the chunks
        return FaithfulnessVerdict(verdict=verdict, support_quote=quote, reason="r")  # type: ignore[arg-type]


def owner_answers(data_root: Path) -> dict[str, str]:
    """User message of each item -> the owner's verdict (natural items supported, the rest not)."""
    key = load_key(paths_for(data_root, SET).key)
    return {
        render_faithfulness_user(i.field, i.value, i.chunks): (
            "supported" if key[i.item_id].kind == "natural" else "unsupported"
        )
        for i in load_items(paths_for(data_root, SET).items)
    }


def run_calibration(judge: Any, data_root: Path, tmp_path: Path, **kwargs: Any):
    return asyncio.run(
        calibrate(
            judge,
            JUDGE_ID,
            data_root,
            set_name=SET,
            calibration_dir=tmp_path / "calibration",
            judge_file=tmp_path / "judge.json",
            **kwargs,
        )
    )


def test_a_judge_that_agrees_with_the_owner_passes_and_is_written_to_the_judge_file(
    built: Path, tmp_path: Path
):
    fill_labels(built, lambda kind: "supported" if kind == "natural" else "unsupported")

    result = run_calibration(ScriptedJudge(owner_answers(built)), built, tmp_path)

    assert result.passed and result.agree == 30
    judge_file = read_json(tmp_path / "judge.json")
    assert judge_file["judge_id"] == JUDGE_ID
    assert judge_file["calibration"]["attempts"] == 1
    assert judge_file["identity"] == "digest+modelfile"
    attempts = list((tmp_path / "calibration" / SET / JUDGE_ID).glob("*.json"))
    assert len(attempts) == 1 and read_json(attempts[0])["format_failures"] == 0


def test_a_judge_that_fails_is_recorded_but_not_selected(built: Path, tmp_path: Path):
    fill_labels(built, lambda kind: "supported" if kind == "natural" else "unsupported")
    answers = dict.fromkeys(owner_answers(built), "supported")

    result = run_calibration(ScriptedJudge(answers), built, tmp_path)

    assert not result.passed
    assert not (tmp_path / "judge.json").exists()
    assert len(list((tmp_path / "calibration" / SET / JUDGE_ID).glob("*.json"))) == 1


def test_calibration_refuses_an_unlabelled_set_and_a_set_that_is_too_small(
    built: Path, tmp_path: Path
):
    with pytest.raises(ValueError, match="still unlabelled"):
        run_calibration(ScriptedJudge({}), built, tmp_path)

    fill_labels(built, lambda kind: "supported")
    with pytest.raises(ValueError, match="top-up"):
        run_calibration(ScriptedJudge({}), built, tmp_path)


def test_repeat_needs_a_selected_judge_and_records_how_many_items_changed(
    built: Path, tmp_path: Path
):
    fill_labels(built, lambda kind: "supported" if kind == "natural" else "unsupported")
    answers = owner_answers(built)
    with pytest.raises(ValueError, match="--repeat needs"):
        run_calibration(ScriptedJudge(answers), built, tmp_path, repeat=True)
    run_calibration(ScriptedJudge(answers), built, tmp_path)

    repeated = ScriptedJudge(answers, flip=2)
    result = run_calibration(repeated, built, tmp_path, repeat=True)

    assert repeated.calls == 30
    assert result.repeat_diff == 2
    assert read_json(tmp_path / "judge.json")["calibration"]["repeat_diff"] == 2
    assert read_json(tmp_path / "judge.json")["calibration"]["attempts"] == 1


K3_RUN = "k3-run"


def test_a_second_set_repeats_no_paper_field_value_of_the_first(built: Path, gold_dir: Path):
    write_run(built, K3_RUN)
    roles = Roles(K3_RUN, (K3_RUN, BASE_RUN, K2_RUN), K3_RUN, K3_RUN)

    small = replace(V2_SPEC, natural=4, leave_one_out=2, swap=2, total=10)
    build(built, gold_dir, small, roles)

    first = {
        (load_key(paths_for(built, SET).key)[i.item_id].paper_key, i.field, i.value)
        for i in load_items(paths_for(built, SET).items)
    }
    second_key = load_key(paths_for(built, V2_SPEC.name).key)
    second = load_items(paths_for(built, V2_SPEC.name).items)
    assert len(second) == 10
    assert not any((second_key[i.item_id].paper_key, i.field, i.value) in first for i in second)
    counts = [second_key[i.item_id].kind for i in second]
    assert (counts.count("natural"), counts.count("leave_one_out"), counts.count("swap")) == (
        4,
        2,
        2,
    )
    assert read_json(paths_for(built, V2_SPEC.name).meta)["roles"]["natural"] == K3_RUN


def test_a_set_name_gives_each_set_its_own_folder(built: Path):
    assert paths_for(built, "calibration_v1").root.name == "calibration_v1"
    assert paths_for(built, "calibration_v2").root.name == "calibration_v2"
    assert paths_for(built, "calibration_v1").root != paths_for(built, "calibration_v2").root


def test_the_review_page_states_the_labelling_guideline(built: Path):
    page = paths_for(built, SET).review.read_text()

    assert "clearly implied" in page and "inference leap" in page


def test_rescoring_stored_verdicts_makes_no_call_and_uses_the_fixed_quote_check(
    built: Path, tmp_path: Path
):
    fill_labels(built, lambda kind: "supported" if kind == "natural" else "unsupported")
    run_calibration(ScriptedJudge(owner_answers(built)), built, tmp_path)
    paths = paths_for(built, SET)
    sha = next((paths.judgments / JUDGE_ID).glob("*.json")).stem
    stored = json.loads((paths.judgments / JUDGE_ID / f"{sha}.json").read_text("utf-8"))
    for judgment in stored.values():
        judgment["flags"] = ["quote_not_in_context"]
    (paths.judgments / JUDGE_ID / f"{sha}.json").write_text(json.dumps(stored), encoding="utf-8")

    result, judgments = rescore(JUDGE_ID, built, SET, sha, calibration_dir=tmp_path / "calibration")

    assert result.passed and result.agree == 30
    assert all(not j.flags for j in judgments.values())


def test_roles_survive_the_meta_file_and_the_old_v1_meta_is_still_read():
    roles = Roles("n", ("a", "b"), "s", "p")

    assert roles_from_meta(json.loads(json.dumps({"roles": asdict(roles)}))) == roles
    assert roles_from_meta({"k2_run": "k2", "base_run": "base"}) == v1_roles("k2", "base")


def test_no_select_records_the_attempt_without_changing_judge_json(built: Path, tmp_path: Path):
    fill_labels(built, lambda kind: "supported" if kind == "natural" else "unsupported")
    existing = {"judge_id": "other-judge", "identity": "old"}
    (tmp_path / "judge.json").write_text(json.dumps(existing), encoding="utf-8")

    result = run_calibration(ScriptedJudge(owner_answers(built)), built, tmp_path, no_select=True)

    assert result.passed and result.agree == 30
    assert read_json(tmp_path / "judge.json") == existing
    attempts = list((tmp_path / "calibration" / SET / JUDGE_ID).glob("*.json"))
    assert len(attempts) == 1 and read_json(attempts[0])["passed"] is True

    with pytest.raises(ValueError, match="cannot be combined"):
        run_calibration(
            ScriptedJudge(owner_answers(built)), built, tmp_path, repeat=True, no_select=True
        )
