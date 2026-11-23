"""Knowledge endpoints: the registered policy sources, and read-only document Q&A.

Both are separate from the disruption-response workflow. Neither creates a run, nor writes to the database,
nor touches graph state.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query, Request

from models.api_models import ErrorResponse, KnowledgeSourcesResponse, KnowledgeSourceView, QuestionRequest, QuestionResponse
from models.domain import User
from models.enums import DocApprovalStatus
from routers.errors import ApiError
from routers.security import ALL_ROLES, require_roles
from services.document_qa_service import QaModelError, QaUnavailable
from services.knowledge_manifest import document_validity, load_manifest

router = APIRouter(prefix="/knowledge", tags=["Knowledge"])
logger = logging.getLogger("supply_chain_agent.api")
ERRORS = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 422: {"model": ErrorResponse},
          429: {"model": ErrorResponse}, 502: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _expiry_dates(request: Request) -> dict[tuple[str, int], date | None]:
    out: dict[tuple[str, int], date | None] = {}
    for path in request.app.state.knowledge_manifests:
        try:
            for d in load_manifest(path).documents:
                out[(d.doc_id, d.version)] = d.expiry_date
        except Exception:  # an unreadable manifest only removes expiry information; never fails the listing
            logger.warning("knowledge manifest unreadable for expiry dates: %s", path.name)
    return out


@router.get("/sources", response_model=KnowledgeSourcesResponse, responses=ERRORS,
            summary="Registered policy documents with version, approval status, validity and index membership")
def list_sources(request: Request, approval_status: DocApprovalStatus | None = Query(default=None),
                 as_of: date | None = Query(default=None), _: User = Depends(require_roles(ALL_ROLES))):
    repos = request.app.state.repos
    as_of = as_of or _today()
    sources = repos.knowledge.list_policy_sources()
    latest = {s.doc_id: s.version for s in repos.knowledge.list_approved_policy_sources(latest_only=True)}
    build = repos.knowledge.get_active_index_build()
    indexed = set() if build is None else {(v["doc_id"], v["version"]) for v in build.source_versions}
    expiry = _expiry_dates(request)
    views = []
    for s in sorted(sources, key=lambda s: (s.doc_id, s.version)):
        if approval_status is not None and s.approval_status != approval_status:
            continue
        validity = document_validity(approval_status=s.approval_status,
                                     newer_approved_version_exists=latest.get(s.doc_id, 0) > s.version,
                                     effective_date=s.effective_date, review_due_date=s.review_due_date,
                                     expiry_date=expiry.get((s.doc_id, s.version)), as_of=as_of)
        views.append(KnowledgeSourceView(doc_id=s.doc_id, version=s.version, name=s.name, doc_type=s.doc_type.value,
                                         approval_status=s.approval_status.value, approved_by=s.approved_by,
                                         effective_date=s.effective_date, review_due_date=s.review_due_date,
                                         expiry_date=expiry.get((s.doc_id, s.version)), validity=validity.value,
                                         indexed=(s.doc_id, s.version) in indexed))
    active = None if build is None else {"index_build_id": build.index_build_id, "embedding_model": build.embedding_model,
                                         "embedding_dim": build.embedding_dim, "built_at": build.built_at.isoformat(),
                                         "chunk_size": build.chunk_size, "chunk_overlap": build.chunk_overlap}
    return KnowledgeSourcesResponse(as_of=as_of, active_index_build=active, sources=views)


@router.post("/ask", response_model=QuestionResponse, responses=ERRORS,
             summary="Read-only question answering over approved documents, with citations, or "
                     "'Not Evidenced' / 'Insufficient Evidence'")
def ask(request: Request, body: QuestionRequest, user: User = Depends(require_roles(ALL_ROLES))) -> QuestionResponse:
    qa = request.app.state.document_qa
    try:
        answer = qa.ask(body.question, as_of=body.as_of or _today())
    except QaUnavailable as exc:
        status = 429 if exc.code == "llm_rate_limited" else 503
        headers = {"Retry-After": str(max(1, int(exc.retry_after_s + 0.999)))} if exc.retry_after_s else None
        raise ApiError(status, exc.code, str(exc), headers=headers) from None
    except QaModelError as exc:
        raise ApiError(502, exc.code, str(exc)) from None
    logger.info("document Q&A by %s: status=%s llm_called=%s citations=%d", user.user_id, answer.status,
                answer.llm_called, len(answer.citations))  # never the question text or the key
    return QuestionResponse(**answer.to_dict())
