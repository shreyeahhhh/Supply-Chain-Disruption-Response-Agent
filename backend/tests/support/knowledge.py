"""Shared helpers for knowledge tests: master-data loader, deterministic fake embedder,
and utilities for building modified copies of the knowledge pack in temporary directories."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
from pathlib import Path

import numpy as np

from config.settings import EMBEDDING_DIMENSION
from models.domain import InventoryItem, LogisticsOption, Supplier, User

BACKEND = Path(__file__).resolve().parents[2]
PACK = BACKEND / "knowledge_pack"
FIXTURES = BACKEND / "tests" / "fixtures" / "knowledge"
DATA = BACKEND / "data"
_INT = {"lead_time_days", "capacity_units", "unit_price_cents", "risk_rating", "stock_on_hand", "reorder_level",
        "demand_units", "cost_cents", "transit_days"}


def _rows(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8", newline="") as handle:
        out = []
        for row in csv.DictReader(handle):
            out.append({k: (int(v) if k in _INT else (v == "1" if k == "active" else (v or None)))
                        for k, v in row.items()})
        return out


def load_master() -> dict:
    return {
        "users": [User(**r) for r in _rows("users.csv")],
        "suppliers": [Supplier(**r) for r in _rows("suppliers.csv")],
        "inventory_items": [InventoryItem(**r) for r in _rows("inventory.csv")],
        "logistics_options": [LogisticsOption(**r) for r in _rows("logistics_options.csv")],
    }


class FakeEmbedder:
    """Deterministic bag-of-words hashing embedder (no model download) for unit tests.

    Shared words produce higher cosine scores, which is enough to exercise ranking, filtering
    and persistence logic. Retrieval *quality* is measured only with the real model (integration).
    """

    model_name = "sentence-transformers/all-MiniLM-L6-v2"  # must match the build record
    dimension = EMBEDDING_DIMENSION

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls = 0

    def encode(self, texts: list[str]) -> np.ndarray:
        self.calls += 1
        if self.fail:
            from services.errors import EmbeddingError

            raise EmbeddingError("simulated embedding failure")
        out = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for i, text in enumerate(texts):
            for word in re.findall(r"[a-z0-9]+", text.lower()):
                if len(word) > 2:
                    bucket = int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dimension
                    out[i, bucket] += 1.0
            out[i, 0] += 0.01  # never all-zero
            out[i] /= np.linalg.norm(out[i])
        return out


def copy_pack(src: Path, dst: Path) -> Path:
    shutil.copytree(src, dst)
    return dst / "manifest.json"


def edit_manifest(manifest_path: Path, edit) -> None:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    edit(data)
    manifest_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
