"""Per-claim evidence validation (plan §9.3, §9.4; T6 brief points 3, 4, 7).

Every material action, and any use of on-hand stock, must cite at least one chunk that:
* was retrieved for THIS run and round and is ``usable`` (approved, latest version, effective,
  not expired, review current, above threshold; T5 statuses);
* carries the required manifest tag (tags come only from the approved manifest);
* is from a document type allowed for that tag;
* has a supplier scope that includes the action's supplier (contractual sourcing restrictions);
* has a mode scope that includes the action's logistics mode;
* has severity conditions that include the case severity: the SOP permits expedited air freight
  only for high/critical disruptions, so a retrieved air-freight chunk alone never authorises air
  freight for a low/medium case.
Citations are per action. Background tags (allowlist/spend policy) never satisfy an action.
Narrative claims are optional-evidence statements: each cited ref must be valid usable evidence,
and statements without refs are labelled "Not Evidenced" (never presented as facts).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from models.domain import EvidenceCheck
from models.enums import MEMBERSHIP_ONLY, TAG_ALLOWED_DOC_TYPES, DocType, EvidenceTag, Severity, TransportMode
from services.case_context import CaseContext
from services.scenario_calculator import ProposalInput


@dataclass(frozen=True)
class EvidenceRef:
    """One chunk available as evidence for a run (built from a T5 RetrievalOutcome)."""

    chunk_id: str
    doc_id: str
    version: int
    doc_type: DocType
    status: str  # T5 hit status; only "usable" can support a claim
    tags: tuple[dict[str, Any], ...] = ()  # {"tag", "scope_supplier_ids", "scope_modes"}
    conditions: dict[str, Any] = field(default_factory=dict)  # tag -> applicable severities or None


class EvidenceIndex:
    def __init__(self, refs: list[EvidenceRef]):
        self._refs: dict[str, EvidenceRef] = {}
        for ref in refs:
            existing = self._refs.get(ref.chunk_id)
            # The same chunk may be returned by several queries; keep the most permissive status only if usable.
            if existing is None or (existing.status != "usable" and ref.status == "usable"):
                self._refs[ref.chunk_id] = ref

    @classmethod
    def from_retrieval(cls, outcome) -> "EvidenceIndex":
        """Build from a ``services.retrieval_service.RetrievalOutcome`` (all hits, any status)."""
        refs = []
        for result in outcome.results:
            for hit in result.hits:
                refs.append(EvidenceRef(chunk_id=hit.chunk_id, doc_id=hit.doc_id, version=hit.version,
                                        doc_type=hit.doc_type, status=hit.status, tags=tuple(hit.tags),
                                        conditions=dict(hit.conditions)))
        return cls(refs)

    def get(self, chunk_id: str) -> EvidenceRef | None:
        return self._refs.get(chunk_id)

    @property
    def usable_ids(self) -> list[str]:
        return [c for c, r in self._refs.items() if r.status == "usable"]


@dataclass(frozen=True)
class EvidenceValidation:
    checks: tuple[EvidenceCheck, ...]
    evidence_supported: bool
    cited_chunk_ids: tuple[str, ...]
    required_tags_by_action: tuple[tuple[EvidenceTag, ...], ...]


def required_tags(action, ctx: CaseContext) -> tuple[EvidenceTag, ...]:
    """Tags a material action needs, derived from case data (never from the LLM)."""
    tags: list[EvidenceTag] = []
    if action.supplier_id != ctx.disruption.affected_supplier_id:
        tags.append(EvidenceTag.ALTERNATE_SUPPLIER_SOURCING)
    option = ctx.logistics_options.get(action.logistics_option_id)
    if option is not None:
        tags.append(EvidenceTag.EXPEDITED_AIR_FREIGHT if option.mode == TransportMode.AIR
                    else EvidenceTag.STANDARD_FREIGHT)
    return tuple(tags)


def _supports(ref: EvidenceRef | None, tag: EvidenceTag, *, supplier_id: str | None, mode: TransportMode | None,
              severity: Severity) -> str | None:
    """None if ``ref`` validly supports ``tag`` for this action, else the failure reason."""
    if ref is None:
        return "CHUNK_NOT_IN_RUN_EVIDENCE"
    if ref.status != "usable":
        return f"CHUNK_NOT_USABLE:{ref.status}"
    if ref.doc_type not in TAG_ALLOWED_DOC_TYPES[tag]:
        return "DOC_TYPE_NOT_ALLOWED"
    grants = [t for t in ref.tags if t.get("tag") == tag.value]
    if not grants:
        return "TAG_MISSING"
    for grant in grants:
        scope_suppliers = grant.get("scope_supplier_ids")
        if supplier_id is not None and scope_suppliers is not None and supplier_id not in scope_suppliers:
            continue
        scope_modes = grant.get("scope_modes")
        if mode is not None and scope_modes is not None and mode.value not in scope_modes:
            continue
        severities = ref.conditions.get(tag.value)
        if severities is not None and severity.value not in [str(getattr(s, "value", s)) for s in severities]:
            return f"SEVERITY_NOT_PERMITTED:{severity.value}"
        return None
    if supplier_id is not None and any(g.get("scope_supplier_ids") is not None
                                       and supplier_id not in g["scope_supplier_ids"] for g in grants):
        return "SUPPLIER_OUT_OF_SCOPE"
    return "MODE_OUT_OF_SCOPE"


def supporting_chunks(index: EvidenceIndex, tag: EvidenceTag, *, supplier_id: str | None,
                      mode: TransportMode | None, severity: Severity) -> list[str]:
    """Usable chunks that would validly support ``tag`` for this supplier/mode/severity (same rules as validation)."""
    return [cid for cid in index.usable_ids
            if _supports(index.get(cid), tag, supplier_id=supplier_id, mode=mode, severity=severity) is None]


def _claim_check(scenario_id: str, claim_ref: str, tag: EvidenceTag, refs: tuple[str, ...], index: EvidenceIndex,
                 *, supplier_id, mode, severity) -> EvidenceCheck:
    if not refs:
        return EvidenceCheck(scenario_id=scenario_id, claim_ref=claim_ref, required_tag=tag, passed=False,
                             failure_reason="NO_CITED_EVIDENCE")
    reasons = []
    supporting = []
    for chunk_id in dict.fromkeys(refs):
        reason = _supports(index.get(chunk_id), tag, supplier_id=supplier_id, mode=mode, severity=severity)
        if reason is None:
            supporting.append(chunk_id)
        else:
            reasons.append(f"{chunk_id}:{reason}")
    if supporting:
        return EvidenceCheck(scenario_id=scenario_id, claim_ref=claim_ref, required_tag=tag, passed=True,
                             supporting_chunk_ids=tuple(supporting))
    return EvidenceCheck(scenario_id=scenario_id, claim_ref=claim_ref, required_tag=tag, passed=False,
                         failure_reason="; ".join(reasons))


def validate_evidence(scenario_id: str, proposal: ProposalInput, ctx: CaseContext,
                      index: EvidenceIndex) -> EvidenceValidation:
    severity = Severity(ctx.disruption.severity)
    checks: list[EvidenceCheck] = []
    per_action_tags: list[tuple[EvidenceTag, ...]] = []
    for idx, action in enumerate(proposal.actions):
        tags = required_tags(action, ctx)
        per_action_tags.append(tags)
        option = ctx.logistics_options.get(action.logistics_option_id)
        if option is None:
            checks.append(EvidenceCheck(scenario_id=scenario_id, claim_ref=f"action:{idx}",
                                        required_tag=EvidenceTag.STANDARD_FREIGHT, passed=False,
                                        failure_reason=f"UNKNOWN_LOGISTICS_OPTION:{action.logistics_option_id}"))
        for tag in tags:
            checks.append(_claim_check(scenario_id, f"action:{idx}", tag, action.evidence_refs, index,
                                       supplier_id=action.supplier_id, mode=None if option is None else option.mode,
                                       severity=severity))
    if proposal.use_on_hand_units > 0:
        checks.append(_claim_check(scenario_id, "on_hand", EvidenceTag.USE_ON_HAND_INVENTORY,
                                   proposal.on_hand_evidence_refs, index, supplier_id=None, mode=None,
                                   severity=severity))
    for kind, claims in (("assumption", proposal.assumptions), ("trade_off", proposal.trade_offs)):
        for i, claim in enumerate(claims):
            if not claim.evidence_refs:
                continue  # labelled "Not Evidenced" by the caller; not a material claim
            bad = [c for c in claim.evidence_refs if index.get(c) is None or index.get(c).status != "usable"]
            checks.append(EvidenceCheck(
                scenario_id=scenario_id, claim_ref=f"{kind}:{i}", required_tag=MEMBERSHIP_ONLY, passed=not bad,
                supporting_chunk_ids=tuple(c for c in claim.evidence_refs if c not in bad),
                failure_reason=None if not bad else "invalid or unusable evidence: " + ", ".join(bad)))
    supported = bool(checks) and all(c.passed for c in checks) and any(
        c.passed and c.required_tag != MEMBERSHIP_ONLY for c in checks)
    cited = tuple(dict.fromkeys(
        [r for a in proposal.actions for r in a.evidence_refs] + list(proposal.on_hand_evidence_refs)
        + [r for c in (*proposal.assumptions, *proposal.trade_offs) for r in c.evidence_refs]))
    return EvidenceValidation(tuple(checks), supported, cited, tuple(per_action_tags))
