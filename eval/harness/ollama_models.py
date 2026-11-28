"""Create the derived Ollama models: `python -m eval.harness.ollama_models --where cluster|local`.

Each line of `eval/ollama/models.txt` names a derived model, its Modelfile, its base model and the
pinned digest of the base. The base is pulled and checked against the pin, and the derived model is
created unless it already exists with the Modelfile's `num_ctx`.
"""

import argparse
import hashlib
import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from src.llm.ollama import LATEST_TAG, NUM_CTX_PARAMETER

REPO_ROOT = Path(__file__).resolve().parents[2]
MODELS_FILE = REPO_ROOT / "eval" / "ollama" / "models.txt"
CLUSTER_PREFIX = ["kubectl", "exec", "-i", "-n", "mas-project", "deploy/ollama-deployment", "--"]
COLUMNS = 4
MODELFILE_HASH_LENGTH = 12
NUM_CTX_LINE = re.compile(r"^PARAMETER\s+num_ctx\s+(\d+)\s*$", re.MULTILINE | re.IGNORECASE)


class OllamaModelsError(RuntimeError):
    """A models file line is malformed, a command failed, or a base model is not the pinned one."""


@dataclass(frozen=True)
class ModelLine:
    """One derived model of `eval/ollama/models.txt`."""

    derived_tag: str
    modelfile: Path
    base_tag: str
    pinned_base_digest: str


def load_models_file(path: Path) -> list[ModelLine]:
    """Read the models file: whitespace-separated columns, `#` comments, repo-relative paths."""
    lines: list[ModelLine] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        text = raw.split("#", 1)[0].split()
        if not text:
            continue
        if len(text) != COLUMNS:
            raise OllamaModelsError(
                f"{path}:{number}: expected {COLUMNS} columns "
                f"(derived_tag modelfile base_tag pinned_base_digest), got {len(text)}"
            )
        derived_tag, modelfile, base_tag, digest = text
        lines.append(ModelLine(derived_tag, REPO_ROOT / modelfile, base_tag, digest))
    return lines


def identity(tag: str, digests: dict[str, str], models_file: Path | None = None) -> str:
    """A model's identity: pinned base digest plus Modelfile hash if listed, else its digest."""
    for line in load_models_file(models_file or MODELS_FILE):
        if line.derived_tag == tag:
            modelfile_hash = hashlib.sha256(line.modelfile.read_bytes()).hexdigest()
            return f"{line.pinned_base_digest}+{modelfile_hash[:MODELFILE_HASH_LENGTH]}"
    return digests[tag]


def run(cmd: list[str], stdin: str | None = None) -> str:
    """Run one command and return its output; the only subprocess call, replaced in tests."""
    result = subprocess.run(
        cmd,
        input=stdin,
        stdin=None if stdin is not None else subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise OllamaModelsError(f"`{shlex.join(cmd)}` failed: {result.stderr.strip()}")
    return result.stdout


def _in_pod_or_local(where: str, cmd: list[str], stdin: str | None = None) -> str:
    """Run a command locally, or in the cluster's Ollama pod."""
    prefix = CLUSTER_PREFIX if where == "cluster" else []
    return run([*prefix, *cmd], stdin)


def _ollama(where: str, *args: str) -> str:
    """Run an `ollama` command locally, or in the cluster's Ollama pod."""
    return _in_pod_or_local(where, ["ollama", *args])


def _listed_ids(listing: str) -> dict[str, str]:
    """The ID column of `ollama list` per model name, without the header row."""
    rows = [line.split() for line in listing.splitlines()[1:] if line.strip()]
    return {row[0]: row[1] for row in rows}


def _full_name(tag: str) -> str:
    return tag if ":" in tag else f"{tag}{LATEST_TAG}"


def _modelfile_num_ctx(line: ModelLine) -> int:
    """The `num_ctx` that the derived model's Modelfile sets."""
    match = NUM_CTX_LINE.search(line.modelfile.read_text(encoding="utf-8"))
    if not match:
        raise OllamaModelsError(f"{line.modelfile} sets no num_ctx")
    return int(match.group(1))


def _ensure_model(line: ModelLine, where: str) -> bool:
    """Pull the base, check its pin, create the derived model if needed; True if one was created."""
    _ollama(where, "pull", line.base_tag)
    listed = _listed_ids(_ollama(where, "list"))
    base_id = listed.get(_full_name(line.base_tag))
    if base_id is None:
        raise OllamaModelsError(f"base model '{line.base_tag}' is not listed after the pull")
    if not base_id.startswith(line.pinned_base_digest):
        raise OllamaModelsError(
            f"base model '{line.base_tag}' has digest {base_id}, "
            f"but {line.pinned_base_digest} is pinned in {MODELS_FILE.name}"
        )
    wanted = _modelfile_num_ctx(line)
    if _full_name(line.derived_tag) in listed:
        shown = _ollama(where, "show", line.derived_tag, "--parameters")
        current = NUM_CTX_PARAMETER.search(shown)
        if current and int(current.group(1)) == wanted:
            print(f"{line.derived_tag}: exists with num_ctx {wanted}")
            return False
    path = shlex.quote(f"/tmp/{line.derived_tag}.Modelfile")
    tag = shlex.quote(line.derived_tag)
    _in_pod_or_local(
        where,
        ["sh", "-c", f"cat > {path} && ollama create {tag} -f {path}"],
        line.modelfile.read_text(encoding="utf-8"),
    )
    print(f"{line.derived_tag}: created from {line.base_tag}")
    return True


def main(argv: list[str] | None = None) -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description="Create the derived Ollama models.")
    parser.add_argument("--where", choices=["cluster", "local"], required=True)
    args = parser.parse_args(argv)
    try:
        created = [_ensure_model(line, args.where) for line in load_models_file(MODELS_FILE)]
    except (OllamaModelsError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    if not any(created):
        print("nothing to do")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
