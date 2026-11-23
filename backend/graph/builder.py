"""Graph assembly (plan §7.3/§7.4): eight BRD nodes, two control nodes, conditional edges, SQLite checkpoints."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from graph.deps import GraphDeps
from graph.instrumentation import instrumented
from graph.nodes.workflow import WorkflowNodes
from graph.routing import EDGES, router
from graph.state import WorkflowState
from models.enums import NodeName

RECURSION_LIMIT = 60  # backstop; the attempt counters bound the loops (plan §7.4)


def build_graph(deps: GraphDeps, checkpointer):
    nodes = WorkflowNodes(deps)
    graph = StateGraph(WorkflowState)
    for name in NodeName:
        graph.add_node(name.value, instrumented(name, deps)(getattr(nodes, name.value)))
    graph.add_edge(START, NodeName.SIGNAL_INTAKE.value)
    for source, table in EDGES.items():
        graph.add_conditional_edges(source.value, router(source),
                                    {k: (v if v == END else v.value) for k, v in table.items()})
    graph.add_edge(NodeName.CONTROLLED_ERROR.value, END)
    return graph.compile(checkpointer=checkpointer), nodes
