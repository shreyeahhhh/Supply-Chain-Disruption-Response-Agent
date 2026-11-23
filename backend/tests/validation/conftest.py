from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest

from models.enums import Severity
from models.signal import DisruptionSignal
from services.case_context import CaseContext
from services.evidence_validator import EvidenceIndex, EvidenceRef, required_tags
from services.ingestion_service import KnowledgeSource, sources_fingerprint
from services.knowledge_manifest import KnowledgeCatalog, classify_document, load_manifest
from services.scenario_calculator import ActionInput, ProposalInput
from tests.support.knowledge import BACKEND, PACK, load_master

RUN = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"
NOW = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
EXPECTED = json.loads((BACKEND / "data" / "cases" / "expected_outcomes.json").read_text(encoding="utf-8"))
MASTER = load_master()


def case_entry(case_id: str) -> dict:
    return next(c for c in EXPECTED["cases"] if c["case_id"] == case_id)


def context(case_id: str = "DEMO-001", **disruption_changes) -> CaseContext:
    raw = json.loads((BACKEND / "data" / "cases" / case_entry(case_id)["signal_file"]).read_text(encoding="utf-8"))
    disruption = DisruptionSignal.model_validate(raw).to_disruption(
        run_id=RUN, source_filename="x.json", source_sha256="a" * 64, received_at=NOW)
    if disruption_changes:  # re-validate (model_copy would skip validation)
        disruption = type(disruption).model_validate({**disruption.model_dump(), **disruption_changes})
    return CaseContext(disruption=disruption, item=MASTER["inventory_items"][0],
                       suppliers={s.supplier_id: s for s in MASTER["suppliers"]},
                       logistics_options={o.option_id: o for o in MASTER["logistics_options"]})


def manifest_evidence(as_of: date) -> EvidenceIndex:
    """One evidence ref per approved-pack section (chunk id '{doc}:v{n}:{section}:c0'), with the T5 validity
    status for ``as_of`` and the manifest's tags, scopes and severity conditions."""
    manifest = load_manifest(PACK / "manifest.json")
    catalog = KnowledgeCatalog([manifest], sources_fingerprint([KnowledgeSource(PACK / "manifest.json")]))
    refs = []
    for doc in manifest.documents:
        status = classify_document(doc, manifest.documents, as_of).value
        for section in doc.sections:
            refs.append(EvidenceRef(
                chunk_id=f"{doc.doc_id}:v{doc.version}:{section.section_id}:c0", doc_id=doc.doc_id,
                version=doc.version, doc_type=doc.doc_type, status=status,
                tags=tuple({"tag": t.tag.value, "scope_supplier_ids": list(t.scope_supplier_ids) if t.scope_supplier_ids else None,
                            "scope_modes": [m.value for m in t.scope_modes] if t.scope_modes else None}
                           for t in section.tags),
                conditions=catalog.tag_conditions(doc.doc_id, doc.version, section.section_id)))
    return EvidenceIndex(refs)


ALT = "CTR-AURORA-2026:v2:s3:c0"
INV = "SOP-DISR-001:v1:s3:c0"
STD = "SOP-DISR-001:v1:s4:c0"
AIR = "SOP-DISR-001:v1:s5:c0"
ALLOW = "POL-SUPPLIER-003:v3:s2:c0"
SPEND = "POL-SUPPLIER-003:v3:s3:c0"


def cited(proposal: dict, ctx: CaseContext) -> ProposalInput:
    """Golden proposal with correct, minimal citations: per action the alternate-sourcing chunk and the chunk for
    its freight mode; on-hand use cites the inventory chunk. Scope/severity are NOT pre-checked here."""
    base = ProposalInput.from_dict(proposal)
    actions = []
    for a in base.actions:
        refs = []
        for tag in required_tags(a, ctx):
            refs.append({"alternate_supplier_sourcing": ALT, "expedited_air_freight": AIR,
                         "standard_freight": STD}[tag.value])
        actions.append(ActionInput(a.supplier_id, a.item_id, a.quantity, a.logistics_option_id, tuple(refs)))
    return ProposalInput(use_on_hand_units=base.use_on_hand_units, actions=tuple(actions),
                         on_hand_evidence_refs=(INV,) if base.use_on_hand_units else (), title=base.title)


def proposal(*actions, u=200, refs=None, on_hand_refs=None) -> ProposalInput:
    acts = tuple(ActionInput(s, "ITEM-VALVE-200", q, o, tuple(refs if refs is not None else ())) for s, q, o in actions)
    return ProposalInput(use_on_hand_units=u, actions=acts,
                         on_hand_evidence_refs=tuple(on_hand_refs if on_hand_refs is not None else ((INV,) if u else ())))


@pytest.fixture()
def evidence_2026():
    return manifest_evidence(date(2026, 12, 1))


@pytest.fixture()
def severities():
    return Severity
