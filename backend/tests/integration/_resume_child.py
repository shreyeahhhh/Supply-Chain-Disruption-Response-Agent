"""Helper for the restart smoke test: a tiny interrupt/resume graph on a SQLite checkpointer.

Run as a script in a fresh Python process to simulate an application restart:
    python _resume_child.py <checkpoint_db> start   <thread_id>
    python _resume_child.py <checkpoint_db> resume  <thread_id> <decision>
Prints one JSON line describing the resulting state.
"""

from __future__ import annotations

import json
import operator
import sys
from pathlib import Path
from typing import Annotated, TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from langgraph.graph import END, START, StateGraph  # noqa: E402
from langgraph.types import Command, interrupt  # noqa: E402

from persistence.checkpointer import open_checkpointer  # noqa: E402

CALLS = {"approval_pre_interrupt": 0, "approval_post_interrupt": 0}


class DemoState(TypedDict, total=False):
    attempt: int
    decision: dict
    history: Annotated[list, operator.add]


def generate(state: DemoState) -> dict:
    return {"attempt": state.get("attempt", 0) + 1, "history": ["generate"]}


def approval(state: DemoState) -> dict:
    CALLS["approval_pre_interrupt"] += 1
    decision = interrupt({"kind": "manager_approval", "attempt": state["attempt"]})
    CALLS["approval_post_interrupt"] += 1
    return {"decision": decision, "history": ["approval"]}


def route(state: DemoState) -> str:
    decision = state["decision"]["decision"]
    if decision == "approve":
        return "report"
    if decision == "request_changes" and state["attempt"] < 2:
        return "generate"
    return "end"


def report(state: DemoState) -> dict:
    return {"history": ["report"]}


def build(db_path: Path):
    saver, conn = open_checkpointer(db_path)
    graph = StateGraph(DemoState)
    graph.add_node("generate", generate)
    graph.add_node("approval", approval)
    graph.add_node("report", report)
    graph.add_edge(START, "generate")
    graph.add_edge("generate", "approval")
    graph.add_conditional_edges("approval", route, {"report": "report", "generate": "generate", "end": END})
    graph.add_edge("report", END)
    return graph.compile(checkpointer=saver), conn


def describe(app, config) -> dict:
    snapshot = app.get_state(config)
    return {
        "next": list(snapshot.next),
        "interrupts": [i.value for i in snapshot.interrupts],
        "values": snapshot.values,
        "calls": dict(CALLS),
    }


def main(argv: list[str]) -> None:
    db_path, phase, thread_id = Path(argv[1]), argv[2], argv[3]
    app, conn = build(db_path)
    config = {"configurable": {"thread_id": thread_id}}
    try:
        if phase == "start":
            app.invoke({"history": []}, config)
        elif phase == "resume":
            app.invoke(Command(resume={"decision": argv[4]}), config)
        elif phase == "inspect":
            pass
        else:
            raise SystemExit(f"unknown phase {phase}")
        print(json.dumps(describe(app, config)))
    finally:
        conn.close()


if __name__ == "__main__":
    main(sys.argv)
