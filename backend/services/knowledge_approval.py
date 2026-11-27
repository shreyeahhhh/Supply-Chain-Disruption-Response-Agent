"""Domain Expert knowledge approval in the app (docs/design/admin_and_expert.md §3).

* **Drafts** live in ``backend/knowledge_drafts`` (manifest, Markdown source, PDF, checksums). They are never
  evidence until approved in an environment.
* **Approve:** only an active Domain Expert, never the person who prepared the draft (four eyes). The version becomes
  effective from the later of its planned date and the approval date. The index is rebuilt with the approval applied
  (services/knowledge_governance.py); the decision is recorded only if the rebuild succeeds, otherwise the previous
  state is restored and the old index stays active.
* **Reject:** the draft stays out of the index. **Retire:** an approved version is withdrawn from evidence (not the
  only approved version of a document); the index is rebuilt the same way.

The knowledge pack files are never edited. Running cases keep the evidence they retrieved; a new active index changes
the knowledge fingerprint, which is what lets evidence reviews offer "Search documents again".
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from models.enums import DocApprovalStatus, Role
from persistence.errors import ConstraintViolationError
from services.errors import IngestionError
from services.ingestion_service import IngestionService, KnowledgeSource
from services.knowledge_governance import decision_states, load_drafts
from services.pdf_text import extract_sections


class KnowledgeDecisionError(ValueError):
    def __init__(self, message: str, *, status: int = 409, code: str = "conflict"):
        self.status = status
        self.code = code
        super().__init__(message)


class KnowledgeApprovalService:
    def __init__(self, repos, embedder, settings, sources: list[KnowledgeSource], *,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.repos = repos
        self.embedder = embedder
        self.settings = settings
        self.sources = sources
        self.clock = clock
        self._lock = threading.Lock()

    @property
    def drafts_dir(self) -> Path:
        return Path(self.settings.knowledge_drafts_dir)

    # ---- reads -------------------------------------------------------------------------------------------------------
    def _drafts(self):
        manifest = load_drafts(self.drafts_dir)
        return [] if manifest is None else list(manifest.documents)

    def _checksums(self) -> dict[str, str]:
        path = self.drafts_dir / "checksums.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def _draft(self, doc_id: str, version: int):
        doc = next((d for d in self._drafts() if d.doc_id == doc_id and d.version == version), None)
        if doc is None:
            raise KnowledgeDecisionError(f"no draft {doc_id} v{version}", status=404, code="not_found")
        return doc

    def list_drafts(self) -> list[dict[str, Any]]:
        states = decision_states(self.repos.governance.knowledge_decisions())
        decisions = self.repos.governance.knowledge_decisions()
        latest = {s.doc_id: s for s in self.repos.knowledge.list_approved_policy_sources(latest_only=True)}
        names = {u.user_id: u.display_name for u in self.repos.reference.list_users()}
        out = []
        for d in self._drafts():
            st = states.get((d.doc_id, d.version))
            last = next((x for x in reversed(decisions) if x["doc_id"] == d.doc_id and x["version"] == d.version), None)
            replaces = latest.get(d.doc_id)
            status = ("retired" if st and st.retired else "approved" if st and st.approved
                      else "rejected" if st and st.rejected else "awaiting_approval")
            out.append({
                "doc_id": d.doc_id, "version": d.version, "title": d.title, "doc_type": d.doc_type.value,
                "status": status, "planned_effective_date": d.effective_date.isoformat(),
                "review_due_date": d.review_due_date.isoformat(),
                "expiry_date": d.expiry_date.isoformat() if d.expiry_date else None,
                "prepared_by": d.prepared_by, "prepared_by_name": names.get(d.prepared_by or ""),
                "replaces": None if replaces is None or (replaces.doc_id, replaces.version) == (d.doc_id, d.version)
                else {"version": replaces.version, "review_due_date": replaces.review_due_date.isoformat()},
                "sections": [{"section_id": s.section_id, "heading": s.heading,
                              "tags": [t.tag.value for t in s.tags]} for s in d.sections],
                "decision": None if last is None else {
                    "decision": last["decision"], "actor_id": last["actor_id"], "actor_name": names.get(last["actor_id"]),
                    "reason": last["reason"], "decided_at": last["decided_at"], "effective_date": last["effective_date"],
                    "index_build_id": last["index_build_id"]},
            })
        return out

    def preview(self, doc_id: str, version: int) -> dict[str, Any]:
        doc = self._draft(doc_id, version)
        sections = extract_sections(self.drafts_dir / doc.pdf_file, doc)
        tags = {s.section_id: [t.tag.value for t in s.tags] for s in doc.sections}
        return {"doc_id": doc_id, "version": version, "title": doc.title,
                "sections": [{"section_id": s.section_id, "heading": s.heading, "page": s.page, "text": s.body,
                              "tags": tags.get(s.section_id, [])} for s in sections]}

    def decisions(self) -> list[dict[str, Any]]:
        return list(reversed(self.repos.governance.knowledge_decisions()))

    # ---- decisions ---------------------------------------------------------------------------------------------------
    def _expert(self, actor_id: str):
        user = self.repos.reference.get_user(actor_id)
        if user.role != Role.DOMAIN_EXPERT or not user.active:
            raise KnowledgeDecisionError("only an active Domain Expert decides on knowledge", status=403, code="forbidden")
        return user

    def _rebuild(self, pending: dict) -> str:
        report = IngestionService(self.repos, self.embedder, self.settings, self.sources,
                                  drafts_dir=self.drafts_dir).build(pending=pending, built_at=self.clock())
        return report.index_build_id

    def approve(self, doc_id: str, version: int, *, actor_id: str, reason: str) -> dict[str, Any]:
        with self._lock:
            self._expert(actor_id)
            doc = self._draft(doc_id, version)
            st = decision_states(self.repos.governance.knowledge_decisions()).get((doc_id, version))
            if st is not None and (st.approved or st.rejected):
                raise KnowledgeDecisionError(f"{doc_id} v{version} already has a decision")
            if doc.prepared_by and doc.prepared_by == actor_id:
                raise KnowledgeDecisionError("four-eyes rule: the person who prepared a draft cannot approve it",
                                             status=403, code="forbidden")
            today = self.clock().date()
            effective = max(doc.effective_date, today)
            if doc.review_due_date < effective:
                raise KnowledgeDecisionError(f"the review date {doc.review_due_date} is before the effective date {effective}")
            sha = self._checksums().get(doc.pdf_file)
            if not sha:
                raise KnowledgeDecisionError(f"no checksum recorded for {doc.pdf_file}")
            pending = {"doc_id": doc_id, "version": version, "decision": "approve", "actor_id": actor_id,
                       "approval_date": today.isoformat(), "effective_date": effective.isoformat(), "pdf_sha256": sha}
            existed = self.repos.governance.document_row(doc_id, version) is not None
            try:
                build_id = self._rebuild(pending)
            except (IngestionError, ValueError, ConstraintViolationError) as exc:
                if existed or self.repos.governance.document_row(doc_id, version) is not None:
                    self.repos.governance.set_document_status(doc_id, version, approval_status=DocApprovalStatus.DRAFT.value,
                                                              approved_by=None)
                raise KnowledgeDecisionError(f"the index could not be rebuilt, so nothing was approved: {exc}",
                                             status=422, code="rebuild_failed") from None
            return self.repos.governance.record_knowledge_decision(
                doc_id=doc_id, version=version, decision="approve", actor_id=actor_id, reason=reason,
                decided_at=self.clock(), approval_date=today.isoformat(), effective_date=effective.isoformat(),
                pdf_sha256=sha, index_build_id=build_id)

    def reject(self, doc_id: str, version: int, *, actor_id: str, reason: str) -> dict[str, Any]:
        with self._lock:
            self._expert(actor_id)
            self._draft(doc_id, version)
            st = decision_states(self.repos.governance.knowledge_decisions()).get((doc_id, version))
            if st is not None and (st.approved or st.rejected):
                raise KnowledgeDecisionError(f"{doc_id} v{version} already has a decision")
            return self.repos.governance.record_knowledge_decision(
                doc_id=doc_id, version=version, decision="reject", actor_id=actor_id, reason=reason,
                decided_at=self.clock())

    def retire(self, doc_id: str, version: int, *, actor_id: str, reason: str) -> dict[str, Any]:
        with self._lock:
            self._expert(actor_id)
            row = self.repos.governance.document_row(doc_id, version)
            if row is None:
                raise KnowledgeDecisionError(f"unknown document {doc_id} v{version}", status=404, code="not_found")
            if row["approval_status"] != DocApprovalStatus.APPROVED.value:
                raise KnowledgeDecisionError(f"{doc_id} v{version} is not an approved version")
            approved = [s for s in self.repos.knowledge.list_approved_policy_sources(latest_only=False) if s.doc_id == doc_id]
            if len(approved) <= 1:
                raise KnowledgeDecisionError(f"{doc_id} v{version} is the only approved version of this document; "
                                             "approve a replacement first")
            pending = {"doc_id": doc_id, "version": version, "decision": "retire", "actor_id": actor_id}
            try:
                build_id = self._rebuild(pending)
            except (IngestionError, ValueError, ConstraintViolationError) as exc:
                self.repos.governance.set_document_status(doc_id, version, approval_status=row["approval_status"],
                                                          approved_by=row["approved_by"])
                raise KnowledgeDecisionError(f"the index could not be rebuilt, so nothing was retired: {exc}",
                                             status=422, code="rebuild_failed") from None
            return self.repos.governance.record_knowledge_decision(
                doc_id=doc_id, version=version, decision="retire", actor_id=actor_id, reason=reason,
                decided_at=self.clock(), index_build_id=build_id)

