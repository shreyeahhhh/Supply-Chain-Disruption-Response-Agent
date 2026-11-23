"""Text extraction from knowledge-pack PDFs with PyMuPDF (BRD §8).

Layout contract (T4): one page per manifest section, in manifest order. Each page holds a
synthetic banner line, the document title, the section heading and the body text. The body is
returned with whitespace normalised; character offsets of chunks refer to this normalised body.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from services.errors import DocumentParseError
from services.knowledge_manifest import ManifestDocument


@dataclass(frozen=True)
class SectionText:
    section_id: str
    heading: str
    page: int  # 1-based
    body: str


def normalise(text: str) -> str:
    return " ".join(text.split())


def extract_sections(pdf_path: Path, doc: ManifestDocument) -> list[SectionText]:
    """Return one ``SectionText`` per manifest section; raise ``DocumentParseError`` on any mismatch."""
    try:
        pdf = pymupdf.open(pdf_path)
    except Exception as exc:  # PyMuPDF raises several types (FileNotFoundError, FileDataError, ...)
        raise DocumentParseError(f"{doc.doc_id} v{doc.version}: cannot open {pdf_path.name}: {exc}") from exc
    try:
        if pdf.needs_pass:
            raise DocumentParseError(f"{doc.doc_id} v{doc.version}: PDF is encrypted")
        if pdf.page_count != len(doc.sections):
            raise DocumentParseError(
                f"{doc.doc_id} v{doc.version}: {pdf.page_count} pages but {len(doc.sections)} manifest sections")
        out: list[SectionText] = []
        for number, section in enumerate(doc.sections, start=1):
            lines = [line.strip() for line in pdf[number - 1].get_text("text").splitlines() if line.strip()]
            if not lines or doc.doc_id not in lines[0] or f"v{doc.version}" not in lines[0]:
                raise DocumentParseError(f"{doc.doc_id} v{doc.version} page {number}: banner does not identify the document")
            try:
                heading_at = lines.index(section.heading)
            except ValueError as exc:
                raise DocumentParseError(
                    f"{doc.doc_id} v{doc.version} page {number}: heading {section.heading!r} not found") from exc
            body = normalise(" ".join(lines[heading_at + 1:]))
            if not body:
                raise DocumentParseError(f"{doc.doc_id} v{doc.version} page {number}: no body text (not a text PDF?)")
            out.append(SectionText(section.section_id, section.heading, number, body))
        return out
    finally:
        pdf.close()
