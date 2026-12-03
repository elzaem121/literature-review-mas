"""Application settings, validated once at startup from the environment and `.env`."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

FULL_BODY_MIN_CONTEXT_LENGTH = 32768
DEFAULT_FULL_BODY_MAX_TOKENS = 27_500
DEFAULT_FULL_BODY_CHARS_PER_TOKEN = 3.2


class Settings(BaseSettings):
    """All configuration of the system; the only place that reads the environment."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    profile: Literal["local", "test"] = "local"
    ollama_base_url: str = "http://localhost:11434/v1"
    search_model: str = "qwen2.5-coder:7b-ctx16k"
    screening_model: str = "qwen2.5-coder:7b-ctx16k"
    extraction_model: str = "qwen3.6:35b-a3b-ctx32k"
    min_context_length: int = 16384  # smallest num_ctx a role model may have; 0 turns the check off
    truncation_margin_tokens: int = 256  # the prompt guard fires within this many tokens of num_ctx
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    context_full_body: bool = True
    full_body_max_tokens: int = Field(default=DEFAULT_FULL_BODY_MAX_TOKENS, gt=0)
    full_body_chars_per_token: float = Field(default=DEFAULT_FULL_BODY_CHARS_PER_TOKEN, gt=0)
    retrieval_exclude_references: bool = False
    extraction_prompt_version: Literal["v2", "v3"] = "v2"
    extraction_reasoning_effort: Literal["none", "low", "medium", "high"] | None = "none"
    extraction_thinking: bool | None = None
    extraction_max_tokens: int | None = Field(default=None, gt=0)
    repository_backend: Literal["memory", "postgres"] = "postgres"
    database_url: str | None = None
    openalex_email: str
    openalex_api_key: str | None = None
    langsmith_tracing: bool = False
    pdf_dir: Path = Path("pdfs_auto")
    eval_data_dir: Path | None = None  # local eval data folder; only eval commands need it

    @model_validator(mode="after")
    def _require_database_url_for_postgres(self) -> Self:
        if self.repository_backend == "postgres" and not self.database_url:
            raise ValueError("DATABASE_URL is required when REPOSITORY_BACKEND is 'postgres'")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the validated settings; raises a pydantic error if a required value is missing."""
    return Settings()
