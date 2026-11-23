from __future__ import annotations

from fastapi.middleware.cors import CORSMiddleware

from models.domain import User

ADMIN = {"X-User-Id": "U-ADM-01"}


def admin_client(client):
    """/ready is administrator-only since T10 (plan §11.2): seed the administrator, then call with its id."""
    client.app.state.repos.reference.add_master_data(
        users=[User(user_id="U-ADM-01", display_name="Demo Administrator (synthetic)", role="administrator")])
    return client

SENTINEL_KEY = "gsk_TEST_SENTINEL_DO_NOT_LEAK_1234567890"


def test_health_is_ok(client_factory):
    resp = client_factory().get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok" and "timestamp" in body


def test_ready_reports_components_and_is_not_ready_without_key(client_factory):
    body = admin_client(client_factory()).get("/ready", headers=ADMIN).json()
    comps = body["components"]
    assert comps["database"]["status"] == "ok"
    assert comps["database"]["journal_mode"] == "wal"
    assert comps["checkpointer"]["status"] == "ok"
    assert comps["groq_api_key"]["status"] == "missing"
    assert comps["embedding_model"]["status"] == "configured"
    assert comps["vector_index"]["status"] == "missing"  # no index has been ingested in this temp storage
    assert body["ready"] is False


def test_ready_with_key_is_ready_and_never_leaks_it(client_factory):
    resp = admin_client(client_factory(GROQ_API_KEY=SENTINEL_KEY)).get("/ready", headers=ADMIN)
    assert resp.status_code == 200
    assert resp.json()["ready"] is True
    assert SENTINEL_KEY not in resp.text


def test_storage_files_created_under_configured_dir(client_factory, tmp_path):
    client_factory().get("/health")
    assert (tmp_path / "storage" / "app.db").exists()
    assert (tmp_path / "storage" / "checkpoints.db").exists()


def test_cors_never_uses_wildcard_with_credentials(client_factory):
    app = client_factory().app
    middleware = next(m for m in app.user_middleware if m.cls is CORSMiddleware)
    assert middleware.kwargs["allow_credentials"] is True
    assert "*" not in middleware.kwargs["allow_origins"]


def test_ready_requires_an_administrator(client_factory):
    client = admin_client(client_factory())
    assert client.get("/ready").status_code == 401
    client.app.state.repos.reference.add_master_data(
        users=[User(user_id="U-BIZ-01", display_name="Demo Business User (synthetic)", role="business_user")])
    assert client.get("/ready", headers={"X-User-Id": "U-BIZ-01"}).status_code == 403


def test_only_t1_routes_are_registered(client_factory):
    # FastAPI 0.165 exposes included routers as router objects, so read the OpenAPI paths.
    paths = set(client_factory().app.openapi()["paths"])
    assert {"/health", "/ready"} <= paths
    assert not ({"/resolve", "/approve/{thread_id}", "/feedback"} & paths)
