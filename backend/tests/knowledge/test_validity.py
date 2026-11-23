"""Document eligibility on a signal date (T5 brief point 3) and manifest-held conditions."""

from __future__ import annotations

from datetime import date

import pytest

from models.enums import DocApprovalStatus, Severity
from services.ingestion_service import KnowledgeSource, sources_fingerprint
from services.knowledge_manifest import DocumentStatus, KnowledgeCatalog, document_validity, load_manifest
from tests.support.knowledge import FIXTURES, PACK

BASE = dict(approval_status=DocApprovalStatus.APPROVED, newer_approved_version_exists=False,
            effective_date=date(2026, 2, 1), review_due_date=date(2027, 3, 31), expiry_date=date(2027, 12, 31))


@pytest.mark.parametrize(
    ("change", "as_of", "expected"),
    [
        ({}, date(2026, 12, 1), DocumentStatus.USABLE),
        ({}, date(2026, 2, 1), DocumentStatus.USABLE),           # effective on the day
        ({}, date(2027, 3, 31), DocumentStatus.USABLE),          # review due on the day
        ({}, date(2026, 1, 31), DocumentStatus.NOT_YET_EFFECTIVE),
        ({}, date(2027, 4, 1), DocumentStatus.STALE_REVIEW_EXPIRED),
        ({"review_due_date": date(2028, 6, 30)}, date(2028, 1, 1), DocumentStatus.EXPIRED),
        ({"review_due_date": date(2028, 6, 30)}, date(2027, 12, 31), DocumentStatus.USABLE),  # expiry day
        ({"expiry_date": None}, date(2027, 1, 1), DocumentStatus.USABLE),
        ({"approval_status": DocApprovalStatus.DRAFT}, date(2026, 12, 1), DocumentStatus.UNAPPROVED),
        ({"approval_status": DocApprovalStatus.RETIRED}, date(2026, 12, 1), DocumentStatus.UNAPPROVED),
        ({"newer_approved_version_exists": True}, date(2026, 12, 1), DocumentStatus.SUPERSEDED),
    ],
)
def test_validity_rules(change, as_of, expected):
    assert document_validity(**{**BASE, **change}, as_of=as_of) == expected


def test_precedence_of_reasons():
    everything_wrong = dict(approval_status=DocApprovalStatus.DRAFT, newer_approved_version_exists=True,
                            effective_date=date(2030, 1, 1), review_due_date=date(2030, 1, 1),
                            expiry_date=date(2030, 1, 2))
    assert document_validity(**everything_wrong, as_of=date(2031, 1, 1)) == DocumentStatus.UNAPPROVED
    superseded_and_expired = {**BASE, "newer_approved_version_exists": True}
    assert document_validity(**superseded_and_expired, as_of=date(2029, 1, 1)) == DocumentStatus.SUPERSEDED
    expired_and_stale = {**BASE}
    assert document_validity(**expired_and_stale, as_of=date(2028, 6, 1)) == DocumentStatus.EXPIRED


def test_catalog_exposes_expiry_and_severity_condition():
    sources = [KnowledgeSource(PACK / "manifest.json")]
    catalog = KnowledgeCatalog([load_manifest(PACK / "manifest.json")], sources_fingerprint(sources))
    assert catalog.expiry_date("CTR-AURORA-2026", 2) == date(2027, 12, 31)
    assert catalog.expiry_date("SOP-DISR-001", 1) is None
    conditions = catalog.tag_conditions("SOP-DISR-001", 1, "s5")
    assert set(conditions["expedited_air_freight"]) == {Severity.HIGH, Severity.CRITICAL}
    assert catalog.tag_conditions("SOP-DISR-001", 1, "s4") == {"standard_freight": None}
    assert catalog.document("NOPE", 1) is None and catalog.tag_conditions("NOPE", 1, "s1") == {}


def test_only_air_freight_carries_a_severity_condition():
    for path in (PACK / "manifest.json", FIXTURES / "manifest.json"):
        for doc in load_manifest(path).documents:
            for section in doc.sections:
                for tag in section.tags:
                    if tag.tag.value == "expedited_air_freight":
                        assert set(tag.applicable_severities) == {Severity.HIGH, Severity.CRITICAL}
                    else:
                        assert tag.applicable_severities is None


def test_fingerprint_changes_with_any_manifest_byte(tmp_path):
    a = tmp_path / "manifest.json"
    a.write_text((PACK / "manifest.json").read_text(encoding="utf-8"), encoding="utf-8")
    before = sources_fingerprint([KnowledgeSource(a)])
    a.write_text(a.read_text(encoding="utf-8").replace("2027-12-31", "2026-06-30"), encoding="utf-8")
    assert sources_fingerprint([KnowledgeSource(a)]) != before
