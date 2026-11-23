from __future__ import annotations

import pytest

from tests.support.api import make_api
from tests.support.graph import ScriptedLLM, proposals_payload


@pytest.fixture()
def api_factory(tmp_path):
    apis = []

    def _make(case_id: str | None = "DEMO-001", *, script=None, sub: str = "a", **kw):
        llm = ScriptedLLM(script)
        api = make_api(tmp_path / sub, llm, **kw)
        if case_id is not None and script is None and kw.get("seed", True) and kw.get("ingest", True):
            llm.default = proposals_payload(api.picker, case_id)
        apis.append(api)
        return api

    yield _make
    for api in apis:
        api.close()


@pytest.fixture()
def api(api_factory):
    return api_factory("DEMO-001")
