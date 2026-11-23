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
