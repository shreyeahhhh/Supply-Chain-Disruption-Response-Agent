"""Node 2: Supplier Context (BRD §5.2) with deterministic data flags.

Loads the affected item, the suppliers and the logistics options from SQLite (master data imported
by T8) and applies the affected supplier's remaining capacity from the signal (plan A14).

Data flags record **missing or inconsistent** data only. Each flag is
``{code, severity, entity, entity_id, field, detail, routing}``:

* **blocking**: the case cannot be evaluated correctly. The node raises ``BlockingDataError``
  and the run goes to ``controlled_error`` (status ``failed``, ``run_errors`` row). A corrected
  case is submitted as a new run (several runs per disruption are supported).
* **warning**: recorded in state, in the node event and in the report; the run continues. Checks
  that depend on the flagged data fail closed later (T6 validation), and generation is never
  offered data it cannot use (T7 eligibility).

Valid states are never flagged (plan A11, A18): zero capacity, zero remaining capacity for the
affected supplier, stock below the reorder level, suppliers that are not approved or suspended.
The BRD does not define the blocking/warning split; the rules below are documented assumptions.
"""

from __future__ import annotations

from typing import Any

from models.domain import Disruption, InventoryItem, LogisticsOption, Supplier

BLOCKING = "blocking"
WARNING = "warning"

# code -> (severity, entity, field, description)
FLAG_RULES: dict[str, tuple[str, str, str | None, str]] = {
    "AFFECTED_ITEM_NOT_FOUND": (BLOCKING, "inventory_item", "affected_item_id",
                                "the affected item is not in the inventory master data"),
    "AFFECTED_SUPPLIER_NOT_FOUND": (BLOCKING, "supplier", "affected_supplier_id",
                                    "the affected supplier is not in the supplier master data"),
    "NO_LOGISTICS_OPTION": (BLOCKING, "logistics_option", None, "no logistics option exists"),
    "REMAINING_CAPACITY_EXCEEDS_MASTER_CAPACITY": (
        BLOCKING, "supplier", "affected_supplier_remaining_capacity",
        "the signal's remaining capacity exceeds the supplier's recorded capacity"),
    "NO_ALTERNATIVE_SUPPLIER": (WARNING, "supplier", None,
                                "no supplier other than the affected one exists"),
    "CONTRACT_REF_NOT_APPROVED_SOURCE": (WARNING, "supplier", "contract_ref",
                                         "contract_ref does not name an approved contract policy source"),
}


def _flag(code: str, entity_id: str | None, detail: str) -> dict[str, Any]:
    severity, entity, field, _ = FLAG_RULES[code]
    return {"code": code, "severity": severity, "entity": entity, "entity_id": entity_id, "field": field,
            "detail": detail, "routing": "controlled_error" if severity == BLOCKING else "continue"}


def assess_supplier_context(
    disruption: Disruption,
    items: dict[str, InventoryItem],
    suppliers: dict[str, Supplier],
    logistics_options: dict[str, LogisticsOption],
    approved_contract_ids: set[str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Pure function: (supplier_context for state, data flags). Deterministic order."""
    flags: list[dict[str, Any]] = []
    item = items.get(disruption.affected_item_id)
    affected = suppliers.get(disruption.affected_supplier_id)
    if item is None:
        flags.append(_flag("AFFECTED_ITEM_NOT_FOUND", disruption.affected_item_id,
                           f"item {disruption.affected_item_id} not found"))
    if affected is None:
        flags.append(_flag("AFFECTED_SUPPLIER_NOT_FOUND", disruption.affected_supplier_id,
                           f"supplier {disruption.affected_supplier_id} not found"))
    elif disruption.affected_supplier_remaining_capacity > affected.capacity_units:
        flags.append(_flag("REMAINING_CAPACITY_EXCEEDS_MASTER_CAPACITY", affected.supplier_id,
                           f"signal {disruption.affected_supplier_remaining_capacity} > recorded "
                           f"{affected.capacity_units}"))
    if not logistics_options:
        flags.append(_flag("NO_LOGISTICS_OPTION", None, "the logistics master data is empty"))
    if not any(sid != disruption.affected_supplier_id for sid in suppliers):
        flags.append(_flag("NO_ALTERNATIVE_SUPPLIER", None, "only the affected supplier is recorded"))
    for sid in sorted(suppliers):
        ref = suppliers[sid].contract_ref
        if ref is not None and ref not in approved_contract_ids:
            flags.append(_flag("CONTRACT_REF_NOT_APPROVED_SOURCE", sid, f"{ref} is not an approved contract"))

    context = {
        "affected_supplier_id": disruption.affected_supplier_id,
        "affected_item_id": disruption.affected_item_id,
        "affected_supplier_remaining_capacity": disruption.affected_supplier_remaining_capacity,
        "inventory_item": None if item is None else item.model_dump(mode="json"),
        "available_on_hand": None if item is None else item.available_on_hand,
        "suppliers": {sid: {**suppliers[sid].model_dump(mode="json"),
                            "case_capacity": (disruption.affected_supplier_remaining_capacity
                                              if sid == disruption.affected_supplier_id
                                              else suppliers[sid].capacity_units)}
                      for sid in sorted(suppliers)},
        "logistics_options": {oid: logistics_options[oid].model_dump(mode="json") for oid in sorted(logistics_options)},
    }
    return context, flags


def blocking(flags: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [f for f in flags if f["severity"] == BLOCKING]
