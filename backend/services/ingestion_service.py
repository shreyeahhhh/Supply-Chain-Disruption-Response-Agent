"""Knowledge ingestion (T5): manifest validation -> registration -> PyMuPDF extraction ->
section-aware chunking -> embedding -> FAISS index -> persistence via T3 repositories.

Eligibility at build time is static and deterministic (no wall clock):
* only documents whose manifest approval is ``approved`` and that are the latest approved
  version of their ``doc_id`` are indexed (draft/retired/superseded never enter the index);
* date validity (effective, review due, expiry) depends on the case signal date and is
  enforced at retrieval time (services/retrieval_service.py), so a stale or expired document
  is detected and reported rather than silently missing.
Test-only manifests are refused unless ``allow_test_only=True`` (tests build separate indexes
in temporary storage; the production index never contains fixtures).
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from config.settings import Settings
from models.domain import DocumentChunk, IndexBuild
from models.enums import DocApprovalStatus
from models.ids import chunk_id as base_chunk_id
from persistence.repositories import Repositories
from services.chunker import chunk_spans
from services.embedding_service import Embedder, check_vectors
from services.errors import IngestionError
from services.knowledge_manifest import (
    Manifest,
    ManifestDocument,
    load_manifest,
    manifest_problems,
    parse_source,
    to_models,
)
from services.pdf_text import extract_sections, normalise
from services.knowledge_governance import approved_drafts, decision_states, load_drafts, overlay_manifest
from services.vector_index import VectorIndex, file_sha256

DISTANCE = "inner_product_on_unit_vectors"
MIN_CHUNK_CHARS = 500  # BRD §15 lower bound (section-final chunks may be shorter)


@dataclass(frozen=True)
class KnowledgeSource:
    manifest_path: Path

    @property
    def pack_dir(self) -> Path:
        return self.manifest_path.parent


def sources_fingerprint(sources: list[KnowledgeSource]) -> str:
    """Combined SHA-256 of the manifest files (order-independent); recorded as index_builds.manifest_sha256."""
    digests = sorted(file_sha256(s.manifest_path) for s in sources)
    return hashlib.sha256("\n".join(digests).encode()).hexdigest()


def load_sources(sources: list[KnowledgeSource], *, allow_test_only: bool) -> list[Manifest]:
    manifests = []
    for source in sources:
        try:
            manifest = load_manifest(source.manifest_path)
        except Exception as exc:
            raise IngestionError(f"invalid manifest {source.manifest_path}: {exc}") from exc
        if manifest.test_only and not allow_test_only:
            raise IngestionError(f"{manifest.pack_id} is a test-only pack and cannot enter the approved index")
        manifests.append(manifest)
    return manifests


@dataclass
class IngestionReport:
    index_build_id: str
    activated: bool
    documents_registered: list[str] = field(default_factory=list)
    documents_indexed: list[str] = field(default_factory=list)
    documents_excluded: dict[str, str] = field(default_factory=dict)
    chunk_count: int = 0
    chunk_lengths: list[int] = field(default_factory=list)
    index_path: Path | None = None
    index_file_sha256: str = ""
    timings_s: dict[str, float] = field(default_factory=dict)


class IngestionService:
    def __init__(
        self,
        repos: Repositories,
        embedder: Embedder,
        settings: Settings,
        sources: list[KnowledgeSource],
        *,
        allow_test_only: bool = False,
        drafts_dir: Path | None = None,
    ):
        if not sources:
            raise IngestionError("at least one knowledge source is required")
        self.repos = repos
        self.embedder = embedder
        self.settings = settings
        self.sources = sources
        self.allow_test_only = allow_test_only
        self.drafts_dir = drafts_dir

    def build(self, *, activate: bool = True, built_at: datetime | None = None,
              pending: dict | None = None) -> IngestionReport:
        """``pending``: an approval decision not yet recorded (the approval service records it only if this build
        succeeds). Recorded Domain Expert decisions are always applied (services/knowledge_governance.py)."""
        t0 = time.perf_counter()
        built_at = built_at or datetime.now(timezone.utc)
        states = decision_states(self.repos.governance.knowledge_decisions(), pending)
        manifests = [overlay_manifest(m, states) for m in load_sources(self.sources, allow_test_only=self.allow_test_only)]
        sources = list(self.sources)
        drafts = approved_drafts(load_drafts(self.drafts_dir), states)
        if drafts is not None:
            manifests.append(drafts)
            sources.append(KnowledgeSource(Path(self.drafts_dir) / "manifest.json"))
        roles = {u.user_id: u.role for u in self.repos.reference.list_users()}
        docs: list[tuple[ManifestDocument, KnowledgeSource]] = []
        for manifest, source in zip(manifests, sources):
            problems = manifest_problems(manifest, source.pack_dir, roles)
            if problems:
                raise IngestionError("; ".join(problems))
            docs.extend((d, source) for d in manifest.documents)
        keys = [(d.doc_id, d.version) for d, _ in docs]
        if len(set(keys)) != len(keys):
            raise IngestionError("the same document version appears in more than one source")

        # 1. Verify PDFs against recorded checksums, then register every document version.
        checksums = self._verified_checksums(sources)
        if drafts is not None:  # an approved draft must still be the file the Domain Expert approved
            for d in drafts.documents:
                if checksums[sources[-1].manifest_path].get(d.pdf_file) != states[(d.doc_id, d.version)].pdf_sha256:
                    raise IngestionError(f"{d.doc_id} v{d.version}: the PDF changed after it was approved")
        # Keep registered rows in step with the decisions (status, approver, effective date).
        for manifest in manifests:
            for d in manifest.documents:
                row = self.repos.governance.document_row(d.doc_id, d.version)
                wanted = (d.approval_status.value, d.approved_by, d.effective_date.isoformat())
                if row is not None and (row["approval_status"], row["approved_by"], row["effective_date"]) != wanted:
                    self.repos.governance.set_document_status(d.doc_id, d.version, approval_status=wanted[0],
                                                              approved_by=wanted[1], effective_date=wanted[2])
        report = IngestionReport(index_build_id="", activated=False)
        for manifest, source in zip(manifests, sources):
            for model_source, sections, tags in to_models(manifest, registered_at=built_at,
                                                          checksums=checksums[source.manifest_path]):
                self.repos.knowledge.register_document(model_source, sections, tags)
                report.documents_registered.append(f"{model_source.doc_id} v{model_source.version}")

        # 2. Select the latest approved version of each document (static eligibility).
        latest = {s.doc_id: s.version for s in self.repos.knowledge.list_approved_policy_sources(latest_only=True)}
        index_docs: list[tuple[ManifestDocument, KnowledgeSource]] = []
        for doc, source in docs:
            label = f"{doc.doc_id} v{doc.version}"
            if doc.approval_status != DocApprovalStatus.APPROVED:
                report.documents_excluded[label] = "unapproved"
            elif latest.get(doc.doc_id) != doc.version:
                report.documents_excluded[label] = "superseded"
            else:
                index_docs.append((doc, source))
        missing = set(latest.items()) - {(d.doc_id, d.version) for d, _ in index_docs}
        if missing:
            raise IngestionError(f"latest approved versions have no source in this build: {sorted(missing)}")
        if not index_docs:
            raise IngestionError("no approved documents to index")
        index_docs.sort(key=lambda pair: (pair[0].doc_id, pair[0].version))
        t1 = time.perf_counter()

        # 3. Extract, verify against the Markdown source, and chunk.
        pending: list[dict] = []
        for doc, source in index_docs:
            sections = extract_sections(source.pack_dir / doc.pdf_file, doc)
            _, source_sections = parse_source((source.pack_dir / doc.source_file).read_text(encoding="utf-8"))
            for extracted, (_, source_body) in zip(sections, source_sections):
                if extracted.body != normalise(source_body):
                    raise IngestionError(
                        f"{doc.doc_id} v{doc.version} {extracted.section_id}: PDF text differs from approved source")
                for span in chunk_spans(extracted.body, size=self.settings.chunk_size,
                                        overlap=self.settings.chunk_overlap, min_size=MIN_CHUNK_CHARS):
                    text = extracted.body[span.start:span.end]
                    pending.append({"doc": doc, "section": extracted, "span": span, "text": text,
                                    "embed": f"{doc.title}. {extracted.heading}. {text}",
                                    "sha": checksums[source.manifest_path][doc.pdf_file]})
            report.documents_indexed.append(f"{doc.doc_id} v{doc.version}")
        t2 = time.perf_counter()

        # 4. Embed and build the index.
        vectors = check_vectors(self.embedder.encode([p["embed"] for p in pending]), len(pending),
                                self.embedder.dimension)
        t3 = time.perf_counter()
        source_versions = tuple(
            {"doc_id": d.doc_id, "version": d.version, "sha256": checksums[s.manifest_path][d.pdf_file]}
            for d, s in index_docs)
        fingerprint = sources_fingerprint(self.sources)
        build_id = self._build_id(fingerprint, source_versions)
        index_path = self.settings.index_dir / f"{build_id}.faiss"
        index_sha = VectorIndex.build(vectors).save(index_path)
        t4 = time.perf_counter()

        chunks = [
            DocumentChunk(
                chunk_id=f"{build_id}:{base_chunk_id(p['doc'].doc_id, p['doc'].version, p['section'].section_id, p['span'].index)}",
                index_build_id=build_id, doc_id=p["doc"].doc_id, version=p["doc"].version,
                section_id=p["section"].section_id, page=p["section"].page, chunk_index=p["span"].index,
                char_start=p["span"].start, char_end=p["span"].end, text=p["text"], vector_row=row)
            for row, p in enumerate(pending)
        ]
        build = IndexBuild(
            index_build_id=build_id, embedding_model=self.embedder.model_name, embedding_dim=self.embedder.dimension,
            normalized=True, distance=DISTANCE, chunk_size=self.settings.chunk_size,
            chunk_overlap=self.settings.chunk_overlap, source_versions=source_versions, manifest_sha256=fingerprint,
            index_file_sha256=index_sha, built_at=built_at, is_active=False)
        self.repos.knowledge.add_index_build(build, chunks)
        if activate:
            self.repos.knowledge.activate_index_build(build_id)
        t5 = time.perf_counter()

        report.index_build_id = build_id
        report.activated = activate
        report.chunk_count = len(chunks)
        report.chunk_lengths = [c.char_end - c.char_start for c in chunks]
        report.index_path = index_path
        report.index_file_sha256 = index_sha
        report.timings_s = {"validate_register": t1 - t0, "extract_chunk": t2 - t1, "embed": t3 - t2,
                            "index_write": t4 - t3, "persist_activate": t5 - t4, "total": t5 - t0}
        return report

    def _verified_checksums(self, sources: list[KnowledgeSource] | None = None) -> dict[Path, dict[str, str]]:
        out: dict[Path, dict[str, str]] = {}
        for source in sources or self.sources:
            path = source.pack_dir / "checksums.json"
            if not path.exists():
                raise IngestionError(f"checksums.json missing in {source.pack_dir}; build the pack first")
            recorded = json.loads(path.read_text(encoding="utf-8"))
            for name, digest in recorded.items():
                pdf = source.pack_dir / name
                if not pdf.exists():
                    raise IngestionError(f"PDF missing: {name}")
                if file_sha256(pdf) != digest:
                    raise IngestionError(f"PDF {name} does not match its recorded checksum (modified or corrupt)")
            out[source.manifest_path] = recorded
        return out

    def _build_id(self, fingerprint: str, source_versions: tuple[dict, ...]) -> str:
        payload = json.dumps({"manifests": fingerprint, "sources": list(source_versions),
                              "model": self.embedder.model_name, "dim": self.embedder.dimension,
                              "chunk_size": self.settings.chunk_size, "overlap": self.settings.chunk_overlap,
                              "distance": DISTANCE}, sort_keys=True)
        return "IB-" + hashlib.sha256(payload.encode()).hexdigest()[:16]
