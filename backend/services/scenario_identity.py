"""Canonical identity of a response plan (deterministic; used for scenario distinctness).

Two proposals are the **same plan** when, after combining quantities per (supplier, item, logistics option)
leg, they order the same quantities over the same legs and use the same on-hand units. Action order, splitting
one leg into several actions (600 = 300 + 300) and the narrative or citations do not create a new plan. This
matches how the deterministic calculator prices and schedules a plan: purchase cost is per unit, logistics cost
is per distinct (supplier, option) leg, and delivery dates depend on the supplier and option only.

A genuine difference in supplier, item, logistics option, quantity per leg or on-hand use is a different plan.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Any

PlanKey = tuple[int, tuple[tuple[str, str, str, int], ...]]


def canonical_plan(use_on_hand_units: int, actions: Iterable[tuple[str, str, int, str]]) -> PlanKey:
    """``actions`` are (supplier_id, item_id, quantity, logistics_option_id)."""
    legs: dict[tuple[str, str, str], int] = defaultdict(int)
    for supplier_id, item_id, quantity, option_id in actions:
        legs[(supplier_id, item_id, option_id)] += int(quantity)
    return int(use_on_hand_units), tuple(sorted((s, i, o, q) for (s, i, o), q in legs.items() if q > 0))


def proposal_identity(proposal: Any) -> PlanKey:
    """For ``services.scenario_calculator.ProposalInput`` and wire scenarios (same attribute names)."""
    return canonical_plan(proposal.use_on_hand_units,
                          ((a.supplier_id, a.item_id, a.quantity, a.logistics_option_id) for a in proposal.actions))


def first_occurrences(keys: Sequence[PlanKey]) -> tuple[list[int], dict[int, int]]:
    """Indices of the first proposal for each distinct plan, and duplicate index -> index it repeats."""
    seen: dict[PlanKey, int] = {}
    keep: list[int] = []
    duplicates: dict[int, int] = {}
    for i, key in enumerate(keys):
        if key in seen:
            duplicates[i] = seen[key]
        else:
            seen[key] = i
            keep.append(i)
    return keep, duplicates
