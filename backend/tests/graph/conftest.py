from __future__ import annotations

import pytest

from tests.support.graph import ScriptedLLM, make_world, proposals_payload


@pytest.fixture()
def world_factory(tmp_path):
    worlds = []

    def _make(case_id: str | None = "DEMO-001", *, script=None, sub: str = "w", **kw):
        llm = ScriptedLLM(script)
        w = make_world(tmp_path / sub, llm, **kw)
        if case_id is not None and script is None:
            llm.default = proposals_payload(w.picker, case_id)
        worlds.append(w)
        return w

    yield _make
    for w in worlds:
        w.close()


@pytest.fixture()
def world(world_factory):
    return world_factory("DEMO-001")
