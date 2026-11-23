"""The single fixed embedding model (BRD §15): sentence-transformers/all-MiniLM-L6-v2, 384-d,
L2-normalised so that inner product equals cosine similarity.

The model is loaded lazily on first use and cached for the process lifetime.
"""

from __future__ import annotations

import threading
from typing import Protocol

import numpy as np

from config.settings import EMBEDDING_DIMENSION, EMBEDDING_MODEL_NAME
from services.errors import EmbeddingError


class Embedder(Protocol):
    model_name: str
    dimension: int

    def encode(self, texts: list[str]) -> np.ndarray: ...


class SentenceTransformerEmbedder:
    model_name = EMBEDDING_MODEL_NAME
    dimension = EMBEDDING_DIMENSION

    def __init__(self, *, device: str = "cpu", batch_size: int = 32):
        self._device = device
        self._batch_size = batch_size
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                try:
                    from sentence_transformers import SentenceTransformer

                    self._model = SentenceTransformer(self.model_name, device=self._device)
                except Exception as exc:  # network, cache or library failures
                    raise EmbeddingError(f"cannot load embedding model {self.model_name}: {exc}") from exc
        return self._model

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        if any(not isinstance(t, str) or not t.strip() for t in texts):
            raise EmbeddingError("cannot embed empty text")
        model = self._load()
        try:
            vectors = model.encode(texts, batch_size=self._batch_size, normalize_embeddings=True,
                                   convert_to_numpy=True, show_progress_bar=False)
        except Exception as exc:
            raise EmbeddingError(f"embedding failed: {exc}") from exc
        return check_vectors(np.asarray(vectors, dtype=np.float32), len(texts), self.dimension)


def check_vectors(vectors: np.ndarray, count: int, dimension: int) -> np.ndarray:
    if vectors.shape != (count, dimension):
        raise EmbeddingError(f"expected shape {(count, dimension)}, got {vectors.shape}")
    if not np.all(np.isfinite(vectors)):
        raise EmbeddingError("embedding contains non-finite values")
    norms = np.linalg.norm(vectors, axis=1)
    if not np.allclose(norms, 1.0, atol=1e-4):
        raise EmbeddingError("embeddings are not L2-normalised")
    return vectors
