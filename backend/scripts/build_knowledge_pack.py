"""Build the synthetic knowledge-pack PDFs deterministically from Markdown sources.

Usage (from backend/):
    python scripts/build_knowledge_pack.py                         # approved pack
    python scripts/build_knowledge_pack.py tests/fixtures/knowledge # test fixtures
    python scripts/build_knowledge_pack.py --check                  # verify files match a fresh build

Layout: one A4 page per section (page number = section position), a synthetic-data banner
on every page, fixed PDF metadata and no new file identifier, so the same sources always
produce byte-identical PDFs. Writes ``checksums.json`` (SHA-256 per PDF) next to the manifest.
PDF generation only: text extraction/parsing belongs to T5.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import pymupdf  # noqa: E402

from services.knowledge_manifest import load_manifest, parse_source  # noqa: E402

FIXED_DATE = "D:20260101000000Z"
PAGE = pymupdf.paper_rect("a4")
MARGIN = 56


def _render(doc_meta, title: str, sections: list[tuple[str, str]], out_path: Path) -> None:
    pdf = pymupdf.open()
    banner = f"SYNTHETIC DATA - {doc_meta.doc_id} v{doc_meta.version} - {doc_meta.approval_status.value.upper()}"
    for heading, body in sections:
        page = pdf.new_page(width=PAGE.width, height=PAGE.height)
        page.insert_text((MARGIN, MARGIN - 20), banner, fontname="helv", fontsize=8)
        page.insert_text((MARGIN, MARGIN + 4), title, fontname="hebo", fontsize=12)
        page.insert_text((MARGIN, MARGIN + 32), heading, fontname="hebo", fontsize=11)
        box = pymupdf.Rect(MARGIN, MARGIN + 44, PAGE.width - MARGIN, PAGE.height - MARGIN)
        overflow = page.insert_textbox(box, body, fontname="helv", fontsize=10, align=0)
        if overflow < 0:
            raise ValueError(f"{doc_meta.doc_id} section '{heading}' does not fit on one page")
    pdf.set_metadata({
        "title": title, "author": "Synthetic knowledge pack (demo)", "subject": f"{doc_meta.doc_id} v{doc_meta.version}",
        "keywords": "synthetic; demonstration only", "creator": "build_knowledge_pack.py",
        "producer": "build_knowledge_pack.py", "creationDate": FIXED_DATE, "modDate": FIXED_DATE,
    })
    pdf.save(out_path, garbage=4, deflate=True, no_new_id=True)
    pdf.close()


def build(pack_dir: Path, out_dir: Path | None = None) -> dict[str, str]:
    manifest = load_manifest(pack_dir / "manifest.json")
    out_dir = out_dir or pack_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    checksums: dict[str, str] = {}
    for doc in manifest.documents:
        title, sections = parse_source((pack_dir / doc.source_file).read_text(encoding="utf-8"))
        target = out_dir / doc.pdf_file
        _render(doc, title, sections, target)
        checksums[doc.pdf_file] = hashlib.sha256(target.read_bytes()).hexdigest()
    return dict(sorted(checksums.items()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pack_dir", nargs="?", default=str(BACKEND / "knowledge_pack"))
    parser.add_argument("--check", action="store_true", help="verify committed PDFs/checksums without writing")
    args = parser.parse_args(argv)
    pack_dir = Path(args.pack_dir).resolve()
    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            fresh = build(pack_dir, Path(tmp))
        recorded = json.loads((pack_dir / "checksums.json").read_text(encoding="utf-8"))
        on_disk = {name: hashlib.sha256((pack_dir / name).read_bytes()).hexdigest() for name in recorded}
        ok = fresh == recorded == on_disk
        print("knowledge pack up to date" if ok else "knowledge pack OUT OF DATE: rebuild and commit")
        return 0 if ok else 1
    checksums = build(pack_dir)
    (pack_dir / "checksums.json").write_text(json.dumps(checksums, indent=2) + "\n", encoding="utf-8")
    for name, digest in checksums.items():
        print(f"{digest}  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
