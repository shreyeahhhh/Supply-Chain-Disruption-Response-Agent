"""JSON-safe conversion of service objects kept in graph state (plan §7.1: only dicts and lists in checkpoints).

The services (T5 retrieval, T6 validation, T7 generation) keep their own dataclasses; these helpers
only translate them to and from plain JSON so that a run can resume from the checkpoint in a new
process with exactly the same inputs.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from models.enums import DocType, EvidenceAssessmentStatus, EvidenceTag
from services.retrieval_service import Hit, QueryResult, RetrievalOutcome, RetrievalQuery
from services.scenario_calculator import ActionInput, ClaimInput, ProposalInput


def _plain(value: Any) -> Any:
    """Enums (including StrEnum) -> their value, so checkpoints hold only builtin JSON types."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    return value


# ---- retrieval outcome --------------------------------------------------------------
def outcome_to_state(outcome: RetrievalOutcome) -> dict:
    return {
        "run_id": outcome.run_id,
        "retrieval_round": outcome.retrieval_round,
        "index_build_id": outcome.index_build_id,
        "overall": outcome.overall.value,
        "usable_chunk_ids": list(outcome.usable_chunk_ids),
        "reason": outcome.reason,
        "results": [
            {
                "query": {"query_id": r.query.query_id, "doc_type": r.query.doc_type.value,
                          "tag": None if r.query.tag is None else r.query.tag.value, "text": r.query.text},
                "status": r.status.value,
                "detail": r.detail,
                "hits": [
                    {"rank": h.rank, "chunk_id": h.chunk_id, "vector_row": h.vector_row, "score": float(h.score),
                     "doc_id": h.doc_id, "doc_name": h.doc_name, "version": h.version, "doc_type": h.doc_type.value,
                     "page": h.page, "section_id": h.section_id, "tags": _plain(h.tags),
                     "conditions": _plain(h.conditions), "status": h.status, "text": h.text}
                    for h in r.hits
                ],
            }
            for r in outcome.results
        ],
    }


def outcome_from_state(data: dict) -> RetrievalOutcome:
    results = []
    for r in data["results"]:
        q = r["query"]
        query = RetrievalQuery(q["query_id"], DocType(q["doc_type"]), None if q["tag"] is None else EvidenceTag(q["tag"]),
                               q["text"])
        hits = [Hit(rank=h["rank"], chunk_id=h["chunk_id"], vector_row=h["vector_row"], score=h["score"],
                    doc_id=h["doc_id"], doc_name=h["doc_name"], version=h["version"], doc_type=DocType(h["doc_type"]),
                    page=h["page"], section_id=h["section_id"], tags=list(h["tags"]),
                    conditions=dict(h["conditions"]), status=h["status"], text=h["text"])
                for h in r["hits"]]
        results.append(QueryResult(query, hits, EvidenceAssessmentStatus(r["status"]), r["detail"]))
    return RetrievalOutcome(run_id=data["run_id"], retrieval_round=data["retrieval_round"],
                            index_build_id=data["index_build_id"], results=results,
                            overall=EvidenceAssessmentStatus(data["overall"]),
                            usable_chunk_ids=list(data["usable_chunk_ids"]), reason=data.get("reason"))


def evidence_rows(outcome_state: dict) -> list[dict]:
    """Flat evidence list for state/report display (one row per retrieved chunk)."""
    rows = []
    for r in outcome_state.get("results", []):
        for h in r["hits"]:
            rows.append({"query_id": r["query"]["query_id"], "rank": h["rank"], "chunk_id": h["chunk_id"],
                         "score": h["score"], "doc_id": h["doc_id"], "doc_name": h["doc_name"],
                         "version": h["version"], "doc_type": h["doc_type"], "page": h["page"],
                         "section_id": h["section_id"], "tags": [t.get("tag") for t in h["tags"]],
                         "evidence_status": h["status"], "approval_status": "approved"})
    return rows


# ---- proposals --------------------------------------------------------------------------
def proposal_to_state(p: ProposalInput) -> dict:
    return {
        "title": p.title,
        "use_on_hand_units": p.use_on_hand_units,
        "on_hand_evidence_refs": list(p.on_hand_evidence_refs),
        "actions": [{"supplier_id": a.supplier_id, "item_id": a.item_id, "quantity": a.quantity,
                     "logistics_option_id": a.logistics_option_id, "evidence_refs": list(a.evidence_refs)}
                    for a in p.actions],
        "assumptions": [{"text": c.text, "evidence_refs": list(c.evidence_refs)} for c in p.assumptions],
        "trade_offs": [{"text": c.text, "evidence_refs": list(c.evidence_refs)} for c in p.trade_offs],
        "risk_narrative": p.risk_narrative,
    }


def proposal_from_state(d: dict) -> ProposalInput:
    return ProposalInput(
        use_on_hand_units=int(d["use_on_hand_units"]),
        actions=tuple(ActionInput(a["supplier_id"], a["item_id"], int(a["quantity"]), a["logistics_option_id"],
                                  tuple(a["evidence_refs"])) for a in d["actions"]),
        on_hand_evidence_refs=tuple(d["on_hand_evidence_refs"]),
        title=d.get("title", ""),
        assumptions=tuple(ClaimInput(c["text"], tuple(c["evidence_refs"])) for c in d.get("assumptions", [])),
        trade_offs=tuple(ClaimInput(c["text"], tuple(c["evidence_refs"])) for c in d.get("trade_offs", [])),
        risk_narrative=d.get("risk_narrative", ""),
    )
