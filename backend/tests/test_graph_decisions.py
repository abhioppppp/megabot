from dataclasses import replace
from typing import Any

from app.agents.graph.builder import run_turn
from app.agents.graph.runtime import GraphContext, GraphState
from app.agents.planner.schema import Plan
from app.agents.tools.selection import ToolChoice
from app.core.config import PlannerMode
from app.llm.decisions import DecisionGateway
from tests.decision_fakes import (
    DECISION_MODEL,
    ScriptedDecisions,
    UnexpectedDecisions,
    decision_response,
)
from tests.test_graph import GraphHarness, graph_settings, harness
from tests.test_sql_agent import ALICE, RecordingEmitter

__all__ = ["graph_settings", "harness"]


async def turn_with(
    harness: GraphHarness,
    decisions: DecisionGateway,
    question: str,
    planner_mode: PlannerMode = "decision",
) -> tuple[GraphState, GraphContext]:
    harness.settings = harness.settings.model_copy(
        update={"planner_mode": planner_mode, "decision_model": DECISION_MODEL}
    )
    harness.emitter = RecordingEmitter()
    context = GraphContext(run=harness.emitter, deps=replace(harness.deps(), decisions=decisions), history=[])
    state = await run_turn(harness.graph, context, question, "thread-1", ALICE, "auto")
    return state, context


def planner_end(harness: GraphHarness) -> dict[str, Any]:
    return harness.emitter.trace_end("planner")


async def test_llm_mode_never_calls_the_decision_model(harness: GraphHarness) -> None:
    harness.structured.replies = [Plan(route="chat", reason="General knowledge.")]

    state, context = await turn_with(harness, UnexpectedDecisions(), "Explain recursion", planner_mode="llm")

    assert harness.structured.schemas == ["Plan"]
    assert context.output.text() == "Final answer [1]."
    assert state["multi_hop_hint"] is None
    assert harness.plan_event()["decision"] is None
    assert harness.plan_event()["source"] == "planner"
    assert planner_end(harness)["decision_requests"] == 0


async def test_a_confident_decision_runs_the_agent_without_the_llm_planner(harness: GraphHarness) -> None:
    decisions = ScriptedDecisions([decision_response(agent="rag", probability=0.88, multi_hop=0.7)])

    state, context = await turn_with(harness, decisions, "Who runs the North region?")

    assert harness.structured.schemas == []
    assert ("rag_node", "end") in harness.node_order()
    assert state["multi_hop_hint"] == 0.7
    assert context.output.route == "rag"
    event = harness.plan_event()
    assert event["source"] == "decision"
    assert event["chat_requests"] == 0
    assert event["decision"]["agent"] == "rag"
    assert event["decision"]["probabilities"]["rag"] == 0.88
    assert event["decision"]["needs_rewrite"] == 0.05
    assert event["decision"]["multi_hop"] == 0.7
    assert event["decision"]["fallback_used"] is False
    assert planner_end(harness)["decision_requests"] == 1


async def test_a_tool_decision_lets_the_tool_node_pick_the_tool(harness: GraphHarness) -> None:
    decisions = ScriptedDecisions([decision_response(agent="tool", probability=0.9)])
    harness.structured.replies = [ToolChoice(tool="echo", args={"text": "ping"}, reason="Echo it.")]

    state, _ = await turn_with(harness, decisions, "Echo ping back to me")

    assert harness.structured.schemas == ["ToolChoice"]
    tool_result = state["tool_result"] or {}
    assert tool_result["tool"] == "echo"
    assert tool_result["output"] == {"text": "ping"}


async def test_the_fallback_reason_reaches_the_trace(harness: GraphHarness) -> None:
    decisions = ScriptedDecisions([decision_response(agent="sql", probability=0.5)])
    harness.structured.replies = [Plan(route="chat", reason="General.")]

    await turn_with(harness, decisions, "How are sales?")

    event = harness.plan_event()
    assert event["source"] == "planner"
    assert event["decision"]["fallback_used"] is True
    assert event["decision"]["fallback_reason"] == "low_confidence"


async def test_the_decision_sees_only_this_users_files(harness: GraphHarness) -> None:
    decisions = ScriptedDecisions([decision_response(agent="rag", probability=0.9)])

    await turn_with(harness, decisions, "Who runs the North region?")

    state_text = decisions.calls[0][1]
    assert "ds_alice_sales" in state_text
    assert "usa.pdf" in state_text
    assert "salaries" not in state_text
    assert "bob" not in state_text.lower()


async def test_the_multi_hop_hint_does_not_leak_into_the_next_turn(harness: GraphHarness) -> None:
    decisions = ScriptedDecisions([decision_response(agent="rag", probability=0.9, multi_hop=0.8)])

    first, _ = await turn_with(harness, decisions, "Who runs the North region?")
    second, _ = await turn_with(harness, decisions, "thanks")

    assert first["multi_hop_hint"] == 0.8
    assert second["multi_hop_hint"] is None
