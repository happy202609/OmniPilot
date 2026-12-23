from langgraph.graph import StateGraph, START, END
from .state import State
from .agent import decide
from .executor import execute


def build(cache):
    graph = StateGraph(State)
    graph.add_node("decision", decide)
    graph.add_node("execute", lambda state: execute(state, cache))
    graph.add_edge(START, "decision")
    for node in ("decision","execute"):
        graph.add_conditional_edges(node, lambda s: s["route"],
                                    {"decision":"decision","execute":"execute","end":END})
    return graph.compile()
