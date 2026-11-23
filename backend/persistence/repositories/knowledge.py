"""Policy sources, sections, manifest tags, index builds and chunks (BRD §9 PolicySource).

Persistence only: PDF parsing, chunking and embedding are T5.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from typing import Any

from models.domain import (
    DocumentChunk,
    IndexBuild,
    PolicySection,
    PolicySource,
    SectionTag,
    from_db_row,
    to_db_row,
)
from persistence.errors import RecordNotFoundError
from persistence.repositories._base import BaseRepository, WriteResult

_LATEST_APPROVED_SQL = """
    SELECT ps.* FROM policy_sources ps
    WHERE ps.approval_status = 'approved'
      AND ps.version = (SELECT MAX(p2.version) FROM policy_sources p2
                        WHERE p2.doc_id = ps.doc_id AND p2.approval_status = 'approved')
    ORDER BY ps.doc_id
"""


class KnowledgeRepository(BaseRepository):
    # ---- writes -----------------------------------------------------------------------
    def register_document(
        self,
        source: PolicySource,
        sections: Iterable[PolicySection] = (),
        tags: Iterable[SectionTag] = (),
    ) -> WriteResult:
        """Register one document version with its manifest sections and tags, atomically."""
        with self.db.transaction() as conn:
            result = self._insert_idempotent(conn, "policy_sources", to_db_row(source), ("doc_id", "version"))
            for section in sections:
                self._insert_idempotent(conn, "policy_sections", to_db_row(section),
                                        ("doc_id", "version", "section_id"))
            for tag in tags:
                self._insert_idempotent(conn, "section_tags", to_db_row(tag, exclude=("doc_type",)),
                                        ("doc_id", "version", "section_id", "tag"))
        return result

    def add_index_build(self, build: IndexBuild, chunks: Iterable[DocumentChunk]) -> WriteResult:
        """Store an index build and its chunks atomically. Activation is a separate step."""
        with self.db.transaction() as conn:
            row = to_db_row(build)
            row["is_active"] = 0
            result = self._insert_idempotent(conn, "index_builds", row, ("index_build_id",),
                                             compare_exclude=frozenset({"built_at", "is_active"}))
            for chunk in chunks:
                self._insert_idempotent(conn, "document_chunks", to_db_row(chunk), ("chunk_id",))
        return result

    def activate_index_build(self, index_build_id: str) -> None:
        with self.db.transaction() as conn:
            if conn.execute("SELECT 1 FROM index_builds WHERE index_build_id = ?", (index_build_id,)).fetchone() is None:
                raise RecordNotFoundError("index build", index_build_id)
            conn.execute("UPDATE index_builds SET is_active = 0 WHERE is_active = 1 AND index_build_id <> ?",
                         (index_build_id,))
            conn.execute("UPDATE index_builds SET is_active = 1 WHERE index_build_id = ?", (index_build_id,))

    # ---- reads -------------------------------------------------------------------------
    def get_policy_source(self, doc_id: str, version: int) -> PolicySource:
        row = self._one("SELECT * FROM policy_sources WHERE doc_id = ? AND version = ?", (doc_id, version),
                        "policy source", (doc_id, version))
        return from_db_row(PolicySource, row)

    def list_policy_sources(self) -> list[PolicySource]:
        return [from_db_row(PolicySource, r)
                for r in self._all("SELECT * FROM policy_sources ORDER BY doc_id, version")]

    def list_approved_policy_sources(self, *, latest_only: bool = True) -> list[PolicySource]:
        sql = _LATEST_APPROVED_SQL if latest_only else (
            "SELECT * FROM policy_sources WHERE approval_status = 'approved' ORDER BY doc_id, version")
        return [from_db_row(PolicySource, r) for r in self._all(sql)]

    def get_active_index_build(self) -> IndexBuild | None:
        row = self._maybe_one("SELECT * FROM index_builds WHERE is_active = 1", ())
        return None if row is None else from_db_row(IndexBuild, row)

    def get_chunks(self, chunk_ids: Sequence[str]) -> dict[str, DocumentChunk]:
        ids = list(dict.fromkeys(chunk_ids))
        if not ids:
            return {}
        marks = ",".join("?" for _ in ids)
        rows = self._all(f"SELECT * FROM document_chunks WHERE chunk_id IN ({marks})", tuple(ids))
        return {r["chunk_id"]: from_db_row(DocumentChunk, r) for r in rows}

    def get_chunk_by_vector_row(self, index_build_id: str, vector_row: int) -> DocumentChunk:
        row = self._one("SELECT * FROM document_chunks WHERE index_build_id = ? AND vector_row = ?",
                        (index_build_id, vector_row), "chunk", (index_build_id, vector_row))
        return from_db_row(DocumentChunk, row)

    def get_chunk_tags(self, chunk_ids: Sequence[str]) -> dict[str, list[dict[str, Any]]]:
        """Manifest-approved tags (with scopes) for each chunk; chunks without tags map to []."""
        ids = list(dict.fromkeys(chunk_ids))
        result: dict[str, list[dict[str, Any]]] = {cid: [] for cid in ids}
        if not ids:
            return result
        marks = ",".join("?" for _ in ids)
        for r in self._all(f"SELECT * FROM chunk_tags WHERE chunk_id IN ({marks}) ORDER BY chunk_id, tag", tuple(ids)):
            result[r["chunk_id"]].append({
                "tag": r["tag"],
                "scope_supplier_ids": None if r["scope_supplier_ids_json"] is None else json.loads(r["scope_supplier_ids_json"]),
                "scope_modes": None if r["scope_modes_json"] is None else json.loads(r["scope_modes_json"]),
            })
        return result

    def knowledge_fingerprint(self) -> str:
        """SHA-256 over latest approved sources and the active index build (plan §10).

        Changes whenever an approved document version is added or re-dated, or a
        different index build is activated; used to detect corrections during manual review.
        """
        sources = [
            [s.doc_id, s.version, s.sha256, s.review_due_date.isoformat()]
            for s in self.list_approved_policy_sources(latest_only=True)
        ]
        build = self.get_active_index_build()
        payload = {
            "sources": sources,
            "index": None if build is None else [build.index_build_id, build.manifest_sha256],
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
