"""Record types of the harness contract: adapters return them and scoring reads them."""

from typing import Any, Literal, get_args

from pydantic import BaseModel, Field

from eval.harness.judge_prompts import CorrectnessVerdict, FaithfulnessVerdict

ScoredField = Literal["method", "dataset", "task", "main_findings", "limitations"]
SCORED_FIELDS: tuple[str, ...] = get_args(ScoredField)
ContextSection = Literal[
    "method", "dataset", "task", "main_findings", "limitations", "front", "full"
]
ContextMode = Literal["fields", "full"]
ContextTier = Literal["no_refs", "body_only", "fields"]

CheckAnswer = Literal["yes", "no", "not_stated"]
LabelSource = Literal["model", "model_verified", "human"]
GoldDecision = Literal["include", "exclude", "uncertain"]
ModelDecision = Literal["include", "exclude", "uncertain", "failed"]
FieldStatus = Literal["found", "not_found"]
RunStatus = Literal["complete", "incomplete", "retrieval_only", "unseen", "search_only"]


class SearchRecord(BaseModel):
    """What one search call returned: the ranked papers and how the query was built."""

    papers: list[dict[str, Any]]
    synthetic_abstract: str
    fallback_used: bool


class ScreeningRecord(BaseModel):
    """The screener's decision for one paper; `error` is set only when the call failed."""

    paper_key: str
    decision: ModelDecision
    error: str | None = None
    reasoning: str = ""
    matched_inclusion: list[str] = Field(default_factory=list)
    matched_exclusion: list[str] = Field(default_factory=list)
    criterion_checks: dict[str, Any] | None = None


class RetrievedChunk(BaseModel):
    """One chunk retrieved for a field; `rank` and `page` are 1-based, `ordinal` starts at 0."""

    paper_key: str
    field: ScoredField
    rank: int = Field(ge=1)
    page: int = Field(ge=1)
    ordinal: int = Field(ge=0)
    text: str


class ContextBlock(BaseModel):
    """One chunk as it appears in the extraction prompt."""

    block_id: str
    section: ContextSection
    rank: int | None = None
    page: int = Field(ge=1)
    ordinal: int = Field(ge=0)
    text: str
    section_title: str | None = None
    section_role: str | None = None


class PaperContext(BaseModel):
    """The extraction context saved per paper in `context.json`."""

    mode: ContextMode
    prompt_version: str
    blocks: list[ContextBlock]
    prompt_chars: int = Field(ge=0)
    prompt_tokens: int = Field(ge=0)
    tier: ContextTier | None = None


class Retrieval(BaseModel):
    """What an adapter's `retrieve` call returns: prompt blocks, per-field ranking and mode."""

    blocks: list[ContextBlock]
    ranking: list[RetrievedChunk]
    mode: ContextMode = "fields"
    prompt_version: str = "v1"
    tier: ContextTier | None = None


class EvidenceRecord(BaseModel):
    """Verified evidence for one extracted field: the cited block, quote, page and ordinal."""

    block_id: str
    quote: str
    page: int = Field(ge=1)
    ordinal: int = Field(ge=0)


class FieldRecord(BaseModel):
    """The extractor's answer for one scored field, with optional v2 evidence fields."""

    paper_key: str
    field: ScoredField
    status: FieldStatus
    value: str
    block_id: str | None = None
    quote: str | None = None
    evidence: EvidenceRecord | None = None


class ExtractionOutput(BaseModel):
    """Everything one extraction call produced for a paper, kept for later judging."""

    fields: list[FieldRecord] = Field(default_factory=list)
    raw: dict[str, Any] | None = None
    error: str | None = None


class Timings(BaseModel):
    """Wall-clock seconds of one run; screening passes are listed in run order."""

    screening_pass_s: list[float] = Field(default_factory=list)
    screening_papers: int = Field(default=0, ge=0)
    retrieval_s: dict[str, float]
    extraction_s: dict[str, float]
    search_s: dict[str, float] | None = None


class RunProvenance(BaseModel):
    """What a run was made of; `status` is `incomplete` when an infrastructure error hit the run."""

    status: RunStatus
    incomplete_reason: str | None = None
    adapter: str
    git_commit: str
    started_at: str
    models: dict[str, str]
    ollama_digests: dict[str, str]
    prompt_versions: dict[str, str]
    context_length: int | Literal["ollama_default"] | None = None
    embedding_model: str
    chunker_version: str
    retrieval_top_k: int
    concurrency: int
    gold_version: str
    snapshot_retrieved_at: dict[str, str]
    context_lengths: dict[str, int | str] | None = None
    model_identities: dict[str, str] | None = None
    ollama_version: str | None = None
    context_settings: dict[str, Any] | None = None


JudgmentFlag = Literal["quote_not_in_context", "format_failure"]


class Judgment(BaseModel):
    """One judge verdict under its cache key; `paper_key` is the item id for calibration items."""

    key: str
    paper_key: str
    field: str
    value: str
    verdict: FaithfulnessVerdict | CorrectnessVerdict | None
    flags: list[JudgmentFlag] = Field(default_factory=list)


class CalibrationItem(BaseModel):
    """One value and the chunks it is judged against; the owner does not see its kind."""

    item_id: str
    field: ScoredField
    value: str
    chunks: list[str]


class CalibrationResult(BaseModel):
    """A judge's agreement with the owner's labels; `table` is the 2x2 plus format failures."""

    n: int
    agree: int
    unfaithful: int
    caught: int
    hard: int
    hard_caught: int
    table: dict[str, int]
    recall_by_kind: dict[str, float]
    format_failures: int
    passed: bool
    repeat_diff: int | None = None
