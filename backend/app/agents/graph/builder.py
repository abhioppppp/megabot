from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.graph.nodes import (
    chat_node,
    planner_node,
    rag_handed_off,
    rag_node,
    read_plan,
    sql_node,
    tool_node,
)
from app.agents.graph.runtime import ChatMode, GraphContext, GraphState
from app.agents.graph.synthesis import synthesize
from app.agents.planner.schema import PlanRoute

ChatGraph = CompiledStateGraph[GraphState, GraphContext, GraphState, GraphState]

SINGLE_ROUTE_NODES: dict[PlanRoute, str] = {
    "chat": "chat_node",
    "rag": "rag_node",
    "sql": "sql_node",
    "tool": "tool_node",
}


def route_after_plan(state: GraphState) -> list[str]:
    plan = read_plan(state)
    if not plan.safe:
        return ["synthesize"]
    if plan.route != "hybrid":
        return [SINGLE_ROUTE_NODES[plan.route]]
    parts = plan.parts()
    nodes: list[str] = []
    if "documents" in parts:
        nodes.append("rag_node")
    if "data" in parts and not plan.documents_first:
        nodes.append("sql_node")
    if "tool" in parts:
        nodes.append("tool_node")
    return nodes


def route_after_rag(state: GraphState) -> str:
    if rag_handed_off(state):
        return "chat_node"
    plan = read_plan(state)
    if plan.route == "hybrid" and plan.documents_first and "data" in plan.parts():
        return "sql_node"
    return "synthesize"


def route_after_tool(state: GraphState) -> str:
    result = state.get("tool_result") or {}
    if read_plan(state).route == "tool" and result.get("no_match"):
        return "chat_node"
    return "synthesize"


def build_graph() -> StateGraph[GraphState, GraphContext, GraphState, GraphState]:
    graph = StateGraph(GraphState, context_schema=GraphContext)
    graph.add_node("planner", planner_node)
    graph.add_node("rag_node", rag_node)
    graph.add_node("sql_node", sql_node)
    graph.add_node("tool_node", tool_node)
    graph.add_node("chat_node", chat_node)
    graph.add_node("synthesize", synthesize, defer=True)
    graph.add_edge(START, "planner")
    graph.add_conditional_edges(
        "planner", route_after_plan, ["chat_node", "rag_node", "sql_node", "tool_node", "synthesize"]
    )
    graph.add_conditional_edges("rag_node", route_after_rag, ["sql_node", "chat_node", "synthesize"])
    graph.add_conditional_edges("tool_node", route_after_tool, ["chat_node", "synthesize"])
    graph.add_edge("sql_node", "synthesize")
    graph.add_edge("chat_node", "synthesize")
    graph.add_edge("synthesize", END)
    return graph


def compile_graph(checkpointer: BaseCheckpointSaver[Any] | None) -> ChatGraph:
    return build_graph().compile(checkpointer=checkpointer)


def turn_input(question: str, thread_id: str, user_id: str, mode: ChatMode) -> GraphState:
    return {
        "question": question,
        "thread_id": thread_id,
        "user_id": user_id,
        "mode_override": mode,
        "plan": None,
        "doc_result": None,
        "data_result": None,
        "tool_result": None,
        "answer": "",
        "answered": False,
        "errors": [],
        "multi_hop_hint": None,
    }


async def run_turn(
    graph: ChatGraph, context: GraphContext, question: str, thread_id: str, user_id: str, mode: ChatMode
) -> GraphState:
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    result = await graph.ainvoke(turn_input(question, thread_id, user_id, mode), config, context=context)
    return cast(GraphState, result)
