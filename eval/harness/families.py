"""The judge family rule (`docs/designs/phase2b.md` S3): no judge from a family it grades."""

from collections.abc import Iterable

# qwen is the generating model; llama, gemma and mistral are the families Block D may test.
# DeepSeek-R1 distills have qwen or llama base weights.
BARRED_PREFIXES = ("qwen", "llama", "gemma", "mistral", "deepseek-r1")
JUDGE_PREFIXES = ("gpt-oss", "phi")


def family_of(tag: str) -> str | None:
    """The family prefix a model tag starts with, or None when it starts with none we know."""
    lowered = tag.lower()
    return next(
        (prefix for prefix in (*BARRED_PREFIXES, *JUDGE_PREFIXES) if lowered.startswith(prefix)),
        None,
    )


def check_judge_family(judge_tag: str, run_models: Iterable[str]) -> None:
    """Raise on a barred or non-judge family, or a family shared with a run model.

    `run_models` are the run's role models (`provenance.models.values()`), not the embedder.
    """
    family = family_of(judge_tag)
    if family in BARRED_PREFIXES:
        raise ValueError(f"judge '{judge_tag}' is from the barred family '{family}'")
    if family is None:
        raise ValueError(
            f"judge '{judge_tag}' is not from an allowed judge family {list(JUDGE_PREFIXES)}"
        )
    clashing = sorted({tag for tag in run_models if family_of(tag) == family})
    if clashing:
        raise ValueError(
            f"judge '{judge_tag}' shares the family '{family}' with run model {clashing}"
        )
