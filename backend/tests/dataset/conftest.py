"""Fixtures for the synthetic dataset tests (T4).

Master data is read with the stdlib ``csv`` module and converted into the T2 models; this is
a test loader only. The production CSV import with row-level reporting is T8.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from models.domain import InventoryItem, LogisticsOption, Supplier, User
from persistence.database import Database
from persistence.repositories import Repositories
from services.knowledge_manifest import load_manifest

BACKEND = Path(__file__).resolve().parents[2]
DATA = BACKEND / "data"
CASES = DATA / "cases"
PACK = BACKEND / "knowledge_pack"
FIXTURES = BACKEND / "tests" / "fixtures" / "knowledge"
REGISTERED_AT = datetime(2026, 11, 1, tzinfo=timezone.utc)

INT_FIELDS = {"lead_time_days", "capacity_units", "unit_price_cents", "risk_rating", "stock_on_hand", "reorder_level",
              "demand_units", "cost_cents", "transit_days"}


def read_csv(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    out = []
    for row in rows:
        clean = {}
        for key, value in row.items():
            if key in INT_FIELDS:
                clean[key] = int(value)
            elif key == "active":
                clean[key] = value == "1"
            elif value == "":
                clean[key] = None
            else:
                clean[key] = value
        out.append(clean)
    return out


def load_master() -> dict:
    return {
        "users": [User(**r) for r in read_csv("users.csv")],
        "suppliers": [Supplier(**r) for r in read_csv("suppliers.csv")],
        "inventory_items": [InventoryItem(**r) for r in read_csv("inventory.csv")],
        "logistics_options": [LogisticsOption(**r) for r in read_csv("logistics_options.csv")],
    }


@pytest.fixture(scope="session")
def master() -> dict:
    return load_master()


@pytest.fixture(scope="session")
def pack_manifest():
    return load_manifest(PACK / "manifest.json")


@pytest.fixture(scope="session")
def fixture_manifest():
    return load_manifest(FIXTURES / "manifest.json")


@pytest.fixture(scope="session")
def expected() -> dict:
    return json.loads((CASES / "expected_outcomes.json").read_text(encoding="utf-8"))


@pytest.fixture()
def repos(tmp_path):
    db = Database.open(tmp_path / "app.db")
    yield Repositories.create(db)
    db.close()


def checksums(pack_dir: Path) -> dict[str, str]:
    return json.loads((pack_dir / "checksums.json").read_text(encoding="utf-8"))


@pytest.fixture()
def paths():
    return {"backend": BACKEND, "data": DATA, "cases": CASES, "pack": PACK, "fixtures": FIXTURES,
            "registered_at": REGISTERED_AT, "checksums": checksums}
