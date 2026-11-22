from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from config.settings import load_settings


@pytest.fixture()
def make_settings(tmp_path):
    def _make(**env):
        base = {"SUPPLY_CHAIN_STORAGE_DIR": str(tmp_path / "storage")}
        base.update(env)
        return load_settings(base)

    return _make


@pytest.fixture()
def client_factory(make_settings):
    clients = []

    def _client(**env):
        from main import create_app

        client = TestClient(create_app(make_settings(**env)))
        client.__enter__()  # run lifespan
        clients.append(client)
        return client

    yield _client
    for client in clients:
        client.__exit__(None, None, None)
