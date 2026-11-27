"""Administration and knowledge approval (docs/design/admin_and_expert.md), through the real app and database."""

from __future__ import annotations

import json
import shutil
import sqlite3

import pytest

from tests.support.api import make_api
from tests.support.graph import BACKEND, ScriptedLLM, proposals_payload

DRAFTS = BACKEND / "knowledge_drafts"
REASON = "Reviewed against the current procedure; dates checked."
SOP2 = "/knowledge/drafts/SOP-DISR-001/2"


@pytest.fixture()
def gov(tmp_path):
    drafts = tmp_path / "drafts"
    shutil.copytree(DRAFTS, drafts)
    llm = ScriptedLLM()
    api = make_api(tmp_path / "a", llm, env={"KNOWLEDGE_DRAFTS_DIR": str(drafts)})
    llm.default = proposals_payload(api.picker, "DEMO-001")
    api.drafts = drafts
    yield api
    api.close()


def sources(api):
    return {(s["doc_id"], s["version"]): s for s in api.get("/knowledge/sources", who="compliance").json()["sources"]}


# ---- knowledge approval ----------------------------------------------------------------------------------------------
def test_drafts_are_listed_previewed_and_not_evidence_until_approved(gov):
    drafts = gov.get("/knowledge/drafts", who="expert").json()
    (d,) = drafts
    assert (d["doc_id"], d["version"], d["status"], d["prepared_by"]) == ("SOP-DISR-001", 2, "awaiting_approval", "U-ADM-01")
    assert d["replaces"] == {"version": 1, "review_due_date": "2027-03-31"}
    preview = gov.get(f"{SOP2}/preview", who="expert").json()
    assert len(preview["sections"]) == 7 and all(s["text"] for s in preview["sections"])
    assert ("SOP-DISR-001", 2) not in sources(gov)  # a draft is not a registered source
    for who in ("admin", "compliance"):
        assert gov.get("/knowledge/drafts", who=who).status_code == 200
    for who in ("business", "manager"):
        assert gov.get("/knowledge/drafts", who=who).status_code == 403


def test_approve_rebuilds_the_index_and_supersedes_the_old_version(gov):
    repos = gov.repos
    old_build = repos.knowledge.get_active_index_build().index_build_id
    old_fp = repos.knowledge.knowledge_fingerprint()
    for who in ("business", "manager", "admin", "compliance"):
        assert gov.post(f"{SOP2}/approve", {"reason": REASON}, who=who).status_code == 403
    assert gov.post(f"{SOP2}/approve", {"reason": "short"}, who="expert").status_code == 422
    resp = gov.post(f"{SOP2}/approve", {"reason": REASON}, who="expert")
    assert resp.status_code == 200, resp.text
    decision = resp.json()
    assert decision["decision"] == "approve" and decision["actor_id"] == "U-EXP-01" and decision["index_build_id"]
    build = repos.knowledge.get_active_index_build()
    assert build.index_build_id == decision["index_build_id"] != old_build
    assert repos.knowledge.knowledge_fingerprint() != old_fp
    assert {"doc_id": "SOP-DISR-001", "version": 2} in [{"doc_id": v["doc_id"], "version": v["version"]} for v in build.source_versions]
    src = sources(gov)
    assert src[("SOP-DISR-001", 2)]["approval_status"] == "approved"
    assert src[("SOP-DISR-001", 1)]["validity"] == "superseded"
    assert gov.get("/knowledge/drafts", who="expert").json()[0]["status"] == "approved"
    assert gov.post(f"{SOP2}/approve", {"reason": REASON}, who="expert").status_code == 409  # one decision only
    # a new case retrieves from the new version, and the procedure's severity rule still applies
    run = gov.submit("DEMO-001", reference="GOV-001").json()
    detail = gov.get(f"/runs/{run['run_id']}").json()
    assert detail["status"] == "awaiting_approval"
    assert any(i["doc_id"] == "SOP-DISR-001" and i["version"] == 2 for i in detail["evidence"]["items"])
    # re-running ingestion (CLI path) keeps the decision
    gov.ingest()
    assert sources(gov)[("SOP-DISR-001", 2)]["approval_status"] == "approved"


