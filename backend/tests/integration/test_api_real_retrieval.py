"""T10 integration: the HTTP API with the real MiniLM embedder and FAISS index (scripted LLM, no network)."""

from __future__ import annotations

import pytest

from services.embedding_service import SentenceTransformerEmbedder
from tests.support.api import make_api
from tests.support.graph import RATIONALE, ScriptedLLM, proposals_payload

pytestmark = pytest.mark.integration
AIR_Q = "When may expedited air freight be used during a supply disruption?"


@pytest.fixture(scope="module")
def embedder():
    return SentenceTransformerEmbedder()


@pytest.fixture()
def api(tmp_path, embedder):
    llm = ScriptedLLM()
    a = make_api(tmp_path, llm, embedder=embedder)
    yield a
    a.close()


def test_demo_001_end_to_end_over_http_with_real_retrieval(api):
    api.llm.default = proposals_payload(api.picker, "DEMO-001")
    sub = api.submit("DEMO-001").json()
    assert sub["status"] == "awaiting_approval"
    done = api.post(f"/runs/{sub['run_id']}/decision", {"decision": "approve", "rationale": RATIONALE,
                                                        "scenario_id": sub["pending_action"]["feasible_scenario_ids"][0]})
    assert done.json()["status"] == "completed"
    assert api.get(f"/runs/{sub['run_id']}/report").status_code == 200


def test_document_qa_with_real_retrieval(api):
    def cite_sop_air(schema, _messages):
        ids = schema["$defs"]["statement"]["properties"]["citations"]["items"]["enum"]
        chosen = [i for i in ids if ":SOP-DISR-001:" in i and ":s5:" in i] or ids[:1]
        return {"assessment": "answered", "statements": [{"text": "Expedited air freight is for high or critical "
                                                                  "severity disruptions.", "citations": chosen}]}

    def not_answered(schema, _messages):
        return {"assessment": "not_answered", "statements": []}

    api.llm.script = [cite_sop_air, not_answered]
    body = api.post("/knowledge/ask", {"question": AIR_Q, "as_of": "2026-12-01"}, who="business").json()
    assert body["status"] == "Evidenced"
    assert any(c["doc_id"] == "SOP-DISR-001" and c["section_id"] == "s5" for c in body["citations"])
    stale = api.post("/knowledge/ask", {"question": AIR_Q, "as_of": "2027-04-05"}, who="business").json()
    assert stale["status"] == "Not Evidenced" and stale["answer"] is None
    assert all(c["doc_id"] != "SOP-DISR-001" for c in stale["citations"])  # the stale SOP is never cited
    assert any(s["doc_id"] == "SOP-DISR-001" for s in stale["excluded_sources"])
