"""Domain Expert decisions applied on top of the approved knowledge pack (docs/design/admin_and_expert.md §3).

The knowledge pack files are never edited by the app. Each environment records approve / reject / retire decisions
in its own database (``knowledge_approvals``). Ingestion and retrieval apply them as an overlay:

* an **approved** draft (from ``backend/knowledge_drafts``) becomes an approved document version, effective from
  the date set at approval; its PDF must still match the checksum recorded with the decision;
* a **retired** version is excluded from evidence;
* a **rejected** draft stays out of the index.

So approving in one environment (for example the walkthrough) never changes another environment or the repository.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from models.enums import DocApprovalStatus
from services.knowledge_manifest import Manifest, ManifestDocument, load_manifest


@dataclass(frozen=True)
class DocState:
    approved_by: str | None = None
    approval_date: date | None = None
    effective_date: date | None = None
    pdf_sha256: str | None = None
    rejected: bool = False
    retired: bool = False

    @property
    def approved(self) -> bool:
        return self.approved_by is not None


def decision_states(decisions: Iterable[dict[str, Any]], pending: dict[str, Any] | None = None) -> dict[tuple[str, int], DocState]:
    """Final state per (doc_id, version), from recorded decisions plus an optional in-flight one."""
    states: dict[tuple[str, int], DocState] = {}
    for d in [*decisions, *([pending] if pending else [])]:
        key = (d["doc_id"], int(d["version"]))
        st = states.get(key, DocState())
        if d["decision"] == "approve":
            st = DocState(approved_by=d["actor_id"], approval_date=_d(d["approval_date"]),
                          effective_date=_d(d["effective_date"]), pdf_sha256=d["pdf_sha256"], retired=st.retired)
        elif d["decision"] == "reject":
            st = DocState(rejected=True)
        elif d["decision"] == "retire":
            st = DocState(**{**st.__dict__, "retired": True})
        states[key] = st
    return states


def _d(value) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def apply_state(doc: ManifestDocument, st: DocState | None) -> ManifestDocument:
    if st is None:
        return doc
    if st.retired:
        return doc.model_copy(update={"approval_status": DocApprovalStatus.RETIRED, "approved_by": None,
                                      "approval_date": None})
    if st.approved and doc.approval_status == DocApprovalStatus.DRAFT:
        return doc.model_copy(update={"approval_status": DocApprovalStatus.APPROVED, "approved_by": st.approved_by,
                                      "approval_date": st.approval_date,
                                      "effective_date": st.effective_date or doc.effective_date})
    return doc


def overlay_manifest(manifest: Manifest, states: dict[tuple[str, int], DocState]) -> Manifest:
    return manifest.model_copy(update={"documents": tuple(apply_state(d, states.get((d.doc_id, d.version)))
                                                           for d in manifest.documents)})


def load_drafts(drafts_dir: Path | None) -> Manifest | None:
    if drafts_dir is None:
        return None
    path = Path(drafts_dir) / "manifest.json"
    return load_manifest(path) if path.exists() else None


def approved_drafts(drafts: Manifest | None, states: dict[tuple[str, int], DocState]) -> Manifest | None:
    """The drafts pack reduced to versions approved in this environment (retired ones kept, marked retired)."""
    if drafts is None:
        return None
    docs = tuple(apply_state(d, states[(d.doc_id, d.version)]) for d in drafts.documents
                 if states.get((d.doc_id, d.version)) is not None and states[(d.doc_id, d.version)].approved)
    return drafts.model_copy(update={"documents": docs}) if docs else None
