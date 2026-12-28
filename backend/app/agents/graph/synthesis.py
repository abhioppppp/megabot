import json
from typing import Any

from langgraph.runtime import Runtime

from app.agents.answer_stream import write_answer_text
from app.agents.graph.nodes import PART_NODES, rag_handed_off, read_plan
from app.agents.graph.runtime import GraphContext, GraphState
from app.agents.planner.schema import Plan, PlanPart
from app.agents.rag import sources_block
from app.agents.trace import trace_step
from app.agents.untrusted import UNTRUSTED_RULE
from app.llm.types import ChatMessage, Tier
from app.services.citations import map_citations

SYNTHESIS_TIER: Tier = "answer"
TOOL_OUTPUT_CHARACTERS = 4000
REMEMBERED_ANSWER_CHARACTERS = 2000

REFUSAL_MESSAGE = "I can't help with that request."
TOOL_FAILURE_MESSAGE = (
    "I couldn't answer this because {problem}.\n\nI have no result to show, and I won't guess one. "
    "Please try again or ask in a different way."
)

SYNTHESIS_PROMPT = (
    "You are GenWorxBot. Answer the user's question using only the material below.\n"
    "- Cite document passages with their numbers in square brackets, like [1] or [2][3]. Only cite numbers "
    "that appear in the passages.\n"
    "- Take numbers from the data result exactly as given. The full result table is shown to the user under "
    "your answer, so summarise it instead of repeating every row.\n"
    "- Use tool output as given.\n"
    "- If a part is listed as unavailable, say plainly which part could not be answered and why. Never fill "
    "that gap with guesses or outside facts.\n"
    "Use Markdown for structure.\n" + UNTRUSTED_RULE
)

PART_TITLES: dict[PlanPart, str] = {"documents": "Documents", "data": "Data", "tool": "Tool"}


def passages_section(ctx: GraphContext) -> str | None:
    if not ctx.output.sources:
        return None
    return "Document passages:\n\n" + sources_block(ctx.output.sources)


def data_section(ctx: GraphContext) -> str | None:
    extra = ctx.output.extra
    if extra is None or ctx.output.data_table is None:
        return None
    tables = ", ".join(ref.label for ref in extra.tables_used) or "your data"
    more = ", more rows exist" if extra.truncated else ""
    return (
        f"Data result from {tables} ({extra.row_count} rows{more}):\n"
        f"SQL: {extra.sql}\n{ctx.output.data_table}"
    )


def tool_section(tool_result: dict[str, Any] | None) -> str | None:
    if not tool_result or "output" not in tool_result:
        return None
    output = json.dumps(tool_result["output"], ensure_ascii=False, default=str)[:TOOL_OUTPUT_CHARACTERS]
    arguments = json.dumps(tool_result.get("args", {}), ensure_ascii=False)
    return f"Tool {tool_result['tool']} was called with {arguments} and returned:\n{output}"


def documents_problem(state: GraphState) -> str | None:
    result = state.get("doc_result") or {}
    if result.get("error"):
        return f"document search failed: {result['error']}"
    if not result.get("sources"):
        return "no relevant passages were found in your documents"
    return None


def data_problem(state: GraphState) -> str | None:
    result = state.get("data_result") or {}
    if result.get("error"):
        return str(result["error"])
    if result.get("rows") is None:
        return "the data query did not run"
    return None


def tool_problem(state: GraphState) -> str | None:
    result = state.get("tool_result") or {}
    if result.get("error"):
        return f"the tool {result.get('tool', '')} failed: {result['error']}"
    if result.get("no_match"):
        return f"no tool matched: {result.get('reason', '')}"
    if "output" not in result:
        return "the tool did not run"
    return None


def part_problems(state: GraphState, plan: Plan) -> list[dict[str, str]]:
    checks = {"documents": documents_problem, "data": data_problem, "tool": tool_problem}
    problems: list[dict[str, str]] = []
    for part in plan.parts():
        problem = checks[part](state)
        if problem is not None:
            problems.append({"part": part, "error": problem})
    return problems


def unavailable_section(problems: list[dict[str, str]]) -> str | None:
    if not problems:
        return None
    lines = [f"- {PART_TITLES[part['part']]}: {part['error']}" for part in problems if part["part"] in PART_TITLES]
    return "Unavailable parts:\n" + "\n".join(lines)


def synthesis_messages(
    state: GraphState, ctx: GraphContext, query: str, problems: list[dict[str, str]]
) -> list[ChatMessage]:
    sections = [
        passages_section(ctx),
        data_section(ctx),
        tool_section(state.get("tool_result")),
        unavailable_section(problems),
    ]
    material = "\n\n".join(section for section in sections if section) or "No material is available."
    return [
        {"role": "system", "content": SYNTHESIS_PROMPT},
        {"role": "user", "content": f"Question: {query}\n\n{material}"},
    ]


def remembered_history(state: GraphState, ctx: GraphContext, limit: int) -> list[ChatMessage]:
    turn: list[ChatMessage] = [
        {"role": "user", "content": state["question"]},
        {"role": "assistant", "content": ctx.output.text()[:REMEMBERED_ANSWER_CHARACTERS]},
    ]
    return [*(state.get("history") or []), *turn][-limit:]


async def write_answer(state: GraphState, ctx: GraphContext, plan: Plan, problems: list[dict[str, str]]) -> dict[str, Any]:
    if not plan.safe:
        await ctx.emit_token(REFUSAL_MESSAGE)
        return {"refused": True, "chat_requests": 0}
    if state.get("answered"):
        return {"skipped": "the agent already wrote the answer", "chat_requests": 0}
    if plan.route == "tool" and problems:
        await ctx.emit_token(TOOL_FAILURE_MESSAGE.format(problem=problems[0]["error"].rstrip(".")))
        return {"chat_requests": 0, "citations": 0, "unavailable": ["tool"]}
    messages = synthesis_messages(state, ctx, plan.query_for(state["question"]), problems)
    requests = await write_answer_text(ctx.deps.gateway, messages, SYNTHESIS_TIER, ctx.emit_token)
    ctx.output.citations = map_citations(ctx.output.text(), ctx.output.sources)
    return {
        "chat_requests": requests,
        "citations": len(ctx.output.citations),
        "unavailable": [p["part"] for p in problems],
    }


def synthesis_inputs(state: GraphState, plan: Plan) -> list[str]:
    if not plan.safe:
        return ["planner"]
    tool_result = state.get("tool_result") or {}
    if plan.route == "chat" or tool_result.get("no_match") or rag_handed_off(state):
        return ["chat_node"]
    return [PART_NODES[part] for part in plan.parts()]


async def synthesize(state: GraphState, runtime: Runtime[GraphContext]) -> dict[str, Any]:
    ctx = runtime.context
    plan = read_plan(state)
    problems = part_problems(state, plan) if plan.safe and not state.get("answered") else []
    inputs = synthesis_inputs(state, plan)
    data = {"route": plan.route, "parts": plan.parts(), "inputs": inputs}
    async with trace_step(ctx.run, "synthesize", data, parent=inputs[-1]) as step:
        step.record(**await write_answer(state, ctx, plan, problems))
    return {
        "answer": ctx.output.text(),
        "errors": problems,
        "history": remembered_history(state, ctx, ctx.deps.settings.graph_history_messages),
    }
