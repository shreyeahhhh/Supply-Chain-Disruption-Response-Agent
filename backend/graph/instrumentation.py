"""Node wrapper (plan §7.2): node events, current node, history, exception -> route mapping.

* ``step`` is LangGraph's ``config["metadata"]["langgraph_step"]`` (key verified against 1.2.24 in T9;
  an interrupted node re-executes with the same step, so its ``node_events`` row is reused).
* ``GraphInterrupt`` (LangGraph's pause) is re-raised untouched after marking the event ``interrupted``.
* ``InputValidationError``, ``BlockingDataError``, ``GuardViolation`` and any unexpected exception route
  to ``controlled_error``. Only a short message is kept in state and ``run_errors``; the stack trace goes
  to the server log only. Retrieval and generation failures are handled inside their nodes (they route to
  manual review with a reason code), so they never reach this wrapper.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from langgraph.errors import GraphInterrupt

from graph.deps import GraphDeps
from models.domain import NodeEvent
from models.enums import NodeEventStatus, NodeName, TERMINAL_STATUSES

logger = logging.getLogger("supply_chain_agent.graph")
MAX_ERROR_MESSAGE = 500


def node_step(config: dict | None) -> int:
    metadata = (config or {}).get("metadata") or {}
    step = metadata.get("langgraph_step")
    if not isinstance(step, int):
        raise RuntimeError("LangGraph did not provide langgraph_step metadata")
    return step


def _secret_free(text: str, deps: GraphDeps) -> str:
    key = deps.settings.groq_api_key.get_secret_value() if deps.settings.groq_api_key_configured else None
    return text.replace(key, "***") if key else text


def instrumented(node: NodeName, deps: GraphDeps) -> Callable:
    def decorate(fn: Callable[[dict], dict]) -> Callable:
        def wrapper(state, config):  # unannotated, no default: LangGraph injects RunnableConfig
            run_id = state["run_id"]
            step = node_step(config)
            repos = deps.repos
            repos.audit.record_node_started(NodeEvent(run_id=run_id, step=step, node=node,
                                                      status=NodeEventStatus.STARTED, started_at=deps.clock()))
            if repos.runs.get_run(run_id).status not in TERMINAL_STATUSES:
                repos.runs.update_progress(run_id, current_node=node)
            try:
                update = fn(state)
            except GraphInterrupt:
                repos.audit.record_node_finished(run_id, step, node, NodeEventStatus.INTERRUPTED, finished_at=None)
                raise
            except Exception as exc:  # noqa: BLE001 - every failure is classified, none escapes the graph
                code = getattr(exc, "code", None) or "UNEXPECTED_ERROR"
                if code == "UNEXPECTED_ERROR":
                    logger.exception("node %s failed for run %s", node.value, run_id)
                message = _secret_free(str(exc) or type(exc).__name__, deps)[:MAX_ERROR_MESSAGE]
                error = {"code": code, "message": message, "node": node.value, "step": step,
                         "type": type(exc).__name__}
                flags = getattr(exc, "flags", None)
                event_detail: dict = {"error_code": code}
                update_on_error: dict = {}
                if flags:
                    # Blocking data flags are recorded like warning flags: in the event and in shared state, so the
                    # case page and the audit trail show which record and field stopped the run.
                    error["flags"] = flags
                    event_detail["data_flags"] = flags
                    update_on_error["data_flags"] = flags
                repos.audit.record_node_finished(run_id, step, node, NodeEventStatus.FAILED, finished_at=deps.clock(),
                                                 route="controlled_error", detail=event_detail)
                return {"route": "controlled_error", "error": error, **update_on_error,
                        "node_history": [{"node": node.value, "step": step, "route": "controlled_error",
                                          "status": "failed"}]}
            route = update.get("route")
            detail = update.pop("_event_detail", None)
            repos.audit.record_node_finished(run_id, step, node, NodeEventStatus.SUCCEEDED, finished_at=deps.clock(),
                                             route=route, detail=detail)
            update["node_history"] = [{"node": node.value, "step": step, "route": route, "status": "succeeded"}]
            return update
        # No functools.wraps: LangGraph inspects the signature to inject ``config``.
        wrapper.__name__ = node.value
        return wrapper
    return decorate
