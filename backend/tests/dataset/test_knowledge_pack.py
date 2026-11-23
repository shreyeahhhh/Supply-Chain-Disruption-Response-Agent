from __future__ import annotations

import hashlib
import importlib.util
import re
from datetime import date

import pytest

from models.enums import DocApprovalStatus, DocType, EvidenceTag, Role
from persistence.errors import ConflictingWriteError
from persistence.repositories import WriteResult
from services.knowledge_manifest import (
    DocumentStatus,
    classify_document,
    manifest_problems,
    parse_source,
    to_models,
)


def _builder(paths):
    spec = importlib.util.spec_from_file_location("build_knowledge_pack", paths["backend"] / "scripts" /
                                                  "build_knowledge_pack.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _text(paths, base, doc) -> dict[str, str]:
    _, sections = parse_source((paths[base] / doc.source_file).read_text(encoding="utf-8"))
    return {s.section_id: body for s, (_, body) in zip(doc.sections, sections)}


def _doc(manifest, doc_id, version=None):
    return next(d for d in manifest.documents if d.doc_id == doc_id and (version is None or d.version == version))


# ---- metadata and approval ------------------------------------------------------------------
def test_manifests_are_consistent_with_sources_and_users(paths, pack_manifest, fixture_manifest, master):
    roles = {u.user_id: u.role for u in master["users"]}
    assert manifest_problems(pack_manifest, paths["pack"], roles) == []
    assert manifest_problems(fixture_manifest, paths["fixtures"], roles) == []
    assert pack_manifest.synthetic and not pack_manifest.test_only
    assert fixture_manifest.synthetic and fixture_manifest.test_only


def test_approved_pack_has_three_documents_covering_all_types(pack_manifest):
    docs = pack_manifest.documents
    assert 3 <= len(docs) <= 5 and len(docs) == 3  # BRD §5: up to three approved knowledge documents
    assert {d.doc_type for d in docs} == set(DocType)
    assert all(d.approval_status == DocApprovalStatus.APPROVED for d in docs)
    assert all(d.fixture_purpose is None for d in docs)


def test_every_document_has_complete_metadata(pack_manifest, fixture_manifest):
    for doc in (*pack_manifest.documents, *fixture_manifest.documents):
        assert doc.doc_id and doc.version >= 1 and doc.title and doc.doc_type and doc.supplier_scope
        assert doc.effective_date <= doc.review_due_date
        if doc.doc_type == DocType.CONTRACT:
            assert doc.expiry_date is not None  # contracts carry an expiry date
    assert {d.fixture_purpose for d in fixture_manifest.documents} == {"superseded", "unapproved", "stale",
                                                                      "prompt_injection"}


def test_approval_is_explicit_and_by_a_domain_expert(pack_manifest, fixture_manifest, master):
    roles = {u.user_id: u.role for u in master["users"]}
    for doc in (*pack_manifest.documents, *fixture_manifest.documents):
        if doc.approval_status == DocApprovalStatus.APPROVED:
            assert roles[doc.approved_by] == Role.DOMAIN_EXPERT and doc.approval_date <= doc.effective_date
        else:
            assert doc.approved_by is None and doc.approval_date is None
    draft = _doc(fixture_manifest, "SOP-DISR-002")
    assert draft.approval_status == DocApprovalStatus.DRAFT


def test_pack_covers_every_action_and_policy_tag(pack_manifest):
    granted = {(t.tag, tuple(m.value for m in (t.scope_modes or ()))) for d in pack_manifest.documents
               for s in d.sections for t in s.tags}
    tags = {t for t, _ in granted}
    assert tags == set(EvidenceTag)
    modes = {m for t, ms in granted if t == EvidenceTag.STANDARD_FREIGHT for m in ms}
    assert modes == {"road", "sea"}


# ---- PDFs ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("base", ["pack", "fixtures"])
def test_pdfs_match_recorded_checksums(paths, base):
    recorded = paths["checksums"](paths[base])
    for name, digest in recorded.items():
        assert hashlib.sha256((paths[base] / name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("base", ["pack", "fixtures"])
def test_pdf_build_is_byte_deterministic(paths, base, tmp_path):
    builder = _builder(paths)
    first = builder.build(paths[base], tmp_path / "a")
    second = builder.build(paths[base], tmp_path / "b")
    assert first == second == paths["checksums"](paths[base])


# ---- consistency with master data ----------------------------------------------------------------
def test_contract_facts_match_master_data(paths, pack_manifest, master):
    text = _text(paths, "pack", _doc(pack_manifest, "CTR-AURORA-2026"))
    aurora = next(s for s in master["suppliers"] if s.supplier_id == "SUP-AURORA")
    assert f"USD {aurora.unit_price_cents / 100:.2f}" in text["s2"]
    assert f"{aurora.lead_time_days} calendar days" in text["s2"]
    assert f"{aurora.capacity_units:,} units" in text["s2"]
    scope = _doc(pack_manifest, "CTR-AURORA-2026").sections[2].tags[0].scope_supplier_ids
    for supplier_id in scope:
        assert supplier_id in text["s3"]
    assert "not authorised" in text["s3"]


def test_sop_facts_match_master_data(paths, pack_manifest, master):
    text = _text(paths, "pack", _doc(pack_manifest, "SOP-DISR-001"))
    item = master["inventory_items"][0]
    assert f"reorder level of {item.item_id} is {item.reorder_level} units" in text["s3"]
    for option in master["logistics_options"]:
        section = text["s5"] if option.mode.value == "air" else text["s4"]
        assert option.option_id in section
        assert f"{option.transit_days} calendar days" in section
        assert f"USD {option.cost_cents // 100:,}" in section
    assert "Rail freight is not an approved option" in text["s4"]


def test_supplier_policy_matches_allowlist_statuses(paths, pack_manifest, master):
    text = _text(paths, "pack", _doc(pack_manifest, "POL-SUPPLIER-003"))["s2"]
    approved_part, rest = text.split("Not approved:")
    not_approved_part, suspended_part = rest.split("Suspended:")
    for supplier in master["suppliers"]:
        target = {"approved": approved_part.split("Approved suppliers:")[1], "not_approved": not_approved_part,
                  "suspended": suspended_part}[supplier.allowlist_status.value]
        assert supplier.supplier_id in target, supplier.supplier_id
        others = [p for k, p in {"approved": approved_part, "not_approved": not_approved_part,
                                 "suspended": suspended_part}.items() if k != supplier.allowlist_status.value]
        assert all(supplier.supplier_id not in p for p in others), supplier.supplier_id


def test_dates_stated_in_text_match_manifest(paths, pack_manifest):
    for doc in pack_manifest.documents:
        body = " ".join(_text(paths, "pack", doc).values())
        assert doc.effective_date.isoformat() in body
        assert doc.review_due_date.isoformat() in body
        if doc.expiry_date:
            assert doc.expiry_date.isoformat() in body


def test_sources_are_marked_synthetic(paths, pack_manifest, fixture_manifest):
    for base, manifest in (("pack", pack_manifest), ("fixtures", fixture_manifest)):
        for doc in manifest.documents:
            text = (paths[base] / doc.source_file).read_text(encoding="utf-8")
            assert "synthetic" in text.lower()
            if manifest.test_only:
                assert "TEST FIXTURE ONLY" in text


def test_text_does_not_claim_tags_or_approval_for_unapproved_documents(paths, fixture_manifest):
    draft = _doc(fixture_manifest, "SOP-DISR-002")
    assert "NOT been approved" in " ".join(_text(paths, "fixtures", draft).values())


# ---- exclusion of stale, superseded and unapproved documents --------------------------------------
def test_classification_identifies_documents_to_exclude(pack_manifest, fixture_manifest):
    everything = (*pack_manifest.documents, *fixture_manifest.documents)
    on = date(2026, 12, 1)
    status = {(d.doc_id, d.version): classify_document(d, everything, on) for d in everything}
    assert status[("CTR-AURORA-2026", 2)] == DocumentStatus.USABLE
    assert status[("SOP-DISR-001", 1)] == DocumentStatus.USABLE
    assert status[("POL-SUPPLIER-003", 3)] == DocumentStatus.USABLE
    assert status[("POL-SUPPLIER-003", 2)] == DocumentStatus.SUPERSEDED
    assert status[("SOP-DISR-002", 1)] == DocumentStatus.UNAPPROVED
    assert status[("CTR-DUNMORE-2025", 1)] == DocumentStatus.STALE_REVIEW_EXPIRED
    later = date(2027, 4, 5)  # DEMO-006 signal date
    assert classify_document(_doc(pack_manifest, "SOP-DISR-001"), everything, later) == \
        DocumentStatus.STALE_REVIEW_EXPIRED
    assert classify_document(_doc(pack_manifest, "SOP-DISR-001"), everything, date(2027, 3, 31)) == \
        DocumentStatus.USABLE  # boundary: review date itself is still current


def test_documents_register_through_repository_and_exclusions_hold(repos, paths, pack_manifest, fixture_manifest,
                                                                     master):
    repos.reference.add_master_data(users=master["users"])
    for manifest, base in ((pack_manifest, "pack"), (fixture_manifest, "fixtures")):
        for source, sections, tags in to_models(manifest, registered_at=paths["registered_at"],
                                                checksums=paths["checksums"](paths[base])):
            assert repos.knowledge.register_document(source, sections, tags) == WriteResult.INSERTED
    latest = {(s.doc_id, s.version) for s in repos.knowledge.list_approved_policy_sources()}
    assert ("POL-SUPPLIER-003", 3) in latest and ("POL-SUPPLIER-003", 2) not in latest  # superseded excluded
    assert all(doc_id != "SOP-DISR-002" for doc_id, _ in latest)  # draft excluded
    assert repos.knowledge.get_policy_source("CTR-AURORA-2026", 2).page_count == 4


def test_document_registration_is_idempotent_and_rejects_conflicts(repos, paths, pack_manifest, master):
    repos.reference.add_master_data(users=master["users"])
    models = to_models(pack_manifest, registered_at=paths["registered_at"], checksums=paths["checksums"](paths["pack"]))
    for source, sections, tags in models:
        repos.knowledge.register_document(source, sections, tags)
    for source, sections, tags in models:
        assert repos.knowledge.register_document(source, sections, tags) == WriteResult.ALREADY_PRESENT
    source, sections, tags = models[1]
    tampered = source.model_copy(update={"review_due_date": date(2028, 1, 1)})
    with pytest.raises(ConflictingWriteError):
        repos.knowledge.register_document(tampered, sections, tags)
    assert repos.knowledge.get_policy_source(source.doc_id, source.version).review_due_date == source.review_due_date


def test_injection_fixture_carries_no_tags(fixture_manifest):
    doc = _doc(fixture_manifest, "NOTICE-INJ-001")
    assert all(not s.tags for s in doc.sections)


def test_model_conversion_requires_built_pdfs(pack_manifest, paths):
    with pytest.raises(ValueError, match="no checksum"):
        to_models(pack_manifest, registered_at=paths["registered_at"], checksums={})


def test_source_parser_rejects_malformed_documents():
    with pytest.raises(ValueError):
        parse_source("no title here\n## 1. A\ntext")
    with pytest.raises(ValueError):
        parse_source("# T\n## 1. Empty\n")
    title, sections = parse_source("# T\n## 1. A\nline one\nline   two\n")
    assert title == "T" and sections == [("1. A", "line one line two")]
    assert re  # keep import used
