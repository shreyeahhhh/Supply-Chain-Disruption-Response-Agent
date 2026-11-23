"""Users, suppliers, inventory items and logistics options (BRD §9 master data)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from models.domain import InventoryItem, LogisticsOption, Supplier, User, from_db_row, to_db_row
from persistence.repositories._base import BaseRepository, WriteResult


class ReferenceRepository(BaseRepository):
    # ---- reads ------------------------------------------------------------------
    def get_user(self, user_id: str) -> User:
        return from_db_row(User, self._one("SELECT * FROM users WHERE user_id = ?", (user_id,), "user", user_id))

    def list_users(self) -> list[User]:
        return [from_db_row(User, r) for r in self._all("SELECT * FROM users ORDER BY user_id")]

    def get_supplier(self, supplier_id: str) -> Supplier:
        row = self._one("SELECT * FROM suppliers WHERE supplier_id = ?", (supplier_id,), "supplier", supplier_id)
        return from_db_row(Supplier, row)

    def list_suppliers(self, supplier_ids: Sequence[str] | None = None) -> list[Supplier]:
        if supplier_ids is None:
            rows = self._all("SELECT * FROM suppliers ORDER BY supplier_id")
        else:
            ids = list(dict.fromkeys(supplier_ids))
            if not ids:
                return []
            marks = ",".join("?" for _ in ids)
            rows = self._all(f"SELECT * FROM suppliers WHERE supplier_id IN ({marks}) ORDER BY supplier_id", tuple(ids))
        return [from_db_row(Supplier, r) for r in rows]

    def get_inventory_item(self, item_id: str) -> InventoryItem:
        row = self._one("SELECT * FROM inventory_items WHERE item_id = ?", (item_id,), "inventory item", item_id)
        return from_db_row(InventoryItem, row)

    def list_inventory_items(self) -> list[InventoryItem]:
        return [from_db_row(InventoryItem, r) for r in self._all("SELECT * FROM inventory_items ORDER BY item_id")]

    def get_logistics_option(self, option_id: str) -> LogisticsOption:
        row = self._one("SELECT * FROM logistics_options WHERE option_id = ?", (option_id,), "logistics option", option_id)
        return from_db_row(LogisticsOption, row)

    def list_logistics_options(self, option_ids: Sequence[str] | None = None) -> list[LogisticsOption]:
        if option_ids is None:
            rows = self._all("SELECT * FROM logistics_options ORDER BY option_id")
        else:
            ids = list(dict.fromkeys(option_ids))
            if not ids:
                return []
            marks = ",".join("?" for _ in ids)
            rows = self._all(f"SELECT * FROM logistics_options WHERE option_id IN ({marks}) ORDER BY option_id",
                             tuple(ids))
        return [from_db_row(LogisticsOption, r) for r in rows]

    # ---- writes -------------------------------------------------------------------
    def add_master_data(
        self,
        *,
        users: Iterable[User] = (),
        suppliers: Iterable[Supplier] = (),
        inventory_items: Iterable[InventoryItem] = (),
        logistics_options: Iterable[LogisticsOption] = (),
    ) -> dict[str, dict[WriteResult, int]]:
        """All-or-nothing load (plan A17): any invalid or conflicting record rolls back the whole batch."""
        summary: dict[str, dict[WriteResult, int]] = {}
        groups = [
            ("users", users, ("user_id",)),
            ("suppliers", suppliers, ("supplier_id",)),
            ("inventory_items", inventory_items, ("item_id",)),
            ("logistics_options", logistics_options, ("option_id",)),
        ]
        with self.db.transaction() as conn:
            for table, records, key in groups:
                counts = {WriteResult.INSERTED: 0, WriteResult.ALREADY_PRESENT: 0}
                for record in records:
                    counts[self._insert_idempotent(conn, table, to_db_row(record), key)] += 1
                summary[table] = counts
        return summary
