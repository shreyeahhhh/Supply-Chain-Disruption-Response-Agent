"""Validated application settings loaded from environment variables (and an optional .env file).

Secrets (the Groq API key) are held as ``SecretStr`` and are never included in
``public_dict()``, logs, API responses or persisted configuration.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

BACKEND_ROOT = Path(__file__).resolve().parents[1]

# Fixed by BRD section 15 ("one fixed embedding model and one vector store") and the
# approved plan; deliberately NOT configurable through the environment.
EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIMENSION = 384
TOP_K = 3
LLM_PROVIDER = "groq"

DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
)


class SettingsError(ValueError):
    """Raised when the environment contains an invalid configuration."""


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # --- storage -----------------------------------------------------------
    storage_dir: Path = Field(default=BACKEND_ROOT / "storage")
    app_db_filename: str = "app.db"
    checkpoint_db_filename: str = "checkpoints.db"
    index_dirname: str = "index"
    # Draft knowledge versions awaiting Domain Expert approval (decisions are stored per environment).
    knowledge_drafts_dir: Path = Field(default=BACKEND_ROOT / "knowledge_drafts")

    # --- API ---------------------------------------------------------------
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    max_upload_bytes: int = Field(default=65_536, gt=0, le=1_048_576)
    # Frontend demo identity directory (GET /identities). Identification only, not authentication (A9).
    demo_identity_directory: bool = True

    # --- LLM (Groq only) ---------------------------------------------------
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"
    # Models an Administrator may select in the app (comma-separated in .env); the configured model is always included.
    groq_approved_models: tuple[str, ...] = ("openai/gpt-oss-120b",)
    groq_reasoning_effort: Literal["low", "medium", "high"] = "low"
    groq_timeout_s: float = Field(default=30.0, gt=0, le=120)
    groq_llm_time_budget_s: float = Field(default=45.0, gt=0, le=300)
    groq_max_rate_limit_waits: int = Field(default=1, ge=0, le=1)
    # Pre-flight prompt budget (plan §5.5a). Calibrated in T7 from Groq-reported usage; a prompt whose
    # conservative estimate exceeds it is never sent (manual review: context_budget_exceeded).
    # Default 6000: the live account limit measured in T7 is 8000 tokens/minute; ~2000 are reserved for completion.
    groq_max_prompt_tokens: int = Field(default=6000, ge=1000, le=120000)
    # Largest live completion observed in T7: 2,055 tokens (reasoning included); 3,000 leaves margin.
    groq_max_completion_tokens: int = Field(default=3000, ge=256, le=32768)

    # --- RAG ---------------------------------------------------------------
    chunk_size: int = Field(default=700, ge=500, le=800)
    chunk_overlap: int = Field(default=80, ge=50, le=100)
    # Minimum cosine score for a retrieved chunk to count as usable evidence (calibrated in T5 with
    # scripts/evaluate_retrieval.py). Below it the chunk is kept but marked below_threshold.
    retrieval_min_similarity: float = Field(default=0.30, ge=0.0, le=1.0)

    # --- workflow limits ---------------------------------------------------
    max_scenario_attempts: int = Field(default=2, ge=1, le=5)
    max_manual_review_retries: int = Field(default=2, ge=0, le=5)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _drop_wildcards(cls, value):
        if isinstance(value, str):
            value = value.split(",")
        return tuple(o.strip() for o in value if o and o.strip() and o.strip() != "*")

    @field_validator("groq_model")
    @classmethod
    def _model_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("GROQ_MODEL must not be blank")
        return value.strip()

    @field_validator("groq_approved_models", mode="before")
    @classmethod
    def _split_models(cls, value):
        if isinstance(value, str):
            value = value.split(",")
        return tuple(dict.fromkeys(m.strip() for m in value if m and m.strip()))

    @model_validator(mode="after")
    def _configured_model_is_approved(self):
        if self.groq_model not in self.groq_approved_models:
            object.__setattr__(self, "groq_approved_models", (self.groq_model, *self.groq_approved_models))
        return self

    @model_validator(mode="after")
    def _overlap_smaller_than_chunk(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        return self

    # --- derived paths -----------------------------------------------------
    @property
    def app_db_path(self) -> Path:
        return self.storage_dir / self.app_db_filename

    @property
    def checkpoint_db_path(self) -> Path:
        return self.storage_dir / self.checkpoint_db_filename

    @property
    def index_dir(self) -> Path:
        return self.storage_dir / self.index_dirname

    @property
    def groq_api_key_configured(self) -> bool:
        return self.groq_api_key is not None and bool(self.groq_api_key.get_secret_value().strip())

    def public_dict(self) -> dict:
        """Non-secret configuration suitable for logs, /ready and persisted run config."""
        return {
            "llm_provider": LLM_PROVIDER,
            "groq_model": self.groq_model,
            "groq_reasoning_effort": self.groq_reasoning_effort,
            "groq_timeout_s": self.groq_timeout_s,
            "groq_llm_time_budget_s": self.groq_llm_time_budget_s,
            "groq_max_rate_limit_waits": self.groq_max_rate_limit_waits,
            "groq_max_prompt_tokens": self.groq_max_prompt_tokens,
            "groq_max_completion_tokens": self.groq_max_completion_tokens,
            "groq_api_key_configured": self.groq_api_key_configured,
            "embedding_model": EMBEDDING_MODEL_NAME,
            "embedding_dimension": EMBEDDING_DIMENSION,
            "top_k": TOP_K,
            "chunk_size": self.chunk_size,
            "chunk_overlap": self.chunk_overlap,
            "retrieval_min_similarity": self.retrieval_min_similarity,
            "max_scenario_attempts": self.max_scenario_attempts,
            "max_manual_review_retries": self.max_manual_review_retries,
            "max_upload_bytes": self.max_upload_bytes,
            "demo_identity_directory": self.demo_identity_directory,
        }


_ENV_MAP = {
    "SUPPLY_CHAIN_STORAGE_DIR": "storage_dir",
    "SUPPLY_CHAIN_CORS_ORIGINS": "cors_origins",
    "MAX_UPLOAD_BYTES": "max_upload_bytes",
    "DEMO_IDENTITY_DIRECTORY": "demo_identity_directory",
    "GROQ_API_KEY": "groq_api_key",
    "GROQ_MODEL": "groq_model",
    "GROQ_APPROVED_MODELS": "groq_approved_models",
    "KNOWLEDGE_DRAFTS_DIR": "knowledge_drafts_dir",
    "GROQ_REASONING_EFFORT": "groq_reasoning_effort",
    "GROQ_TIMEOUT_S": "groq_timeout_s",
    "GROQ_LLM_TIME_BUDGET_S": "groq_llm_time_budget_s",
    "GROQ_MAX_RATE_LIMIT_WAITS": "groq_max_rate_limit_waits",
    "GROQ_MAX_PROMPT_TOKENS": "groq_max_prompt_tokens",
    "GROQ_MAX_COMPLETION_TOKENS": "groq_max_completion_tokens",
    "CHUNK_SIZE": "chunk_size",
    "CHUNK_OVERLAP": "chunk_overlap",
    "RETRIEVAL_MIN_SIMILARITY": "retrieval_min_similarity",
    "MAX_SCENARIO_ATTEMPTS": "max_scenario_attempts",
    "MAX_MANUAL_REVIEW_RETRIES": "max_manual_review_retries",
}


def load_settings(env: dict[str, str] | None = None, *, load_env_file: bool = True) -> Settings:
    """Build settings from ``env`` (defaults to ``os.environ``) and ``backend/.env``."""
    if env is None:
        if load_env_file:
            try:
                from dotenv import load_dotenv

                load_dotenv(BACKEND_ROOT / ".env", override=False)
            except ImportError:  # pragma: no cover - python-dotenv is a pinned dependency
                pass
        env = dict(os.environ)

    provider = env.get("LLM_PROVIDER", LLM_PROVIDER).strip().lower()
    if provider != LLM_PROVIDER:
        raise SettingsError(f"LLM_PROVIDER must be '{LLM_PROVIDER}' (got {provider!r}); no other provider is supported.")

    values = {field: env[key] for key, field in _ENV_MAP.items() if env.get(key, "").strip() != ""}
    try:
        return Settings(**values)
    except ValueError as exc:  # pydantic.ValidationError subclasses ValueError
        raise SettingsError(str(exc)) from exc


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
