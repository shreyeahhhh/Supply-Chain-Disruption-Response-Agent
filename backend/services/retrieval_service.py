"""Evidence retrieval (T5): relevance-based query plan, top-3 FAISS search per query, document
validity on the signal date, per-query evidence assessment and persistence via T3 repositories.

Guarantees:
* Exactly the top 3 chunks (fewer only if fewer exist) are returned per query, ranked by cosine
  score, ties broken by vector row. Candidates are restricted to chunks of the query's document
  type in the active index, which contains approved, latest-version documents only.
* Each hit's document is re-checked on the signal date with ``document_validity`` (approval,
  supersession, effective date, expiry from the hash-verified manifest, review date).
* A query is ``evidenced`` only if at least one usable hit carries the query's manifest tag
  (or, for doc-type coverage queries, any usable hit exists). Document text never affects
  status, tags or rules.
* Failures (no active index, missing/corrupt index file, embedding failure) produce explicit
  ``retrieval_error`` assessments and no evidence rows; an index built from different manifests
  or document versions produces ``index_outdated``. Nothing is ever fabricated.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from config.settings import Settings
from models.domain import (
    Disruption,
    EvidenceAssessment,
    InventoryItem,
    LogisticsOption,
    PolicySource,
    RetrievedEvidence,
    Supplier,
)
from models.enums import (
    ChunkEvidenceStatus,
    DocApprovalStatus,
    DocType,
    EvidenceAssessmentStatus,
    EvidenceTag,
    TransportMode,
)
from persistence.repositories import Repositories
from services.embedding_service import Embedder
from services.errors import EmbeddingError, KnowledgeError, RetrievalError, VectorIndexError
from services.ingestion_service import KnowledgeSource, load_sources, sources_fingerprint
from services.knowledge_governance import approved_drafts, decision_states, load_drafts
from services.knowledge_manifest import DocumentStatus, KnowledgeCatalog, document_validity
from services.vector_index import VectorIndex

TOP_K = 3

# Hit statuses that the T2 schema can store in retrieved_evidence.evidence_status.
_DB_STATUS = {
    "usable": ChunkEvidenceStatus.USABLE,
    "stale_review_expired": ChunkEvidenceStatus.STALE_REVIEW_EXPIRED,
    "superseded": ChunkEvidenceStatus.SUPERSEDED,
    "below_threshold": ChunkEvidenceStatus.BELOW_THRESHOLD,
}
_INVALID_DOC = {"stale_review_expired", "superseded", "expired", "not_yet_effective", "unapproved"}


@dataclass(frozen=True)
class RetrievalQuery:
    query_id: str
    doc_type: DocType
    tag: EvidenceTag | None  # None = document-type coverage query (BRD §5.1)
    text: str


@dataclass(frozen=True)
class Hit:
    rank: int
    chunk_id: str
    vector_row: int
    score: float
    doc_id: str
    doc_name: str
    version: int
    doc_type: DocType
    page: int
    section_id: str
    tags: list[dict]
    conditions: dict
    status: str  # usable | below_threshold | stale_review_expired | superseded | expired | not_yet_effective | unapproved
    text: str


@dataclass(frozen=True)
class QueryResult:
    query: RetrievalQuery
    hits: list[Hit]
    status: EvidenceAssessmentStatus
    detail: str


@dataclass
class RetrievalOutcome:
    run_id: str
    retrieval_round: int
    index_build_id: str | None
    results: list[QueryResult]
    overall: EvidenceAssessmentStatus
    usable_chunk_ids: list[str] = field(default_factory=list)
    reason: str | None = None

    @property
    def all_evidenced(self) -> bool:
        return self.overall == EvidenceAssessmentStatus.EVIDENCED


# ---- query plan (plan §9.2 step 2) ------------------------------------------------------------
def build_query_plan(
    disruption: Disruption,
    suppliers: list[Supplier],
    item: InventoryItem,
    logistics_options: list[LogisticsOption],
) -> list[RetrievalQuery]:
    """Deterministic, relevance-based query plan: only categories the case makes relevant."""
    modes = {o.mode for o in logistics_options}
    alternates = [s for s in suppliers if s.supplier_id != disruption.affected_supplier_id]
    plan: list[RetrievalQuery] = []
    if alternates:
        plan.append(RetrievalQuery("Q-ALT", DocType.CONTRACT, EvidenceTag.ALTERNATE_SUPPLIER_SOURCING,
                                   f"Alternate sourcing of {item.item_id} from other suppliers when "
                                   f"{disruption.affected_supplier_id} declares a supply disruption"))
    if TransportMode.AIR in modes:
        plan.append(RetrievalQuery("Q-AIR", DocType.SOP, EvidenceTag.EXPEDITED_AIR_FREIGHT,
                                   f"Expedited air freight as a response action for a {disruption.severity.value} "
                                   "severity supply disruption"))
    if modes & {TransportMode.SEA, TransportMode.ROAD, TransportMode.RAIL}:
        plan.append(RetrievalQuery("Q-STD", DocType.SOP, EvidenceTag.STANDARD_FREIGHT,
                                   "Approved standard freight options: road and sea transit time and cost per shipment"))
    if item.available_on_hand > 0:
        plan.append(RetrievalQuery("Q-INV", DocType.SOP, EvidenceTag.USE_ON_HAND_INVENTORY,
                                   f"Allocation of on-hand inventory above the reorder level of {item.item_id}"))
    plan.append(RetrievalQuery("Q-ALLOW", DocType.SUPPLIER_POLICY, EvidenceTag.SUPPLIER_ALLOWLIST_POLICY,
                               "Approved supplier list: which suppliers may receive purchase orders"))
    plan.append(RetrievalQuery("Q-SPEND", DocType.SUPPLIER_POLICY, EvidenceTag.SPEND_APPROVAL_POLICY,
                               "Spend control: total cost of a disruption response must not exceed the approved "
                               "spend limit"))
    covered = {q.doc_type for q in plan}
    for doc_type in DocType:
        if doc_type not in covered:
            plan.append(RetrievalQuery(f"Q-COV-{doc_type.value.upper()}", doc_type, None,
                                       f"{doc_type.value.replace('_', ' ')} terms for a supply disruption of "
                                       f"{item.item_id}"))
    return plan


# ---- retrieval -------------------------------------------------------------------------------------
class RetrievalService:
    def __init__(self, repos: Repositories, embedder: Embedder, settings: Settings, sources: list[KnowledgeSource],
                 *, allow_test_only: bool = False, drafts_dir=None):
        self.repos = repos
        self.embedder = embedder
        self.settings = settings
        self.sources = sources
        self.allow_test_only = allow_test_only
        self.drafts_dir = drafts_dir  # drafts approved in this environment (services/knowledge_governance.py)

    def retrieve(
        self,
        *,
        run_id: str,
        retrieval_round: int,
        queries: list[RetrievalQuery],
        as_of: date,
        persist: bool = True,
        now: datetime | None = None,
    ) -> RetrievalOutcome:
        if not queries:
            raise ValueError("at least one query is required")
        now = now or datetime.now(timezone.utc)
        try:
            outcome = self._retrieve(run_id, retrieval_round, queries, as_of)
        except (RetrievalError, VectorIndexError, EmbeddingError, KnowledgeError) as exc:
            outcome = RetrievalOutcome(
                run_id=run_id, retrieval_round=retrieval_round, index_build_id=None,
                results=[QueryResult(q, [], EvidenceAssessmentStatus.RETRIEVAL_ERROR, json.dumps({"reason": str(exc)}))
                         for q in queries],
                overall=EvidenceAssessmentStatus.RETRIEVAL_ERROR, reason=str(exc))
        if persist:
            self._persist(outcome, now)
        return outcome

    # -------------------------------------------------------------------------------------------
    def _retrieve(self, run_id, retrieval_round, queries, as_of) -> RetrievalOutcome:
        build = self.repos.knowledge.get_active_index_build()
        if build is None:
            raise RetrievalError("no active index build")
        index = VectorIndex.load(self.settings.index_dir / f"{build.index_build_id}.faiss",
                                 expected_sha256=build.index_file_sha256, expected_dimension=build.embedding_dim)
        if build.embedding_model != self.embedder.model_name or build.embedding_dim != self.embedder.dimension:
            raise RetrievalError("index was built with a different embedding model")
        manifests = load_sources(self.sources, allow_test_only=self.allow_test_only)
        fingerprint = sources_fingerprint(self.sources)
        # Drafts approved in this environment contribute their expiry and severity conditions too.
        drafts = approved_drafts(load_drafts(self.drafts_dir),
                                 decision_states(self.repos.governance.knowledge_decisions()))
        catalog = KnowledgeCatalog(manifests + ([drafts] if drafts is not None else []), fingerprint)

        sources = {(s.doc_id, s.version): s for s in self.repos.knowledge.list_policy_sources()}
        latest = {s.doc_id: s for s in self.repos.knowledge.list_approved_policy_sources(latest_only=True)}
        outdated = []
        if fingerprint != build.manifest_sha256:
            outdated.append("knowledge manifest changed since the index was built")
        built = {(v["doc_id"], v["version"], v["sha256"]) for v in build.source_versions}
        current = {(s.doc_id, s.version, s.sha256) for s in latest.values()}
        if built != current:
            outdated.append("latest approved document versions differ from the indexed versions")

        chunks = [self.repos.knowledge.get_chunk_by_vector_row(build.index_build_id, row) for row in range(index.size)]
        tags = self.repos.knowledge.get_chunk_tags([c.chunk_id for c in chunks])
        vectors = self.embedder.encode([q.text for q in queries])

        results: list[QueryResult] = []
        for query, vector in zip(queries, vectors):
            scores = index.scores(vector)
            candidates = [c for c in chunks if sources[(c.doc_id, c.version)].doc_type == query.doc_type
                          and sources[(c.doc_id, c.version)].approval_status == DocApprovalStatus.APPROVED]
            ranked = sorted(candidates, key=lambda c: (-float(scores[c.vector_row]), c.vector_row))[:TOP_K]
            hits = []
            for rank, chunk in enumerate(ranked, start=1):
                src = sources[(chunk.doc_id, chunk.version)]
                status = self._hit_status(src, latest, catalog, as_of, float(scores[chunk.vector_row]))
                hits.append(Hit(rank=rank, chunk_id=chunk.chunk_id, vector_row=chunk.vector_row,
                                score=round(float(scores[chunk.vector_row]), 6), doc_id=chunk.doc_id, doc_name=src.name,
                                version=chunk.version, doc_type=src.doc_type, page=chunk.page,
                                section_id=chunk.section_id, tags=tags.get(chunk.chunk_id, []),
                                conditions=catalog.tag_conditions(chunk.doc_id, chunk.version, chunk.section_id),
                                status=status, text=chunk.text))
            results.append(self._assess(query, hits, outdated))

        overall = self._overall([r.status for r in results])
        usable = list(dict.fromkeys(h.chunk_id for r in results for h in r.hits if h.status == "usable"))
        return RetrievalOutcome(run_id=run_id, retrieval_round=retrieval_round, index_build_id=build.index_build_id,
                                results=results, overall=overall, usable_chunk_ids=usable,
                                reason="; ".join(outdated) or None)

    def _hit_status(self, src: PolicySource, latest: dict[str, PolicySource], catalog: KnowledgeCatalog,
                    as_of: date, score: float) -> str:
        newest = latest.get(src.doc_id)
        validity = document_validity(
            approval_status=src.approval_status,
            newer_approved_version_exists=newest is not None and newest.version > src.version,
            effective_date=src.effective_date, review_due_date=src.review_due_date,
            expiry_date=catalog.expiry_date(src.doc_id, src.version), as_of=as_of)
        if validity != DocumentStatus.USABLE:
            return validity.value
        return "usable" if score >= self.settings.retrieval_min_similarity else "below_threshold"

    @staticmethod
    def _assess(query: RetrievalQuery, hits: list[Hit], outdated: list[str]) -> QueryResult:
        invalid = [h for h in hits if h.status in _INVALID_DOC]
        detail = {"hits": [{"rank": h.rank, "chunk_id": h.chunk_id, "status": h.status, "score": h.score}
                           for h in hits]}
        if outdated:
            status = EvidenceAssessmentStatus.INDEX_OUTDATED
            detail["reason"] = "; ".join(outdated)
        elif invalid:
            status = EvidenceAssessmentStatus.STALE_SOURCE
            detail["reason"] = "top-3 includes evidence that is not valid on the signal date: " + ", ".join(
                f"{h.doc_id} v{h.version} ({h.status})" for h in invalid)
        else:
            usable = [h for h in hits if h.status == "usable"]
            if query.tag is not None:
                usable = [h for h in usable if any(t["tag"] == query.tag.value for t in h.tags)]
            status = EvidenceAssessmentStatus.EVIDENCED if usable else EvidenceAssessmentStatus.NOT_EVIDENCED
            if not usable:
                detail["reason"] = ("Not Evidenced: no usable approved chunk carries the required tag "
                                    f"{query.tag.value}" if query.tag else "Not Evidenced: no usable chunk")
        return QueryResult(query, hits, status, json.dumps(detail, sort_keys=True))

    @staticmethod
    def _overall(statuses: list[EvidenceAssessmentStatus]) -> EvidenceAssessmentStatus:
        s = set(statuses)
        for severe in (EvidenceAssessmentStatus.RETRIEVAL_ERROR, EvidenceAssessmentStatus.INDEX_OUTDATED,
                       EvidenceAssessmentStatus.STALE_SOURCE):
            if severe in s:
                return severe
        if s == {EvidenceAssessmentStatus.EVIDENCED}:
            return EvidenceAssessmentStatus.EVIDENCED
        if EvidenceAssessmentStatus.EVIDENCED in s:
            return EvidenceAssessmentStatus.INSUFFICIENT_EVIDENCE
        return EvidenceAssessmentStatus.NOT_EVIDENCED

    def _persist(self, outcome: RetrievalOutcome, now: datetime) -> None:
        evidence, assessments = [], []
        for result in outcome.results:
            for hit in result.hits:
                db_status = _DB_STATUS.get(hit.status)
                if db_status is None:
                    continue  # expired / not_yet_effective: recorded in the assessment detail (see report §3)
                evidence.append(RetrievedEvidence(
                    run_id=outcome.run_id, retrieval_round=outcome.retrieval_round, query_id=result.query.query_id,
                    query_text=result.query.text, doc_type=result.query.doc_type, tag=result.query.tag,
                    rank=hit.rank, chunk_id=hit.chunk_id, score=hit.score, doc_id=hit.doc_id, doc_name=hit.doc_name,
                    version=hit.version, approval_status=DocApprovalStatus.APPROVED, page=hit.page,
                    section_id=hit.section_id, evidence_status=db_status, created_at=now))
            assessments.append(EvidenceAssessment(
                run_id=outcome.run_id, retrieval_round=outcome.retrieval_round, query_id=result.query.query_id,
                doc_type=result.query.doc_type, tag=result.query.tag, status=result.status, detail=result.detail,
                assessed_at=now))
        self.repos.evidence.record_retrieval(evidence, assessments)