def test_a_stale_source_review_can_search_again_after_approval(gov):
    snap = gov.submit("DEMO-006", reference="GOV-STALE").json()
    run_id = snap["run_id"]
    detail = gov.get(f"/runs/{run_id}").json()
    assert detail["pending_action"]["reason_code"] == "stale_source"
    assert detail["pending_action"]["allowed_actions"] == ["close", "escalate"]
    assert gov.post(f"{SOP2}/approve", {"reason": REASON}, who="expert").status_code == 200
    detail = gov.get(f"/runs/{run_id}").json()
    assert "retry_retrieval" in detail["pending_action"]["allowed_actions"]
    resumed = gov.post(f"/runs/{run_id}/manual-review", {"action": "retry_retrieval", "rationale": "The renewed SOP v2 is now approved."})
    assert resumed.status_code == 200 and resumed.json()["status"] == "awaiting_approval"


def test_four_eyes_reject_and_retire_rules(gov):
    m = json.loads((gov.drafts / "manifest.json").read_text(encoding="utf-8"))
    m["documents"][0]["prepared_by"] = "U-EXP-01"
    (gov.drafts / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    resp = gov.post(f"{SOP2}/approve", {"reason": REASON}, who="expert")
    assert resp.status_code == 403 and "four-eyes" in resp.json()["message"]
    # reject, then a later approval is refused
    assert gov.post(f"{SOP2}/reject", {"reason": "Not ready: the escalation section needs an update."}, who="expert").status_code == 200
    assert gov.get("/knowledge/drafts", who="expert").json()[0]["status"] == "rejected"
    m["documents"][0]["prepared_by"] = "U-ADM-01"
    (gov.drafts / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    assert gov.post(f"{SOP2}/approve", {"reason": REASON}, who="expert").status_code == 409
    # the only approved version of a document cannot be retired
    resp = gov.post("/knowledge/sources/SOP-DISR-001/1/retire", {"reason": "Superseded by the renewed version."}, who="expert")
    assert resp.status_code == 409 and "only approved version" in resp.json()["message"]


def test_retire_after_a_replacement_is_approved(gov):
    assert gov.post(f"{SOP2}/approve", {"reason": REASON}, who="expert").status_code == 200
    resp = gov.post("/knowledge/sources/SOP-DISR-001/1/retire", {"reason": "Replaced by the renewed version 2."}, who="expert")
    assert resp.status_code == 200, resp.text
    assert sources(gov)[("SOP-DISR-001", 1)]["approval_status"] == "retired"
    assert [d["decision"] for d in gov.get("/knowledge/decisions", who="compliance").json()] == ["retire", "approve"]


def test_a_failed_rebuild_applies_nothing(gov):
    (gov.drafts / "checksums.json").write_text(json.dumps({"SOP-DISR-001_v2.pdf": "0" * 64}), encoding="utf-8")
    before = gov.repos.knowledge.get_active_index_build().index_build_id
    resp = gov.post(f"{SOP2}/approve", {"reason": REASON}, who="expert")
    assert resp.status_code == 422 and resp.json()["error_code"] == "rebuild_failed"
    assert gov.repos.knowledge.get_active_index_build().index_build_id == before
    assert gov.get("/knowledge/decisions", who="expert").json() == []
    row = gov.repos.governance.document_row("SOP-DISR-001", 2)
    assert row is None or row["approval_status"] == "draft"


# ---- administration: users --------------------------------------------------------------------------------------------
def test_users_add_change_deactivate_with_reasons_and_events(gov):
    assert gov.get("/admin/users", who="manager").status_code == 403
    users = gov.get("/admin/users", who="admin").json()
    assert {"user_id": "U-MGR-02", "active": False} in [{k: u[k] for k in ("user_id", "active")} for u in users]
    created = gov.post("/admin/users", {"user_id": "U-BIZ-09", "display_name": "Demo Planner (synthetic)",
                                        "role": "business_user", "reason": "New planner joining the team."}, who="admin")
    assert created.status_code == 201
    assert gov.post("/admin/users", {"user_id": "U-BIZ-09", "display_name": "x", "role": "business_user",
                                     "reason": "Duplicate attempt for testing."}, who="admin").status_code == 409
    assert gov.get("/me", who="U-BIZ-09").status_code == 200
    changed = gov.client.patch("/admin/users/U-BIZ-09", headers=gov.as_("admin"),
                               json={"role": "supply_chain_manager", "reason": "Promoted to manager."})
    assert changed.status_code == 200 and changed.json()["role"] == "supply_chain_manager"
    off = gov.client.patch("/admin/users/U-BIZ-09", headers=gov.as_("admin"), json={"active": False, "reason": "Left the company."})
    assert off.status_code == 200 and gov.get("/me", who="U-BIZ-09").status_code == 401
    events = gov.get("/admin/events", who="compliance").json()
    assert [e["action"] for e in events[:3]] == ["user_updated", "user_updated", "user_created"]
    assert events[0]["before"]["active"] is True and events[0]["after"]["active"] is False


def test_self_protection_last_admin_and_last_manager(gov):
    resp = gov.client.patch("/admin/users/U-ADM-01", headers=gov.as_("admin"), json={"active": False, "reason": "Trying to lock myself out."})
    assert resp.status_code == 403
    # the database refuses to remove the last active administrator, whoever asks
    with pytest.raises(Exception, match="last active administrator"):
        gov.repos.governance.update_user("U-ADM-01", role=None, active=False, display_name=None, actor_id="U-ADM-01",
                                         reason="Direct repository attempt.", at=__import__("datetime").datetime.now())
    # the last active manager cannot be deactivated while a case awaits a decision
    assert gov.submit("DEMO-001", reference="GOV-MGR").status_code == 201
    resp = gov.client.patch("/admin/users/U-MGR-01", headers=gov.as_("admin"), json={"active": False, "reason": "Leaving the team."})
    assert resp.status_code == 409 and "await a Supply-Chain Manager" in resp.json()["message"]


def test_users_are_never_deleted(gov):
    conn = sqlite3.connect(gov.settings.app_db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="never deleted"):
            conn.execute("DELETE FROM users WHERE user_id = 'U-BIZ-01'")
    finally:
        conn.close()


# ---- administration: settings -----------------------------------------------------------------------------------------
def test_settings_validation_versions_and_new_runs_only(gov):
    paused = gov.submit("DEMO-001", reference="GOV-OLD").json()["run_id"]
    cur = gov.get("/admin/settings", who="admin").json()
    assert cur["values"]["max_scenario_attempts"] == 2 and cur["version"] is None
    assert set(cur["spec"]) == {"groq_model", "groq_reasoning_effort", "max_scenario_attempts", "max_manual_review_retries",
                                "groq_llm_time_budget_s"}
    bad = [({"groq_model": "some/other-model"}, "choose one of"), ({"max_scenario_attempts": 9}, "between 1 and 3"),
           ({"retrieval_min_similarity": 0.1}, "cannot be changed"), ({"max_scenario_attempts": 2}, "nothing changed")]
    for values, msg in bad:
        resp = gov.client.put("/admin/settings", headers=gov.as_("admin"), json={"values": values, "reason": REASON})
        assert resp.status_code == 422 and msg in resp.json()["message"], values
    assert gov.client.put("/admin/settings", headers=gov.as_("manager"),
                          json={"values": {"max_scenario_attempts": 1}, "reason": REASON}).status_code == 403
    ok = gov.client.put("/admin/settings", headers=gov.as_("admin"),
                        json={"values": {"max_scenario_attempts": 1, "groq_reasoning_effort": "medium"},
                              "reason": "Fewer redrafts to save tokens during the demo."})
    assert ok.status_code == 200 and ok.json()["version"] == 1
    new = gov.submit("DEMO-001", reference="GOV-NEW").json()["run_id"]
    new_run = gov.repos.runs.get_run(new)
    assert new_run.max_scenario_attempts == 1 and new_run.config["groq_reasoning_effort"] == "medium"
    assert gov.repos.runs.get_run(paused).max_scenario_attempts == 2  # a paused run keeps its limits
    history = gov.get("/admin/settings/history", who="admin").json()
    assert history[0]["version"] == 1 and history[0]["values"]["max_scenario_attempts"] == 1
    # saved settings are applied again after a restart
    gov.restart()
    assert gov.app.state.settings.max_scenario_attempts == 1


def test_governance_tables_are_append_only(gov):
    assert gov.post(f"{SOP2}/reject", {"reason": "Not ready for approval yet."}, who="expert").status_code == 200
    assert gov.client.put("/admin/settings", headers=gov.as_("admin"),  # creates a settings version and an admin event
                          json={"values": {"max_scenario_attempts": 1}, "reason": REASON}).status_code == 200
    conn = sqlite3.connect(gov.settings.app_db_path)
    try:
        for sql in ("UPDATE knowledge_approvals SET reason = 'changed reason here'", "DELETE FROM knowledge_approvals",
                    "DELETE FROM admin_events", "DELETE FROM runtime_settings"):
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                conn.execute(sql)
        with pytest.raises(sqlite3.IntegrityError, match="active domain expert"):
            conn.execute("INSERT INTO knowledge_approvals (doc_id, version, decision, actor_id, reason, decided_at) "
                         "VALUES ('SOP-DISR-001', 2, 'reject', 'U-ADM-01', 'an admin cannot decide', '2026-11-27')")
    finally:
        conn.close()
