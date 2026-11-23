"""Frontend additions A1 (/me) and A2 (/identities): read-only demo identification, not authentication."""

from __future__ import annotations

import pytest

from config.settings import load_settings
from tests.support.api import USERS
from tests.support.graph import SENTINEL_KEY


@pytest.mark.parametrize("who, role", [("business", "business_user"), ("manager", "supply_chain_manager"),
                                       ("expert", "domain_expert"), ("admin", "administrator"),
                                       ("compliance", "compliance_reviewer")])
def test_me_returns_the_validated_user(api, who, role):
    resp = api.get("/me", who=who)
    assert resp.status_code == 200
    assert resp.json() == {"user_id": USERS[who], "display_name": resp.json()["display_name"], "role": role,
                           "active": True}


@pytest.mark.parametrize("headers", [{}, {"X-User-Id": "U-NOBODY"}, {"X-User-Id": "U-MGR-02"}, {"X-User-Id": "a b"}])
def test_me_rejects_invalid_identities(api, headers):
    assert api.client.get("/me", headers=headers).status_code == 401


def test_identities_lists_active_users_only_with_minimal_fields(api):
    resp = api.client.get("/identities")  # no identity required: the login screen has none yet
    assert resp.status_code == 200
    body = resp.json()
    assert "not authentication" in body["notice"]
    ids = {i["user_id"] for i in body["identities"]}
    assert ids == {"U-MGR-01", "U-EXP-01", "U-BIZ-01", "U-ADM-01", "U-CMP-01"}  # U-MGR-02 is inactive
    assert all(set(i) == {"user_id", "display_name", "role"} for i in body["identities"])
    assert SENTINEL_KEY not in resp.text


def test_identities_can_be_disabled(api_factory):
    api = api_factory(None, env={"DEMO_IDENTITY_DIRECTORY": "false"})
    resp = api.client.get("/identities")
    assert resp.status_code == 404 and resp.json()["error_code"] == "not_found"
    assert api.get("/me", who="manager").status_code == 200  # /me still works for typed-in ids


def test_setting_defaults_and_parsing():
    assert load_settings({}, load_env_file=False).demo_identity_directory is True
    assert load_settings({"DEMO_IDENTITY_DIRECTORY": "false"}, load_env_file=False).demo_identity_directory is False
