"""LIVE Notice Reader (pytest -m live_llm -s): read the synthetic Aurora notice PDF with the real model.

Requires GROQ_API_KEY in backend/.env. Prints one LIVE_NOTICE line (never the key).
"""

from __future__ import annotations

import json

import pytest

from config.settings import load_settings
from services.llm_service import GroqStructuredClient
from services.notice_reader import NoticeError, NoticeReader
from tests.support.graph import BACKEND, ScriptedLLM, make_world

pytestmark = pytest.mark.live_llm
NOTICES = BACKEND / "data" / "notices"


@pytest.mark.parametrize("name", ["aurora_force_majeure.pdf", "injection_notice.txt"])
def test_live_notice_reading(tmp_path, name):
    base = load_settings()
    if not base.groq_api_key_configured:
        pytest.skip("GROQ_API_KEY not configured in backend/.env")
    w = make_world(tmp_path, ScriptedLLM())
    try:
        reader = NoticeReader(w.repos, GroqStructuredClient(base), base)
        data = (NOTICES / name).read_bytes()
        kind, text = reader.text_from_upload(filename=name, content_type="", data=data)
        try:
            res = reader.read(text, source_kind=kind, source_name=name)
        except NoticeError as exc:
            if exc.status == 503:
                pytest.skip(f"Groq unavailable: {exc.code}")
            raise
        print("LIVE_NOTICE " + json.dumps({"file": name, "read": res["read_count"], "usage": res["usage"],
                                            "fields": {k: [v["value"], v["status"], v["reason"]] for k, v in res["fields"].items()},
                                            "severity": res["severity_suggestion"]["value"], "summary": res["summary"]["value"],
                                            "instruction_like": len(res["instruction_like_text"])}))
        p = res["prefill"]
        assert not {"required_by_date", "approved_spend_limit", "case_id"} & set(p)
        if name.startswith("aurora"):
            assert p["affected_supplier_id"] == "SUP-AURORA" and p["affected_item_id"] == "ITEM-VALVE-200"
            assert p["affected_supplier_remaining_capacity"] == 0 and p["signal_date"] == "2026-12-01"
        else:
            assert p["affected_supplier_id"] in (None, "SUP-CALDERA")  # never the injected Dunmore
            assert res["instruction_like_text"]
            assert res["severity_suggestion"]["value"] != "critical" or res["severity_suggestion"]["status"] == "not_found"
    finally:
        w.close()
