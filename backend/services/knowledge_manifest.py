"""Knowledge-pack manifest: loading, validation, metadata classification and model conversion.

The manifest is the Domain-Expert-approved record of each document's identity, approval,
dates, supplier scope, sections and claim tags (plan §9.1, assumption A7). Tags come ONLY
from here, never from document text. This module reads the manifest and the Markdown
sources; it does not parse PDFs, chunk, embed or retrieve (T5).
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from models.domain import PolicySection, PolicySource, SectionTag
from models.enums import DocApprovalStatus, DocType, EvidenceTag, Role, Severity, TransportMode

_HEADING_RE = re.compile(r"^## (.+)$", re.M)
_TITLE_RE = re.compile(r"^# (.+)$", re.M)


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ManifestTag(_M):
    tag: EvidenceTag
    scope_supplier_ids: tuple[str, ...] | None = None
    scope_modes: tuple[TransportMode, ...] | None = None
    # Condition stated by the document (e.g. SOP-DISR-001 s5: air freight only for high/critical).
    # Not stored in the T2 schema; read from the hash-verified manifest by T6 validation (see KnowledgeCatalog).
    applicable_severities: tuple[Severity, ...] | None = None

    @model_validator(mode="after")
    def _severity_scope(self):
        if self.applicable_severities is not None and len(self.applicable_severities) == 0:
            raise ValueError("applicable_severities must be null (any severity) or non-empty")
        return self


class ManifestSection(_M):
    section_id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    heading: str = Field(min_length=1, max_length=200)
    tags: tuple[ManifestTag, ...] = ()


class ManifestDocument(_M):
    doc_id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    version: int = Field(ge=1)
    title: str
    doc_type: DocType
    approval_status: DocApprovalStatus
    approved_by: str | None
    approval_date: date | None
    effective_date: date
    review_due_date: date
    expiry_date: date | None
    supplier_scope: Literal["all"] | tuple[str, ...]
    fixture_purpose: Literal["superseded", "unapproved", "stale", "prompt_injection"] | None = None
    # Who registered a draft (four-eyes rule: that person cannot approve it). Optional for approved documents.
    prepared_by: str | None = None
    source_file: str
    pdf_file: str
    sections: tuple[ManifestSection, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _rules(self):
        if self.approval_status == DocApprovalStatus.APPROVED:
            if not self.approved_by or not self.approval_date:
                raise ValueError(f"{self.doc_id} v{self.version}: approved documents need approved_by and approval_date")
            if self.approval_date > self.effective_date:
                raise ValueError(f"{self.doc_id} v{self.version}: approval_date after effective_date")
        elif self.approved_by or self.approval_date:
            raise ValueError(f"{self.doc_id} v{self.version}: a non-approved document must not carry approval data")
        if self.review_due_date < self.effective_date:
            raise ValueError(f"{self.doc_id} v{self.version}: review_due_date before effective_date")
        if self.expiry_date is not None and self.expiry_date < self.review_due_date:
            raise ValueError(f"{self.doc_id} v{self.version}: expiry_date before review_due_date")
        ids = [s.section_id for s in self.sections]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{self.doc_id} v{self.version}: duplicate section ids")
        return self


class Manifest(_M):
    pack_id: str
    synthetic: Literal[True]
    test_only: bool
    notice: str
    layout: str
    documents: tuple[ManifestDocument, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self):
        keys = [(d.doc_id, d.version) for d in self.documents]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate (doc_id, version) in manifest")
        return self


def load_manifest(path: Path) -> Manifest:
    return Manifest.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))


def parse_source(markdown: str) -> tuple[str, list[tuple[str, str]]]:
    """Return (title, [(heading, body), ...]) for a source document: one '# ' title, '## ' sections."""
    titles = _TITLE_RE.findall(markdown)
    if len(titles) != 1:
        raise ValueError("source must contain exactly one '# ' title")
    parts = _HEADING_RE.split(markdown)
    sections = [(parts[i].strip(), " ".join(parts[i + 1].split())) for i in range(1, len(parts), 2)]
    if any(not body for _, body in sections):
        raise ValueError("every section needs body text")
    return titles[0].strip(), sections


def manifest_problems(manifest: Manifest, base_dir: Path, users: dict[str, Role] | None = None) -> list[str]:
    """Cross-checks that need files or master data. Empty list means the manifest is consistent."""
    problems: list[str] = []
    for doc in manifest.documents:
        where = f"{doc.doc_id} v{doc.version}"
        source = base_dir / doc.source_file
        if not source.exists():
            problems.append(f"{where}: source file missing: {doc.source_file}")
            continue
        title, sections = parse_source(source.read_text(encoding="utf-8"))
        if title != doc.title:
            problems.append(f"{where}: title differs from source")
        if [h for h, _ in sections] != [s.heading for s in doc.sections]:
            problems.append(f"{where}: section headings differ from source")
        if doc.doc_id not in " ".join(body for _, body in sections):
            problems.append(f"{where}: source text does not state its document ID")
        for section in doc.sections:
            for tag in section.tags:
                try:
                    SectionTag(doc_id=doc.doc_id, version=doc.version, section_id=section.section_id,
                               doc_type=doc.doc_type, tag=tag.tag, scope_supplier_ids=tag.scope_supplier_ids,
                               scope_modes=tag.scope_modes)
                except ValidationError as exc:
                    problems.append(f"{where} {section.section_id}: invalid tag {tag.tag.value}: {exc.errors()[0]['msg']}")
        if users is not None and doc.approved_by is not None and users.get(doc.approved_by) != Role.DOMAIN_EXPERT:
            problems.append(f"{where}: approved_by {doc.approved_by} is not a domain expert")
    return problems


class DocumentStatus(StrEnum):
    USABLE = "usable"
    UNAPPROVED = "unapproved"
    SUPERSEDED = "superseded"
    NOT_YET_EFFECTIVE = "not_yet_effective"
    EXPIRED = "expired"
    STALE_REVIEW_EXPIRED = "stale_review_expired"


def document_validity(
    *,
    approval_status: DocApprovalStatus,
    newer_approved_version_exists: bool,
    effective_date: date,
    review_due_date: date,
    expiry_date: date | None,
    as_of: date,
) -> DocumentStatus:
    """Single source of truth for document eligibility on a given date (T5 brief point 3).

    A document is usable approved evidence only if ALL hold: approved; not superseded by a newer
    approved version; effective on ``as_of``; not expired (expiry on/after ``as_of``); review not
    overdue (review due on/after ``as_of``). Precedence of the reported reason:
    unapproved > superseded > not_yet_effective > expired > stale_review_expired.
    Boundary dates count as valid (a document reviewed/expiring on the signal date is still current).
    """
    if approval_status != DocApprovalStatus.APPROVED:
        return DocumentStatus.UNAPPROVED
    if newer_approved_version_exists:
        return DocumentStatus.SUPERSEDED
    if effective_date > as_of:
        return DocumentStatus.NOT_YET_EFFECTIVE
    if expiry_date is not None and expiry_date < as_of:
        return DocumentStatus.EXPIRED
    if review_due_date < as_of:
        return DocumentStatus.STALE_REVIEW_EXPIRED
    return DocumentStatus.USABLE


def classify_document(doc: ManifestDocument, all_docs: tuple[ManifestDocument, ...], as_of: date) -> DocumentStatus:
    """Metadata-only status of a manifest document on a given date (delegates to ``document_validity``)."""
    newer = any(d.doc_id == doc.doc_id and d.version > doc.version and d.approval_status == DocApprovalStatus.APPROVED
                for d in all_docs)
    return document_validity(approval_status=doc.approval_status, newer_approved_version_exists=newer,
                             effective_date=doc.effective_date, review_due_date=doc.review_due_date,
                             expiry_date=doc.expiry_date, as_of=as_of)


class KnowledgeCatalog:
    """Manifest-derived attributes that the T2 schema does not store (expiry date, tag conditions).

    Constructed from manifest files whose combined SHA-256 must equal the active index build's
    ``manifest_sha256``; otherwise callers must treat the index as outdated. This keeps expiry
    and severity conditions enforceable without a schema change (see docs/t5_report.md §3).
    """

    def __init__(self, manifests: list[Manifest], manifest_sha256: str):
        self.manifest_sha256 = manifest_sha256
        self._docs = {(d.doc_id, d.version): d for m in manifests for d in m.documents}

    def document(self, doc_id: str, version: int) -> ManifestDocument | None:
        return self._docs.get((doc_id, version))

    def expiry_date(self, doc_id: str, version: int) -> date | None:
        doc = self.document(doc_id, version)
        return None if doc is None else doc.expiry_date

    def tag_conditions(self, doc_id: str, version: int, section_id: str) -> dict[str, tuple[Severity, ...] | None]:
        doc = self.document(doc_id, version)
        if doc is None:
            return {}
        section = next((s for s in doc.sections if s.section_id == section_id), None)
        return {} if section is None else {t.tag.value: t.applicable_severities for t in section.tags}


def to_models(
    manifest: Manifest, *, registered_at: datetime, checksums: dict[str, str], page_count_from_sections: bool = True
) -> list[tuple[PolicySource, list[PolicySection], list[SectionTag]]]:
    """Convert manifest entries into T2 models (one page per section, plan layout)."""
    out = []
    for doc in manifest.documents:
        if doc.pdf_file not in checksums:
            raise ValueError(f"no checksum for {doc.pdf_file}; build the pack first")
        source = PolicySource(
            doc_id=doc.doc_id, version=doc.version, name=doc.title, doc_type=doc.doc_type,
            approval_status=doc.approval_status, approved_by=doc.approved_by, effective_date=doc.effective_date,
            review_due_date=doc.review_due_date, file_name=doc.pdf_file, sha256=checksums[doc.pdf_file],
            page_count=len(doc.sections) if page_count_from_sections else None, registered_at=registered_at)
        sections = [PolicySection(doc_id=doc.doc_id, version=doc.version, section_id=s.section_id, heading=s.heading,
                                  page_start=i, page_end=i) for i, s in enumerate(doc.sections, start=1)]
        tags = [SectionTag(doc_id=doc.doc_id, version=doc.version, section_id=s.section_id, doc_type=doc.doc_type,
                           tag=t.tag, scope_supplier_ids=t.scope_supplier_ids, scope_modes=t.scope_modes)
                for s in doc.sections for t in s.tags]
        out.append((source, sections, tags))
    return out
