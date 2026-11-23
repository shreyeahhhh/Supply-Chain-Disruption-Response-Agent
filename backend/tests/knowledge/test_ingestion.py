from __future__ import annotations

import json

import pytest

from services.errors import IngestionError
from tests.support.knowledge import FIXTURES, PACK, copy_pack, edit_manifest


def test_production_pack_is_indexed_and_persisted(env):
    report = env.ingest()
    assert report.activated and report.index_build_id.startswith("IB-")
    assert sorted(report.documents_indexed) == ["CTR-AURORA-2026 v2", "POL-SUPPLIER-003 v3", "SOP-DISR-001 v1"]
    assert report.documents_excluded == {}
    assert report.chunk_count == 15 and report.index_path.exists()
    build = env.repos.knowledge.get_active_index_build()
    assert build.index_build_id == report.index_build_id
    assert (build.embedding_model, build.embedding_dim, build.normalized) == (env.embedder.model_name, 384, True)
    assert (build.chunk_size, build.chunk_overlap) == (700, 80)
    assert {(v["doc_id"], v["version"]) for v in build.source_versions} == {
        ("CTR-AURORA-2026", 2), ("SOP-DISR-001", 1), ("POL-SUPPLIER-003", 3)}
    chunk = env.repos.knowledge.get_chunk_by_vector_row(build.index_build_id, 0)
    assert chunk.chunk_id == f"{build.index_build_id}:CTR-AURORA-2026:v2:s1:c0"
    assert (chunk.doc_id, chunk.version, chunk.section_id, chunk.page) == ("CTR-AURORA-2026", 2, "s1", 1)
    assert chunk.text == chunk.text.strip() and chunk.char_end - chunk.char_start == len(chunk.text)


def test_every_chunk_is_bounded_and_tagged_from_manifest_only(env):
    report = env.ingest()
    assert max(report.chunk_lengths) <= 700
    build = report.index_build_id
    chunks = [env.repos.knowledge.get_chunk_by_vector_row(build, r) for r in range(report.chunk_count)]
    tags = env.repos.knowledge.get_chunk_tags([c.chunk_id for c in chunks])
    tagged = {(c.doc_id, c.section_id): [t["tag"] for t in tags[c.chunk_id]] for c in chunks if tags[c.chunk_id]}
    assert tagged == {
        ("CTR-AURORA-2026", "s3"): ["alternate_supplier_sourcing"],
        ("SOP-DISR-001", "s3"): ["use_on_hand_inventory"],
        ("SOP-DISR-001", "s4"): ["standard_freight"],
        ("SOP-DISR-001", "s5"): ["expedited_air_freight"],
        ("POL-SUPPLIER-003", "s2"): ["supplier_allowlist_policy"],
        ("POL-SUPPLIER-003", "s3"): ["spend_approval_policy"],
    }


def test_test_only_pack_is_refused_for_the_approved_index(env, fixture_manifest_path):
    with pytest.raises(IngestionError, match="test-only"):
        env.ingest(PACK / "manifest.json", fixture_manifest_path)
    assert env.repos.knowledge.get_active_index_build() is None


def test_combined_test_index_excludes_draft_and_superseded(env, fixture_manifest_path):
    report = env.ingest(PACK / "manifest.json", fixture_manifest_path, allow_test_only=True)
    assert report.documents_excluded == {"SOP-DISR-002 v1": "unapproved", "POL-SUPPLIER-003 v2": "superseded"}
    assert "CTR-DUNMORE-2025 v1" in report.documents_indexed  # approved; staleness is judged at retrieval time
    assert "NOTICE-INJ-001 v1" in report.documents_indexed
    registered = {(s.doc_id, s.version) for s in env.repos.knowledge.list_policy_sources()}
    assert ("SOP-DISR-002", 1) in registered and ("POL-SUPPLIER-003", 2) in registered  # registered, not indexed


def test_rebuild_is_deterministic_and_idempotent(env):
    first = env.ingest()
    second = env.ingest()
    assert first.index_build_id == second.index_build_id
    assert first.index_file_sha256 == second.index_file_sha256
    assert env.repos.knowledge.get_active_index_build().index_build_id == first.index_build_id


def test_changed_chunking_creates_a_new_build_without_collisions(env, tmp_path):
    first = env.ingest()
    from config.settings import load_settings

    env.settings = load_settings({"SUPPLY_CHAIN_STORAGE_DIR": str(env.settings.storage_dir), "CHUNK_SIZE": "500",
                                  "CHUNK_OVERLAP": "50"})
    second = env.ingest()
    assert second.index_build_id != first.index_build_id
    assert env.repos.knowledge.get_active_index_build().index_build_id == second.index_build_id
    assert max(second.chunk_lengths) <= 500


def test_tampered_pdf_is_rejected(env, tmp_path):
    manifest = copy_pack(PACK, tmp_path / "pack")
    pdf = tmp_path / "pack" / "SOP-DISR-001_v1.pdf"
    pdf.write_bytes(pdf.read_bytes() + b"\n% tampered")
    with pytest.raises(IngestionError, match="checksum"):
        env.ingest(manifest)


def test_pdf_text_must_match_approved_source(env, tmp_path):
    manifest = copy_pack(PACK, tmp_path / "pack")
    source = tmp_path / "pack" / "source" / "POL-SUPPLIER-003_v3.md"
    source.write_text(source.read_text(encoding="utf-8").replace("quality audit", "price review"), encoding="utf-8")
    with pytest.raises(IngestionError, match="differs from approved source"):
        env.ingest(manifest)


def test_unknown_approver_is_rejected(tmp_path, env):
    manifest = copy_pack(PACK, tmp_path / "pack")
    edit_manifest(manifest, lambda d: d["documents"][0].update(approved_by="U-BIZ-01"))
    with pytest.raises(IngestionError, match="not a domain expert"):
        env.ingest(manifest)


def test_missing_checksums_rejected(env, tmp_path):
    manifest = copy_pack(PACK, tmp_path / "pack")
    (tmp_path / "pack" / "checksums.json").unlink()
    with pytest.raises(IngestionError, match="checksums.json"):
        env.ingest(manifest)


def test_latest_approved_version_without_source_is_rejected(env, tmp_path):
    env.ingest()
    from datetime import datetime, timezone

    newer = env.repos.knowledge.get_policy_source("POL-SUPPLIER-003", 3).model_copy(
        update={"version": 4, "registered_at": datetime(2026, 11, 21, tzinfo=timezone.utc)})
    env.repos.knowledge.register_document(newer)
    with pytest.raises(IngestionError, match="no source"):
        env.ingest()


def test_fixture_manifest_never_enters_production_index_through_service_defaults(env):
    env.ingest()
    build = env.repos.knowledge.get_active_index_build()
    doc_ids = {v["doc_id"] for v in build.source_versions}
    assert doc_ids.isdisjoint({"CTR-DUNMORE-2025", "NOTICE-INJ-001", "SOP-DISR-002"})
    assert json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))["test_only"] is True
