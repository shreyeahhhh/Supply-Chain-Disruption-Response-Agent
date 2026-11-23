"""The single vector store (BRD §15): FAISS ``IndexFlatIP`` over unit vectors (exact cosine search).

The index is persisted with ``faiss.write_index`` (native format, no pickle). Chunk metadata
lives in SQLite (``document_chunks``), keyed by ``vector_row``. Loading verifies the file's
SHA-256 against the value recorded in ``index_builds``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import faiss
import numpy as np

from services.errors import VectorIndexError


class VectorIndex:
    def __init__(self, index: faiss.Index):
        self._index = index

    @classmethod
    def build(cls, vectors: np.ndarray) -> "VectorIndex":
        if vectors.ndim != 2 or vectors.shape[0] == 0:
            raise VectorIndexError("cannot build an index from zero vectors")
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(np.ascontiguousarray(vectors, dtype=np.float32))
        return cls(index)

    @property
    def size(self) -> int:
        return int(self._index.ntotal)

    @property
    def dimension(self) -> int:
        return int(self._index.d)

    def save(self, path: Path) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            faiss.write_index(self._index, str(tmp))
            tmp.replace(path)  # atomic on the same volume
        except Exception as exc:
            raise VectorIndexError(f"cannot write index {path.name}: {exc}") from exc
        return file_sha256(path)

    @classmethod
    def load(cls, path: Path, *, expected_sha256: str, expected_dimension: int) -> "VectorIndex":
        if not path.exists():
            raise VectorIndexError(f"index file missing: {path.name}")
        actual = file_sha256(path)
        if actual != expected_sha256:
            raise VectorIndexError(f"index file {path.name} does not match its recorded checksum")
        try:
            index = faiss.read_index(str(path))
        except Exception as exc:
            raise VectorIndexError(f"cannot read index {path.name}: {exc}") from exc
        if int(index.d) != expected_dimension:
            raise VectorIndexError(f"index dimension {index.d} != {expected_dimension}")
        return cls(index)

    def scores(self, query: np.ndarray) -> np.ndarray:
        """Cosine score of one unit query vector against every stored vector, indexed by vector_row."""
        if query.shape != (self.dimension,):
            raise VectorIndexError("query vector has the wrong shape")
        distances, rows = self._index.search(np.ascontiguousarray(query[None, :], dtype=np.float32), self.size)
        out = np.full(self.size, -np.inf, dtype=np.float32)
        out[rows[0]] = distances[0]
        return out


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
