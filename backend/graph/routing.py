"""Conditional edges (plan §7.4). Each router is a pure function of ``state["route"]``.

Routes are set by the nodes from deterministic results only (T5 evidence status, T6 feasibility and
``next_step``, the manager's or reviewer's validated decision). Routing never reads LLM or document text.
"""

from __future__ import annotations

from langgraph.graph import END

from models.enums import NodeName

N = NodeName

EDGES: dict[NodeName, dict[str, str]] = {
    N.SIGNAL_INTAKE: {"ok": N.SUPPLIER_CONTEXT, "controlled_error": N.CONTROLLED_ERROR},
    N.SUPPLIER_CONTEXT: {"ok": N.POLICY_RETRIEVAL, "controlled_error": N.CONTROLLED_ERROR},
    N.POLICY_RETRIEVAL: {"ok": N.SCENARIO_GENERATION, "manual_review": N.MANUAL_REVIEW,
                         "controlled_error": N.CONTROLLED_ERROR},
    N.SCENARIO_GENERATION: {"ok": N.CONSTRAINT_VALIDATION, "manual_review": N.MANUAL_REVIEW,
                            "controlled_error": N.CONTROLLED_ERROR},
    N.CONSTRAINT_VALIDATION: {"ok": N.RISK_COMPARISON, "regenerate": N.SCENARIO_GENERATION,
                              "manual_review": N.MANUAL_REVIEW, "controlled_error": N.CONTROLLED_ERROR},
    N.RISK_COMPARISON: {"ok": N.MANAGER_APPROVAL, "controlled_error": N.CONTROLLED_ERROR},
    N.MANAGER_APPROVAL: {"approve": N.REPORTING, "regenerate": N.SCENARIO_GENERATION,
                         "manual_review": N.MANUAL_REVIEW, "controlled_error": N.CONTROLLED_ERROR},
    N.REPORTING: {"ok": END, "controlled_error": N.CONTROLLED_ERROR},
    N.MANUAL_REVIEW: {"retry_retrieval": N.POLICY_RETRIEVAL, "regenerate": N.SCENARIO_GENERATION,
                      "close": END, "escalate": END, "controlled_error": N.CONTROLLED_ERROR},
}


def router(node: NodeName):
    table = EDGES[node]

    def route(state: dict) -> str:
        value = state.get("route")
        if value not in table:
            return "controlled_error"  # unknown route: fail closed
        return value

    route.__name__ = f"route_after_{node.value}"
    return route
