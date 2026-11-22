"""T1 stack verification: real libraries, no mocks.

Requires network access to the Hugging Face Hub on the first run (MiniLM download);
afterwards the model loads from the local cache. Run with:  pytest -m integration
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from config.settings import EMBEDDING_DIMENSION, EMBEDDING_MODEL_NAME

pytestmark = pytest.mark.integration

HELPER = Path(__file__).with_name("_resume_child.py")

DOCS = [
    "Expedited air freight may be used when a critical shortage threatens the required delivery date.",
    "Only suppliers on the approved supplier allowlist may receive purchase orders.",
    "On-hand inventory above the reorder level may be allocated to cover disrupted demand.",
    "Total spend for a disruption response must not exceed the approved spend limit.",
]


@pytest.fixture(scope="module")
def minilm():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBEDDING_MODEL_NAME, device="cpu")


@pytest.fixture(scope="module")
def doc_embeddings(minilm):
    return minilm.encode(DOCS, normalize_embeddings=True, convert_to_numpy=True)


# --- Sentence Transformers ----------------------------------------------------
def test_minilm_loads_and_produces_normalised_384d_embeddings(minilm, doc_embeddings):
    assert doc_embeddings.shape == (len(DOCS), EMBEDDING_DIMENSION)
    assert doc_embeddings.dtype == np.float32
    norms = np.linalg.norm(doc_embeddings, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5), norms
    # Distinct texts must not collapse to the same vector.
    assert not np.allclose(doc_embeddings[0], doc_embeddings[1])


# --- FAISS with the real embeddings -------------------------------------------
def test_faiss_inner_product_returns_expected_neighbours(minilm, doc_embeddings):
    import faiss

    index = faiss.IndexFlatIP(EMBEDDING_DIMENSION)
    index.add(doc_embeddings)
    queries = minilm.encode(
        ["ship urgently by airplane to meet the deadline", "is this vendor approved to receive orders"],
        normalize_embeddings=True,
        convert_to_numpy=True,
    )
    scores, ids = index.search(queries, 3)
    assert ids[0][0] == 0, (ids, scores)  # air-freight document
    assert ids[1][0] == 1, (ids, scores)  # allowlist document
    # Inner product on unit vectors equals cosine similarity.
    expected = queries @ doc_embeddings.T
    for row in range(len(queries)):
        for rank in range(3):
            assert scores[row][rank] == pytest.approx(expected[row][ids[row][rank]], abs=1e-5)


def test_faiss_index_round_trips_through_native_file_without_pickle(tmp_path, doc_embeddings):
    import faiss

    index = faiss.IndexFlatIP(EMBEDDING_DIMENSION)
    index.add(doc_embeddings)
    path = tmp_path / "index.faiss"
    faiss.write_index(index, str(path))
    loaded = faiss.read_index(str(path))
    assert loaded.ntotal == len(DOCS)
    s1, i1 = index.search(doc_embeddings[:1], 2)
    s2, i2 = loaded.search(doc_embeddings[:1], 2)
    assert (i1 == i2).all() and np.allclose(s1, s2)


# --- PyMuPDF ------------------------------------------------------------------
def test_pymupdf_writes_and_reads_text_pdf(tmp_path):
    import pymupdf

    path = tmp_path / "sample.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Section 4. Expedited air freight is permitted for critical items.")
    doc.save(path)
    doc.close()
    with pymupdf.open(path) as reopened:
        assert reopened.page_count == 1
        assert "Expedited air freight is permitted" in reopened[0].get_text()


# --- Groq client (offline construction only; no network call) -----------------
def test_chatgroq_builds_strict_json_schema_runnable_offline():
    from langchain_groq import ChatGroq

    llm = ChatGroq(
        model="openai/gpt-oss-120b",
        api_key="not-a-real-key",
        temperature=0,
        max_retries=0,
        timeout=30,
        cache=False,
    )
    assert llm.max_retries == 0
    assert llm.cache is False
    schema = {
        "title": "Probe",
        "type": "object",
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
        "additionalProperties": False,
    }
    runnable = llm.with_structured_output(schema, method="json_schema", strict=True, include_raw=True)
    assert runnable is not None


# --- LangGraph + SQLite checkpointer --------------------------------------------
def _load_helper():
    spec = importlib.util.spec_from_file_location("_resume_child", HELPER)
    module = importlib.util.module_from_spec(spec)
    # Must be registered before execution: LangGraph resolves the state TypedDict's
    # postponed annotations (from __future__ import annotations) via sys.modules.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_checkpointer_interrupt_resume_after_reopen_in_process(tmp_path):
    from langgraph.types import Command

    helper = _load_helper()
    db = tmp_path / "checkpoints.db"
    config = {"configurable": {"thread_id": "run-inproc"}}

    app, conn = helper.build(db)
    app.invoke({"history": []}, config)
    assert app.get_state(config).next == ("approval",)
    assert [i.value for i in app.get_state(config).interrupts] == [{"kind": "manager_approval", "attempt": 1}]
    conn.close()

    app2, conn2 = helper.build(db)  # new connection, saver and compiled graph
    try:
        assert app2.get_state(config).next == ("approval",)
        app2.invoke(Command(resume={"decision": "request_changes"}), config)
        assert app2.get_state(config).values["attempt"] == 2
        out = app2.invoke(Command(resume={"decision": "approve"}), config)
        assert out["history"] == ["generate", "approval", "generate", "approval", "report"]
        assert app2.get_state(config).next == ()
    finally:
        conn2.close()
    # Interrupted node re-executes from its first line on every resume:
    # 2 interrupts + 2 resumes => 4 pre-interrupt executions, 2 post-interrupt.
    assert helper.CALLS == {"approval_pre_interrupt": 4, "approval_post_interrupt": 2}


def _child(*args: str) -> dict:
    proc = subprocess.run(
        [sys.executable, str(HELPER), *args], capture_output=True, text=True, timeout=120
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_checkpointer_resumes_in_a_fresh_process(tmp_path):
    db = str(tmp_path / "checkpoints.db")
    started = _child(db, "start", "run-proc")
    assert started["next"] == ["approval"]
    assert started["interrupts"] == [{"kind": "manager_approval", "attempt": 1}]

    inspected = _child(db, "inspect", "run-proc")  # a third process sees the same pause
    assert inspected["next"] == ["approval"]

    finished = _child(db, "resume", "run-proc", "approve")
    assert finished["next"] == []
    assert finished["values"]["history"] == ["generate", "approval", "report"]
    # In the resuming process the interrupted node ran once from the top, then completed.
    assert finished["calls"] == {"approval_pre_interrupt": 1, "approval_post_interrupt": 1}


# --- Forbidden / removed dependencies ---------------------------------------------
@pytest.mark.parametrize("module", ["langchain_community", "langchain_openai", "xgboost", "langchain_huggingface"])
def test_removed_packages_are_not_installed(module):
    assert importlib.util.find_spec(module) is None
