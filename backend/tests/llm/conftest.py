"""Scripted fake Groq client and evidence fixtures for T7 unit tests (no network)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from types import SimpleNamespace

import httpx
import groq
import pytest

from config.settings import load_settings
from models.enums import EvidenceAssessmentStatus
from services.ingestion_service import KnowledgeSource, sources_fingerprint
from services.knowledge_manifest import KnowledgeCatalog, classify_document, load_manifest
from services.retrieval_service import Hit, QueryResult, RetrievalOutcome, RetrievalQuery
from tests.support.knowledge import PACK

SENTINEL_KEY = "gsk_TEST_SENTINEL_DO_NOT_LEAK_0000000000000000000000"
REQ = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
QUERY_TARGETS = {"Q-ALT": ("CTR-AURORA-2026", "s3"), "Q-AIR": ("SOP-DISR-001", "s5"), "Q-STD": ("SOP-DISR-001", "s4"),
                 "Q-INV": ("SOP-DISR-001", "s3"), "Q-ALLOW": ("POL-SUPPLIER-003", "s2"),
                 "Q-SPEND": ("POL-SUPPLIER-003", "s3")}


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


def headers(**extra) -> dict:
    base = {"x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": "7000",
            "x-ratelimit-reset-tokens": "7.5s", "x-ratelimit-limit-requests": "1000",
            "x-ratelimit-remaining-requests": "999", "x-ratelimit-reset-requests": "1m26.4s",
            "authorization": "Bearer should-never-be-kept", "content-type": "application/json"}
    base.update(extra)
    return base


def ok(payload, *, prompt=3500, completion=1200, model="openai/gpt-oss-120b", hdrs=None, raw_content=None):
    content = raw_content if raw_content is not None else json.dumps(payload)
    completion_obj = SimpleNamespace(
        model=model, choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion))
    return SimpleNamespace(headers=hdrs if hdrs is not None else headers(), parse=lambda: completion_obj)


def rate_limited(**hdrs):
    return groq.RateLimitError("Rate limit reached", response=httpx.Response(429, headers=hdrs, request=REQ), body=None)


def status_error(cls, code, message="error"):
    return cls(message, response=httpx.Response(code, request=REQ), body=None)


class FakeGroq:
    def __init__(self, script):
        self.script = list(script)
        self.calls: list[dict] = []
        outer = self

        class _Raw:
            def create(self, **kwargs):
                outer.calls.append(kwargs)
                if not outer.script:
                    raise AssertionError("unexpected extra Groq call")
                item = outer.script.pop(0)
                if isinstance(item, BaseException):
                    raise item
                return item

        self.chat = SimpleNamespace(completions=SimpleNamespace(with_raw_response=_Raw()))


@pytest.fixture()
def settings(tmp_path):
    return load_settings({"SUPPLY_CHAIN_STORAGE_DIR": str(tmp_path), "GROQ_API_KEY": SENTINEL_KEY})


@pytest.fixture()
def clock():
    return Clock()


def outcome_for(as_of: date = date(2026, 12, 1), *, overall=EvidenceAssessmentStatus.EVIDENCED, extra_text=None):
    """Retrieval outcome whose rank-1 hit per query is the golden section (manifest tags/conditions/validity)."""
    manifest = load_manifest(PACK / "manifest.json")
    catalog = KnowledgeCatalog([manifest], sources_fingerprint([KnowledgeSource(PACK / "manifest.json")]))
    docs = {d.doc_id: d for d in manifest.documents}
    results = []
    for qid, (doc_id, section_id) in QUERY_TARGETS.items():
        doc = docs[doc_id]
        section = next(s for s in doc.sections if s.section_id == section_id)
        status = classify_document(doc, manifest.documents, as_of).value
        text = f"Text of {doc_id} {section_id}." + (f" {extra_text}" if extra_text and qid == "Q-STD" else "")
        hit = Hit(rank=1, chunk_id=f"IB-test:{doc_id}:v{doc.version}:{section_id}:c0", vector_row=0, score=0.7,
                  doc_id=doc_id, doc_name=doc.title, version=doc.version, doc_type=doc.doc_type,
                  page=int(section_id[1:]), section_id=section_id,
                  tags=[{"tag": t.tag.value, "scope_supplier_ids": list(t.scope_supplier_ids) if t.scope_supplier_ids else None,
                         "scope_modes": [m.value for m in t.scope_modes] if t.scope_modes else None} for t in section.tags],
                  conditions=catalog.tag_conditions(doc_id, doc.version, section_id), status=status, text=text)
        query = RetrievalQuery(qid, doc.doc_type, None, qid)
        results.append(QueryResult(query, [hit], EvidenceAssessmentStatus.EVIDENCED, "{}"))
    return RetrievalOutcome(run_id="1b4e28ba-2fa1-41d2-883f-0016d3cca427", retrieval_round=1, index_build_id="IB-test",
                            results=results, overall=overall,
                            usable_chunk_ids=[r.hits[0].chunk_id for r in results if r.hits[0].status == "usable"])


CHUNK = {q: f"IB-test:{d}:v{2 if d == 'CTR-AURORA-2026' else 1 if d == 'SOP-DISR-001' else 3}:{s}:c0"
         for q, (d, s) in QUERY_TARGETS.items()}


def scenario(key, actions, u=200, **extra):
    return {"proposal_key": key, "title": f"Scenario {key}", "use_on_hand_units": u,
            "on_hand_evidence_refs": [CHUNK["Q-INV"]] if u else [],
            "actions": [{"supplier_id": s, "item_id": "ITEM-VALVE-200", "quantity": q, "logistics_option_id": o,
                         "evidence_refs": [CHUNK["Q-ALT"], CHUNK["Q-AIR"] if o == "LOG-AIR-01" else CHUNK["Q-STD"]]}
                        for s, q, o in actions],
            "assumptions": [{"text": "Road capacity is available.", "evidence_refs": []}],
            "trade_offs": [{"text": "Air is faster but costs more.", "evidence_refs": [CHUNK["Q-AIR"]]}],
            "risk_narrative": "Moderate supplier concentration.", **extra}


G1 = scenario("G1", [("SUP-BRIGHTON", 600, "LOG-ROAD-01"), ("SUP-CALDERA", 200, "LOG-ROAD-01")])
G2 = scenario("G2", [("SUP-BRIGHTON", 600, "LOG-AIR-01"), ("SUP-CALDERA", 200, "LOG-AIR-01")])


@dataclass
class Payloads:
    valid = {"scenarios": [G1, G2]}
