from __future__ import annotations

import shutil

import numpy as np
import pymupdf
import pytest

from services.errors import DocumentParseError, VectorIndexError
from services.knowledge_manifest import load_manifest, parse_source
from services.pdf_text import extract_sections, normalise
from services.vector_index import VectorIndex, file_sha256
from tests.support.knowledge import FIXTURES, PACK


@pytest.mark.parametrize(("base", "manifest"), [(PACK, PACK / "manifest.json"), (FIXTURES, FIXTURES / "manifest.json")])
def test_extracted_text_equals_approved_source(base, manifest):
    for doc in load_manifest(manifest).documents:
        sections = extract_sections(base / doc.pdf_file, doc)
        _, source = parse_source((base / doc.source_file).read_text(encoding="utf-8"))
        assert [s.section_id for s in sections] == [s.section_id for s in doc.sections]
        assert [s.page for s in sections] == list(range(1, len(doc.sections) + 1))
        for extracted, (heading, body) in zip(sections, source):
            assert extracted.heading == heading
            assert extracted.body == normalise(body)


def test_missing_and_corrupt_pdfs_raise(tmp_path):
    doc = load_manifest(PACK / "manifest.json").documents[0]
    with pytest.raises(DocumentParseError):
        extract_sections(tmp_path / "missing.pdf", doc)
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf at all")
    with pytest.raises(DocumentParseError):
        extract_sections(bad, doc)


def test_page_count_mismatch_raises():
    docs = load_manifest(PACK / "manifest.json").documents
    contract, sop = docs[0], docs[1]
    with pytest.raises(DocumentParseError, match="pages"):
        extract_sections(PACK / sop.pdf_file, contract)  # 7 pages vs 4 sections


def test_wrong_document_banner_raises(tmp_path):
    docs = load_manifest(PACK / "manifest.json").documents
    contract, policy = docs[0], docs[2]  # both 4 sections
    with pytest.raises(DocumentParseError, match="banner"):
        extract_sections(PACK / policy.pdf_file, contract)


def test_image_only_pdf_is_rejected(tmp_path):
    doc = load_manifest(PACK / "manifest.json").documents[0]
    pdf = pymupdf.open()
    for _ in doc.sections:
        pdf.new_page()
    path = tmp_path / "blank.pdf"
    pdf.save(path)
    with pytest.raises(DocumentParseError):
        extract_sections(path, doc)


def test_encrypted_pdf_is_rejected(tmp_path):
    doc = load_manifest(PACK / "manifest.json").documents[0]
    src = pymupdf.open(PACK / doc.pdf_file)
    path = tmp_path / "enc.pdf"
    src.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
    with pytest.raises(DocumentParseError):
        extract_sections(path, doc)


# ---- vector index -----------------------------------------------------------------------------
def unit(rows):
    v = np.asarray(rows, dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def test_index_round_trip_and_scores(tmp_path):
    vectors = unit([[1, 0, 0], [0, 1, 0], [1, 1, 0]])
    index = VectorIndex.build(vectors)
    sha = index.save(tmp_path / "i.faiss")
    loaded = VectorIndex.load(tmp_path / "i.faiss", expected_sha256=sha, expected_dimension=3)
    q = unit([[1, 0.2, 0]])[0]
    assert np.allclose(loaded.scores(q), vectors @ q, atol=1e-6)
    assert loaded.size == 3 and file_sha256(tmp_path / "i.faiss") == sha


def test_index_checksum_dimension_and_missing_file(tmp_path):
    index = VectorIndex.build(unit([[1, 0, 0], [0, 1, 0]]))
    sha = index.save(tmp_path / "i.faiss")
    with pytest.raises(VectorIndexError, match="missing"):
        VectorIndex.load(tmp_path / "nope.faiss", expected_sha256=sha, expected_dimension=3)
    with pytest.raises(VectorIndexError, match="checksum"):
        VectorIndex.load(tmp_path / "i.faiss", expected_sha256="0" * 64, expected_dimension=3)
    with pytest.raises(VectorIndexError, match="dimension"):
        VectorIndex.load(tmp_path / "i.faiss", expected_sha256=sha, expected_dimension=384)
    shutil.copy(tmp_path / "i.faiss", tmp_path / "c.faiss")
    (tmp_path / "c.faiss").write_bytes(b"corrupted")
    with pytest.raises(VectorIndexError):
        VectorIndex.load(tmp_path / "c.faiss", expected_sha256=file_sha256(tmp_path / "c.faiss"), expected_dimension=3)


def test_empty_index_rejected():
    with pytest.raises(VectorIndexError):
        VectorIndex.build(np.zeros((0, 3), dtype=np.float32))


def test_identical_vectors_write_identical_files(tmp_path):
    vectors = unit([[1, 2, 3], [3, 2, 1]])
    assert VectorIndex.build(vectors).save(tmp_path / "a.faiss") == VectorIndex.build(vectors).save(tmp_path / "b.faiss")
