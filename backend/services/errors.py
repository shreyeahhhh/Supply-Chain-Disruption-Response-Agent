"""Service-level exceptions for ingestion and retrieval (T5).

Retrieval never fabricates evidence: every failure is either raised as one of these types or
reported as an explicit ``retrieval_error`` / ``index_outdated`` assessment.
"""

from __future__ import annotations


class KnowledgeError(RuntimeError):
    """Base class for knowledge ingestion and retrieval failures."""


class IngestionError(KnowledgeError):
    """The knowledge pack cannot be ingested (invalid manifest, checksum mismatch, missing approver...)."""


class DocumentParseError(IngestionError):
    """A PDF cannot be opened or its text does not match the manifest/source."""


class EmbeddingError(KnowledgeError):
    """The embedding model could not be loaded or failed to encode text."""


class VectorIndexError(KnowledgeError):
    """The FAISS index is missing, corrupt or inconsistent with its recorded checksum."""


class RetrievalError(KnowledgeError):
    """Retrieval could not be performed; callers route to manual review (retrieval_error)."""


# ---- LLM / scenario generation (T7) --------------------------------------------------------
class GenerationError(RuntimeError):
    """Base class for scenario-generation failures. ``manual_review_reason`` names the T2 reason code."""

    manual_review_reason = "provider_error"


class ModelProviderError(GenerationError):
    """Groq unavailable, timed out, unauthorised, or rate limited beyond the time budget."""

    def __init__(self, message: str, *, kind: str = "provider_error", diagnostics: dict | None = None):
        super().__init__(message)
        self.kind = kind  # provider_error | timeout | auth | rate_limited
        self.diagnostics = diagnostics or {}

    @property
    def manual_review_reason(self) -> str:  # type: ignore[override]
        return "rate_limited" if self.kind == "rate_limited" else "provider_error"


class ModelOutputError(GenerationError):
    """The model's output failed strict schema or post-validation (after the single re-ask)."""

    manual_review_reason = "model_output_invalid"

    def __init__(self, message: str, *, errors: list[str] | None = None, diagnostics: dict | None = None):
        super().__init__(message)
        self.errors = errors or []
        self.diagnostics = diagnostics or {}


class ContextBudgetExceeded(GenerationError):
    """The prompt would not fit the configured token budget; nothing was sent (plan §5.5a)."""

    manual_review_reason = "context_budget_exceeded"


class GenerationPreconditionError(GenerationError):
    """Generation refused before any model call (evidence not fully usable, or no eligible options)."""

    def __init__(self, message: str, *, reason: str):
        super().__init__(message)
        self.manual_review_reason = reason
