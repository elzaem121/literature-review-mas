import hashlib
from pathlib import Path

import pytest

from eval.harness import ollama_models
from eval.harness.ollama_models import (
    CLUSTER_PREFIX,
    OllamaModelsError,
    identity,
    load_models_file,
    main,
)

DERIVED = "qwen2.5-coder:7b-ctx16k"
BASE = "qwen2.5-coder:7b"
LISTING = "NAME ID SIZE MODIFIED\n{rows}\n"


@pytest.fixture
def models_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A models file with one line, its Modelfile, and the module pointed at both."""
    modelfile = tmp_path / "Modelfile"
    modelfile.write_text(f"FROM {BASE}\nPARAMETER num_ctx 16384\n", encoding="utf-8")
    path = tmp_path / "models.txt"
    path.write_text(
        f"# a comment\n\n{DERIVED} {modelfile.name} {BASE} dae161e27b0e  # trailing\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ollama_models, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(ollama_models, "MODELS_FILE", path)
    return path


class FakeOllama:
    """Answers the `ollama` commands; `commands` records every command run."""

    def __init__(self, base_id: str = "dae161e27b0e", derived_ctx: int | None = None):
        self.commands: list[tuple[list[str], str | None]] = []
        self.base_id = base_id
        self.derived_ctx = derived_ctx

    def __call__(self, cmd: list[str], stdin: str | None = None) -> str:
        self.commands.append((cmd, stdin))
        words = cmd[len(CLUSTER_PREFIX) :] if cmd[: len(CLUSTER_PREFIX)] == CLUSTER_PREFIX else cmd
        if words[:2] == ["ollama", "list"]:
            rows = f"{BASE} {self.base_id} 4.7GB 1 week ago"
            if self.derived_ctx is not None:
                rows += f"\n{DERIVED} ffffffffffff 4.7GB 1 day ago"
            return LISTING.format(rows=rows)
        if words[:2] == ["ollama", "show"]:
            return f"stop <|im_end|>\nnum_ctx {self.derived_ctx}\n"
        return ""


def test_the_models_file_skips_comments_and_blank_lines_and_reads_the_columns(models_file: Path):
    lines = load_models_file(models_file)

    assert [(x.derived_tag, x.base_tag, x.pinned_base_digest) for x in lines] == [
        (DERIVED, BASE, "dae161e27b0e")
    ]
    assert lines[0].modelfile == models_file.parent / "Modelfile"


def test_a_line_with_the_wrong_number_of_columns_is_refused(tmp_path: Path):
    path = tmp_path / "models.txt"
    path.write_text("only three columns\n", encoding="utf-8")

    with pytest.raises(OllamaModelsError, match="models.txt:1: expected 4 columns"):
        load_models_file(path)


def test_a_digest_that_is_not_the_pinned_one_exits_with_both_digests(
    models_file: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(ollama_models, "run", FakeOllama(base_id="0123456789ab"))

    with pytest.raises(SystemExit) as error:
        main(["--where", "local"])

    assert error.value.code != 0
    assert "0123456789ab" in str(error.value) and "dae161e27b0e" in str(error.value)


def test_an_existing_model_with_the_right_num_ctx_is_skipped(
    models_file: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    fake = FakeOllama(derived_ctx=16384)
    monkeypatch.setattr(ollama_models, "run", fake)

    assert main(["--where", "local"]) == 0

    assert "nothing to do" in capsys.readouterr().out
    assert not any("create" in " ".join(cmd) for cmd, _ in fake.commands)


def test_a_missing_model_is_created_from_the_modelfile_on_stdin(
    models_file: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    fake = FakeOllama()
    monkeypatch.setattr(ollama_models, "run", fake)

    assert main(["--where", "local"]) == 0

    assert fake.commands[0] == (["ollama", "pull", BASE], None)
    create, stdin = fake.commands[-1]
    assert create[:2] == ["sh", "-c"]
    assert f"ollama create {DERIVED} -f" in create[2]
    assert stdin == f"FROM {BASE}\nPARAMETER num_ctx 16384\n"
    assert "nothing to do" not in capsys.readouterr().out


def test_a_model_with_another_num_ctx_is_created_again(
    models_file: Path, monkeypatch: pytest.MonkeyPatch
):
    fake = FakeOllama(derived_ctx=2048)
    monkeypatch.setattr(ollama_models, "run", fake)

    main(["--where", "local"])

    assert fake.commands[-1][0][:2] == ["sh", "-c"]


def test_the_cluster_commands_run_in_the_ollama_pod(
    models_file: Path, monkeypatch: pytest.MonkeyPatch
):
    fake = FakeOllama()
    monkeypatch.setattr(ollama_models, "run", fake)

    main(["--where", "cluster"])

    assert CLUSTER_PREFIX[:6] == [
        "kubectl",
        "exec",
        "-i",
        "-n",
        "mas-project",
        "deploy/ollama-deployment",
    ]
    assert all(cmd[: len(CLUSTER_PREFIX)] == CLUSTER_PREFIX for cmd, _ in fake.commands)
    assert fake.commands[0][0][len(CLUSTER_PREFIX) :] == ["ollama", "pull", BASE]


def test_the_identity_of_a_listed_tag_is_the_pinned_digest_and_the_modelfile_hash(
    models_file: Path,
):
    modelfile_hash = hashlib.sha256((models_file.parent / "Modelfile").read_bytes()).hexdigest()

    assert identity(DERIVED, {DERIVED: "full-digest"}, models_file) == (
        f"dae161e27b0e+{modelfile_hash[:12]}"
    )


def test_the_identity_of_an_unlisted_tag_is_its_ollama_digest(models_file: Path):
    assert identity("llama3", {"llama3": "bbb222"}, models_file) == "bbb222"
