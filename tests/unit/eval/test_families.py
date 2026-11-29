import pytest

from eval.harness.families import BARRED_PREFIXES, JUDGE_PREFIXES, check_judge_family

RUN_MODELS = ["qwen2.5-coder:7b-ctx16k"]


def test_the_barred_and_judge_prefixes_are_those_of_the_design():
    assert BARRED_PREFIXES == ("qwen", "llama", "gemma", "mistral", "deepseek-r1")
    assert JUDGE_PREFIXES == ("gpt-oss", "phi")


@pytest.mark.parametrize(
    "tag",
    ["qwen2.5:7b", "llama3.1:8b", "gemma2:9b", "mistral:7b", "deepseek-r1:14b", "DeepSeek-R1:8b"],
)
def test_a_barred_family_cannot_judge(tag: str):
    with pytest.raises(ValueError, match="barred family"):
        check_judge_family(tag, RUN_MODELS)


def test_a_tag_that_is_not_an_allowed_judge_is_refused():
    with pytest.raises(ValueError, match="not from an allowed judge family"):
        check_judge_family("granite3:8b", RUN_MODELS)


@pytest.mark.parametrize("tag", ["gpt-oss:20b-ctx16k", "phi4:14b-ctx16k"])
def test_an_allowed_judge_passes_against_a_qwen_run(tag: str):
    check_judge_family(tag, RUN_MODELS)


def test_a_judge_sharing_a_prefix_with_a_run_model_is_refused():
    with pytest.raises(ValueError, match="shares the family 'phi'"):
        check_judge_family("phi4:14b-ctx16k", ["qwen2.5-coder:7b", "phi3:mini"])


def test_the_embedding_model_is_not_a_run_model():
    provenance = {
        "models": {"extraction": "qwen2.5-coder:7b-ctx16k"},
        "embedding_model": "phi-embedder",
    }

    check_judge_family("phi4:14b-ctx16k", provenance["models"].values())
