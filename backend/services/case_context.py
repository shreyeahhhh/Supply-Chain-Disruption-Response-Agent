"""Case data used by deterministic validation: the disruption signal plus the supplier,
inventory and logistics records it refers to (BRD §5.1, §5.2 Supplier Context).

All values come from the database (master data) and the validated signal, never from the LLM.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from models.domain import Disruption, InventoryItem, LogisticsOption, Supplier
from persistence.repositories import Repositories


@dataclass(frozen=True)
class CaseContext:
    disruption: Disruption
    item: InventoryItem | None
    suppliers: dict[str, Supplier] = field(default_factory=dict)
    logistics_options: dict[str, LogisticsOption] = field(default_factory=dict)

    @property
    def available_on_hand(self) -> int | None:
        """Plan A11: H = max(stock_on_hand - reorder_level, 0); None if the item record is missing."""
        return None if self.item is None else self.item.available_on_hand

    def capacity_of(self, supplier_id: str) -> int | None:
        """Usable capacity for this case: the signal's remaining capacity for the affected supplier (A14)."""
        supplier = self.suppliers.get(supplier_id)
        if supplier is None:
            return None
        if supplier_id == self.disruption.affected_supplier_id:
            return self.disruption.affected_supplier_remaining_capacity
        return supplier.capacity_units

    @classmethod
    def from_repositories(cls, repos: Repositories, run_id: str) -> "CaseContext":
        disruption = repos.runs.get_disruption(run_id)
        items = {i.item_id: i for i in repos.reference.list_inventory_items()}
        return cls(
            disruption=disruption,
            item=items.get(disruption.affected_item_id),
            suppliers={s.supplier_id: s for s in repos.reference.list_suppliers()},
            logistics_options={o.option_id: o for o in repos.reference.list_logistics_options()},
        )
