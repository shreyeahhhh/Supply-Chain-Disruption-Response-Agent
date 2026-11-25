"""POST /cases duplicate protection: a clear 409 that names the run holding the case reference."""

from __future__ import annotations


def test_duplicate_submission_returns_409_with_the_existing_run(api):
    first = api.submit("DEMO-001")
    assert first.status_code == 201, first.text
    run_id = first.json()["run_id"]
    runs_before = len(api.get("/runs?limit=200").json())

    dup = api.submit("DEMO-001")
    assert dup.status_code == 409
    body = dup.json()
    assert body["error_code"] == "duplicate_case_reference"
    assert body["run_id"] == run_id
    assert body["details"] == [{"code": "DUPLICATE_CASE_REFERENCE", "field": "case_id",
                                "existing_status": "awaiting_approval"}]
    assert "DEMO-001" in body["message"] and "new case reference" in body["message"]
    assert len(api.get("/runs?limit=200").json()) == runs_before  # no run was created


def test_another_reference_with_the_same_data_is_accepted(api):
    assert api.submit("DEMO-001").status_code == 201
    other = api.submit("DEMO-001", reference="DEMO-001-B")
    assert other.status_code == 201 and other.json()["case_id"] == "DEMO-001-B"


def test_duplicate_check_runs_after_authorisation(api):
    assert api.submit("DEMO-001").status_code == 201
    assert api.submit("DEMO-001", who="compliance").status_code == 403  # forbidden before any duplicate check
