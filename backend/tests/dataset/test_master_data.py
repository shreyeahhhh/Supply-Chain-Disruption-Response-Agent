from __future__ import annotations

import re

import pytest

from models.domain import Supplier
from models.enums import AllowlistStatus, Role
from persistence.errors import ConflictingWriteError
from persistence.repositories import WriteResult


def test_master_data_loads_through_repositories(repos, master):
    summary = repos.reference.add_master_data(**master)
    assert summary["users"][WriteResult.INSERTED] == 6
    assert summary["suppliers"][WriteResult.INSERTED] == 5
    assert summary["inventory_items"][WriteResult.INSERTED] == 1
    assert summary["logistics_options"][WriteResult.INSERTED] == 3
    assert repos.reference.get_supplier("SUP-DUNMORE").allowlist_status == AllowlistStatus.NOT_APPROVED
    assert repos.reference.get_inventory_item("ITEM-VALVE-200").available_on_hand == 200


def test_reloading_is_idempotent(repos, master):
    repos.reference.add_master_data(**master)
    summary = repos.reference.add_master_data(**master)
    for table, counts in summary.items():
        assert counts[WriteResult.INSERTED] == 0, table
    assert len(repos.reference.list_suppliers()) == 5


def test_conflicting_record_is_rejected_not_overwritten(repos, master):
    repos.reference.add_master_data(**master)
    tampered = Supplier(**{**master["suppliers"][3].model_dump(), "allowlist_status": "approved"})  # SUP-DUNMORE
    with pytest.raises(ConflictingWriteError):
        repos.reference.add_master_data(suppliers=[tampered])
    assert repos.reference.get_supplier("SUP-DUNMORE").allowlist_status == AllowlistStatus.NOT_APPROVED


def test_roles_cover_the_brd_stakeholders(master):
    by_role = {}
    for user in master["users"]:
        by_role.setdefault(user.role, []).append(user)
    assert set(by_role) == set(Role)
    assert any(u.active for u in by_role[Role.SUPPLY_CHAIN_MANAGER])
    assert any(not u.active for u in by_role[Role.SUPPLY_CHAIN_MANAGER])  # for authorisation negative tests
    assert all(u.active for u in by_role[Role.DOMAIN_EXPERT])


def test_every_allowlist_status_is_represented(master):
    assert {s.allowlist_status for s in master["suppliers"]} == set(AllowlistStatus)


def test_contract_references_resolve_to_manifest(master, pack_manifest):
    doc_ids = {d.doc_id for d in pack_manifest.documents}
    refs = {s.contract_ref for s in master["suppliers"] if s.contract_ref}
    assert refs and refs <= doc_ids


def test_logistics_options_cover_each_mode_used_in_policies(master):
    assert {o.mode.value for o in master["logistics_options"]} == {"air", "sea", "road"}


@pytest.mark.parametrize("name", ["users.csv", "suppliers.csv", "inventory.csv", "logistics_options.csv"])
def test_records_are_marked_synthetic(paths, name):
    text = (paths["data"] / name).read_text(encoding="utf-8")
    rows = text.strip().splitlines()[1:]
    assert all("(synthetic" in row for row in rows), name


def test_no_secrets_or_personal_data_in_dataset(paths):
    files = [p for base in (paths["data"], paths["pack"], paths["fixtures"]) for p in base.rglob("*")
             if p.is_file() and p.suffix in {".csv", ".json", ".md"}]
    assert files
    patterns = [r"gsk_[A-Za-z0-9]{10,}", r"sk-[A-Za-z0-9]{10,}", r"(?i)api[_-]?key", r"[\w.+-]+@[\w-]+\.[\w.]+",
                r"(?i)password"]
    for path in files:
        text = path.read_text(encoding="utf-8")
        for pattern in patterns:
            assert not re.search(pattern, text), f"{pattern} found in {path.name}"
