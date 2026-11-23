from __future__ import annotations

from datetime import date

import pytest

from models.domain import IndexBuild, Supplier
from models.enums import DocType
from persistence.errors import ConflictingWriteError, ConstraintViolationError, RecordNotFoundError
from persistence.repositories import WriteResult


# ---- reference data ---------------------------------------------------------------------
def test_get_and_list_reference_data(seeded):
    ref = seeded.reference
    assert ref.get_user("mgr1").role.value == "supply_chain_manager"
    assert ref.get_supplier("S4").allowlist_status.value == "not_approved"
    assert ref.get_inventory_item("ITEM-A").available_on_hand == 200
    assert [s.supplier_id for s in ref.list_suppliers(["S3", "S2", "S3"])] == ["S2", "S3"]
    assert ref.list_suppliers([]) == []
    assert [o.option_id for o in ref.list_logistics_options()] == ["L1", "L2", "L3"]
    assert ref.get_logistics_option("L1").mode.value == "air"


@pytest.mark.parametrize("call", [
    lambda r: r.get_user("nobody"), lambda r: r.get_supplier("S9"),
    lambda r: r.get_inventory_item("ITEM-Z"), lambda r: r.get_logistics_option("L9"),
])
def test_missing_reference_records_raise_not_found(seeded, call):
    with pytest.raises(RecordNotFoundError):
        call(seeded.reference)


def test_master_data_reload_is_idempotent(seeded, master):
    summary = seeded.reference.add_master_data(**master)
    assert summary["suppliers"] == {WriteResult.INSERTED: 0, WriteResult.ALREADY_PRESENT: 4}


def test_master_data_load_is_all_or_nothing(repos, master):
    changed = Supplier(supplier_id="S2", name="Alt Two", allowlist_status="approved", lead_time_days=5,
                       capacity_units=999, unit_price_cents=4000, risk_rating=2)  # conflicts with S2 above
    with pytest.raises(ConflictingWriteError):
        repos.reference.add_master_data(users=master["users"], suppliers=[*master["suppliers"], changed])
    assert repos.reference.list_users() == [] and repos.reference.list_suppliers() == []


def test_conflicting_master_record_rejected(seeded):
    changed = Supplier(supplier_id="S1", name="Primary", allowlist_status="not_approved", lead_time_days=6,
                       capacity_units=2000, unit_price_cents=3500, risk_rating=3, contract_ref="SUP-CONTRACT")
    with pytest.raises(ConflictingWriteError):
        seeded.reference.add_master_data(suppliers=[changed])
    assert seeded.reference.get_supplier("S1").allowlist_status.value == "approved"


# ---- knowledge ----------------------------------------------------------------------------
def test_approved_sources_and_versions(seeded):
    k = seeded.knowledge
    assert {s.doc_id for s in k.list_approved_policy_sources()} == {"SUP-CONTRACT", "SOP-DISRUPTION"}
    assert {s.doc_id for s in k.list_policy_sources()} == {"SUP-CONTRACT", "SOP-DISRUPTION", "DRAFT-DOC"}
    assert k.get_policy_source("SUP-CONTRACT", 2).approved_by == "exp1"
    with pytest.raises(RecordNotFoundError):
        k.get_policy_source("SUP-CONTRACT", 9)


def test_new_approved_version_supersedes_and_changes_fingerprint(seeded, make_source):
    k = seeded.knowledge
    before = k.knowledge_fingerprint()
    k.register_document(make_source("SUP-CONTRACT", 3, DocType.CONTRACT))
    latest = {s.doc_id: s.version for s in k.list_approved_policy_sources()}
    assert latest["SUP-CONTRACT"] == 3
    assert len(k.list_approved_policy_sources(latest_only=False)) == 3
    assert k.knowledge_fingerprint() != before


def test_draft_version_does_not_change_latest_or_fingerprint(seeded, make_source):
    k = seeded.knowledge
    before = k.knowledge_fingerprint()
    k.register_document(make_source("SUP-CONTRACT", 4, DocType.CONTRACT, status="draft"))
    assert {s.doc_id: s.version for s in k.list_approved_policy_sources()}["SUP-CONTRACT"] == 2
    assert k.knowledge_fingerprint() == before


def test_register_document_is_idempotent_and_detects_changes(seeded, make_source):
    k = seeded.knowledge
    assert k.register_document(make_source("SUP-CONTRACT", 2, DocType.CONTRACT)) == WriteResult.ALREADY_PRESENT
    with pytest.raises(ConflictingWriteError):
        k.register_document(make_source("SUP-CONTRACT", 2, DocType.CONTRACT, review_due=date(2028, 1, 1)))


def test_active_index_and_chunks(seeded):
    k = seeded.knowledge
    assert k.get_active_index_build().index_build_id == "IB1"
    chunks = k.get_chunks(["SUP-CONTRACT:v2:alt:c0", "missing"])
    assert set(chunks) == {"SUP-CONTRACT:v2:alt:c0"}
    assert k.get_chunk_by_vector_row("IB1", 1).chunk_id == "SOP-DISRUPTION:v1:std:c0"
    with pytest.raises(RecordNotFoundError):
        k.get_chunk_by_vector_row("IB1", 99)
    tags = k.get_chunk_tags(["SUP-CONTRACT:v2:alt:c0", "SOP-DISRUPTION:v1:std:c0", "nope"])
    assert tags["SUP-CONTRACT:v2:alt:c0"] == [{"tag": "alternate_supplier_sourcing", "scope_supplier_ids": None,
                                              "scope_modes": None}]
    assert tags["SOP-DISRUPTION:v1:std:c0"][0]["scope_modes"] == ["road"]
    assert tags["nope"] == []


def test_activating_another_build_switches_and_changes_fingerprint(seeded):
    k = seeded.knowledge
    before = k.knowledge_fingerprint()
    build = k.get_active_index_build().model_copy(update={"index_build_id": "IB2", "manifest_sha256": "b" * 64})
    k.add_index_build(build, [])
    k.activate_index_build("IB2")
    assert k.get_active_index_build().index_build_id == "IB2"
    assert k.knowledge_fingerprint() != before
    with pytest.raises(RecordNotFoundError):
        k.activate_index_build("IB-NOPE")


def test_tag_rules_enforced_through_repository(seeded, make_source):
    from models.domain import PolicySection, SectionTag
    from models.enums import EvidenceTag

    k = seeded.knowledge
    src = make_source("SUP-POLICY", 1, DocType.SUPPLIER_POLICY)
    sec = PolicySection(doc_id="SUP-POLICY", version=1, section_id="s", heading="S", page_start=1, page_end=1)
    # Model layer would reject this tag on a supplier policy; build it as SOP to reach the DB rule.
    bad = SectionTag(doc_id="SUP-POLICY", version=1, section_id="s", doc_type=DocType.SOP,
                     tag=EvidenceTag.USE_ON_HAND_INVENTORY)
    with pytest.raises(ConstraintViolationError):
        k.register_document(src, [sec], [bad])
    with pytest.raises(RecordNotFoundError):  # whole registration rolled back
        k.get_policy_source("SUP-POLICY", 1)


def test_index_build_rejects_out_of_range_chunk_params():
    with pytest.raises(Exception):
        IndexBuild(index_build_id="X", embedding_model="m", embedding_dim=384, normalized=True, distance="ip",
                   chunk_size=900, chunk_overlap=80, source_versions=(), manifest_sha256="a" * 64,
                   index_file_sha256="a" * 64, built_at="2026-12-01T00:00:00+00:00", is_active=False)
