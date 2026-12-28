from typing import Any

import structlog
from langgraph.runtime import Runtime

from app.agents.answer_stream import write_answer_text
from app.agents.graph.critic_loop import AnsweredFromDocuments, review_answer
from app.agents.graph.runtime import ChatMode, GraphContext, GraphState
from app.agents.planner.catalog import build_catalog
from app.agents.planner.decision import DecisionPlanner
from app.agents.planner.planner import PlanDecider, decide_plan
from app.agents.planner.rules import is_small_talk
from app.agents.planner.schema import (
    Plan,
    PlanDecision,
    PlanPart,
    PlanRoute,
    ToolCallRequest,
)
from app.agents.rag import (
    GRAPH_ORIGIN,
    RagContext,
    RagState,
    answer_without_sources,
    gather_sources,
    generate,
)
from app.agents.sql import (
    SqlContext,
    SqlState,
    query_data,
    result_table_text,
    sql_answer,
)
from app.agents.tools.extras import tool_extra
from app.agents.tools.registry import ToolContext, ToolDescription
from app.agents.tools.selection import select_tool
from app.agents.trace import TraceEvent, emit_trace, trace_step
from app.agents.untrusted import wrap_source
from app.llm.types import ChatMessage, Tier
from app.services.citations import NumberedSource

logger = structlog.get_logger(__name__)

CHAT_TIER: Tier = "answer"
PASSAGE_CONTEXT_CHARACTERS = 800

CHAT_SYSTEM_PROMPT = (
    "You are GenWorxBot, a helpful assistant. Answer clearly and concisely. "
    "Use Markdown for structure and fenced code blocks with a language tag for code."
)

CAPABILITIES_HEADING = "\n\nWhat GenWorxBot can do for this user:\n"
UPLOAD_CAPABILITY = (
    "- Answer from the user's uploaded documents (Docs mode) and from their uploaded tables with read-only SQL "
    "(Data mode).\n"
)
NO_TOOLS_LINE = "- No extra tools are connected right now.\n"
CAPABILITIES_RULE = (
    "When the user asks what you can do or which tools exist, describe the items above. Tools run when the "
    "planner picks them in Auto mode or when the user chooses Tools mode; you cannot call them in this reply.\n"
    "No tool ran for this reply. Never write tool results, commits, web pages or file contents that are not in this "
    "conversation; say that you could not look them up.\n"
)
MAX_LISTED_TOOLS = 20
TOOL_DESCRIPTION_CHARACTERS = 160

PART_NODES: dict[PlanPart, str] = {"documents": "rag_node", "data": "sql_node", "tool": "tool_node"}

MANUAL_ROUTES: dict[ChatMode, PlanRoute] = {"chat": "chat", "documents": "rag", "data": "sql", "tools": "tool"}
MANUAL_LABELS: dict[ChatMode, str] = {"chat": "Chat", "documents": "Documents", "data": "Data", "tools": "Tools"}


def read_decision(state: GraphState) -> PlanDecision:
    stored = state.get("plan")
    if stored is None:
        raise RuntimeError("The planner has not produced a plan yet")
    return PlanDecision.model_validate(stored)


def read_plan(state: GraphState) -> Plan:
    return read_decision(state).plan


def is_hybrid(state: GraphState) -> bool:
    return read_plan(state).route == "hybrid"


def turn_query(state: GraphState) -> str:
    return read_plan(state).query_for(state["question"])


def manual_decision(mode: ChatMode) -> PlanDecision:
    label = MANUAL_LABELS[mode]
    plan = Plan(route=MANUAL_ROUTES[mode], intent=f"{label.lower()} mode", reason=f"You chose {label} mode.")
    return PlanDecision(plan=plan, source="manual")


def plan_event_data(decision: PlanDecision, mode: ChatMode) -> dict[str, Any]:
    return {
        "mode": mode,
        "plan": decision.plan.model_dump(mode="json"),
        "reason": decision.plan.reason,
        "source": decision.source,
        "dropped": [part.model_dump(mode="json") for part in decision.dropped],
        "fallback_used": decision.fallback_used,
        "planner_error": decision.planner_error,
        "chat_requests": decision.chat_requests,
        "decision": None if decision.decision is None else decision.decision.model_dump(mode="json"),
    }


def plan_decider(ctx: GraphContext) -> PlanDecider | None:
    settings = ctx.deps.settings
    if settings.planner_mode != "decision" or ctx.deps.decisions is None:
        return None
    return DecisionPlanner(ctx.deps.decisions, settings)


def multi_hop_hint(decision: PlanDecision) -> float | None:
    return None if decision.decision is None else decision.decision.multi_hop


async def automatic_decision(state: GraphState, ctx: GraphContext) -> PlanDecision:
    settings = ctx.deps.settings
    question = state["question"]
    if is_small_talk(question):
        plan = Plan(route="chat", intent="small talk", reason="Greeting or small talk, answered directly.")
        return PlanDecision(plan=plan, source="rules")
    catalog = await build_catalog(
        ctx.deps.session_factory, state["user_id"], ctx.deps.registry, settings.planner_columns_per_table
    )
    history = ctx.history if ctx.history_from_request else state.get("history") or ctx.history
    return await decide_plan(
        ctx.deps.structured,
        ctx.deps.registry,
        question,
        history,
        catalog,
        settings.planner_history_messages,
        settings.planner_catalog_characters,
        plan_decider(ctx),
    )


async def planner_node(state: GraphState, runtime: Runtime[GraphContext]) -> dict[str, Any]:
    ctx = runtime.context
    mode = state.get("mode_override", "auto")
    async with trace_step(ctx.run, "planner", {"mode": mode}) as step:
        decision = manual_decision(mode) if mode != "auto" else await automatic_decision(state, ctx)
        step.record(
            route=decision.plan.route,
            source=decision.source,
            chat_requests=decision.chat_requests,
            decision_requests=0 if decision.decision is None else decision.decision.requests,
        )
    await emit_trace(
        ctx.run, TraceEvent(node="plan", status="end", data=plan_event_data(decision, mode), parent_node="planner")
    )
    for dropped in decision.dropped:
        skipped = TraceEvent(
            node=PART_NODES[dropped.part],
            status="skipped",
            data={"part": dropped.part, "reason": dropped.reason},
            parent_node="planner",
        )
        await emit_trace(ctx.run, skipped)
    ctx.output.route = decision.plan.route if decision.plan.safe else "refused"
    return {"plan": decision.model_dump(mode="json"), "multi_hop_hint": multi_hop_hint(decision)}


def rag_context(ctx: GraphContext, parts: list[str]) -> RagContext:
    return RagContext(run=ctx.run, deps=ctx.deps.rag(), history=ctx.history, parts=parts)


def source_summary(sources: list[NumberedSource]) -> list[dict[str, Any]]:
    return [{"n": source.n, "filename": source.filename, "page": source.page} for source in sources]


def documents_result(rag_state: RagState) -> dict[str, Any]:
    result: dict[str, Any] = {"sources": source_summary(rag_state.sources), "reason": rag_state.no_sources_reason}
    graph_count = sum(1 for source in rag_state.sources if source.origin == GRAPH_ORIGIN)
    if graph_count:
        result["graph_sources"] = graph_count
    return result


def hands_off_to_chat(state: GraphState) -> bool:
    return state.get("mode_override", "auto") == "auto"


async def answer_or_hand_off(
    state: GraphState, ctx: GraphContext, agent: RagContext
) -> AnsweredFromDocuments | None:
    rag_state = await gather_sources(
        agent, turn_query(state), state["user_id"], ctx.document_ids, state.get("multi_hop_hint")
    )
    if rag_state.no_sources_reason is not None:
        if hands_off_to_chat(state):
            return None
        return AnsweredFromDocuments(agent, await answer_without_sources_state(agent, rag_state))
    await generate(agent, rag_state)
    answered = AnsweredFromDocuments(agent, rag_state)
    if ctx.deps.settings.critic_enabled:
        return await review_answer(ctx, answered, turn_query(state))
    return answered


async def answer_without_sources_state(agent: RagContext, rag_state: RagState) -> RagState:
    await answer_without_sources(agent, rag_state.no_sources_reason or "no relevant sources")
    return rag_state


def chat_handoff_result(agent: RagContext) -> dict[str, Any]:
    reason = agent.state.no_sources_reason if agent.state is not None else None
    result: dict[str, Any] = {"sources": [], "reason": reason, "handoff": "chat_node"}
    return {"doc_result": result, "answered": False}


async def answer_from_documents(state: GraphState, ctx: GraphContext) -> dict[str, Any]:
    agent = rag_context(ctx, ctx.output.parts)
    answered = await answer_or_hand_off(state, ctx, agent)
    if answered is None:
        return chat_handoff_result(agent)
    rag_state = answered.state
    ctx.output.citations = answered.agent.citations()
    ctx.output.sources = rag_state.sources
    return {"doc_result": documents_result(rag_state), "answered": True}


async def gather_documents(state: GraphState, ctx: GraphContext) -> dict[str, Any]:
    agent = rag_context(ctx, [])
    try:
        rag_state = await gather_sources(
            agent, turn_query(state), state["user_id"], ctx.document_ids, state.get("multi_hop_hint")
        )
    except Exception as error:
        logger.exception("hybrid_part_failed", part="documents", thread_id=state["thread_id"])
        return {"doc_result": {"error": f"{type(error).__name__}: {error}"}}
    ctx.output.sources = rag_state.sources
    return {"doc_result": documents_result(rag_state)}


async def rag_node(state: GraphState, runtime: Runtime[GraphContext]) -> dict[str, Any]:
    ctx = runtime.context
    hybrid = is_hybrid(state)
    data = {"query": turn_query(state), "final_answer": not hybrid}
    async with trace_step(ctx.run, "rag_node", data, parent="planner") as step:
        update = await gather_documents(state, ctx) if hybrid else await answer_from_documents(state, ctx)
        step.record(**(update["doc_result"] or {}))
    return update


def passage_blocks(sources: list[NumberedSource], max_characters: int) -> tuple[list[str], int]:
    blocks: list[str] = []
    used = 0
    for source in sources:
        block = wrap_source(source.n, source.filename, source.content[:PASSAGE_CONTEXT_CHARACTERS])
        if blocks and used + len(block) > max_characters:
            break
        blocks.append(block[:max_characters])
        used += len(block)
    return blocks, used


def passages_for_sql(sources: list[NumberedSource], max_characters: int) -> str | None:
    graph = [source for source in sources if source.origin == GRAPH_ORIGIN]
    if not graph:
        return "\n\n".join(passage_blocks(sources, max_characters)[0]) or None
    normal = [source for source in sources if source.origin != GRAPH_ORIGIN]
    normal_blocks, normal_used = passage_blocks(normal, max_characters)
    remaining = max_characters - normal_used
    graph_blocks = passage_blocks(graph, remaining)[0] if remaining > 0 else []
    return "\n\n".join([*normal_blocks, *graph_blocks]) or None


def sql_context(ctx: GraphContext, parts: list[str]) -> SqlContext:
    return SqlContext(run=ctx.run, deps=ctx.deps.sql(), history=ctx.history, parts=parts)


async def answer_from_data(state: GraphState, ctx: GraphContext) -> dict[str, Any]:
    agent = sql_context(ctx, ctx.output.parts)
    sql_state = await sql_answer(agent, turn_query(state), state["user_id"])
    ctx.output.extra = agent.extra()
    result = {"rows": None if sql_state.result is None else sql_state.result.row_count, "error": sql_state.error}
    return {"data_result": result, "answered": True}


def data_problem(sql_state: SqlState) -> str | None:
    if sql_state.link is None:
        return "you have no data tables"
    if sql_state.declined is not None:
        return f"the tables cannot answer this: {sql_state.declined}"
    if sql_state.result is None:
        return f"no working query could be built: {sql_state.error or 'unknown error'}"
    return None


async def query_for_hybrid(state: GraphState, ctx: GraphContext) -> dict[str, Any]:
    settings = ctx.deps.settings
    documents_first = read_plan(state).documents_first
    passages = passages_for_sql(ctx.output.sources, settings.hybrid_document_context_characters)
    agent = sql_context(ctx, [])
    try:
        sql_state = await query_data(
            agent, turn_query(state), state["user_id"], passages if documents_first else None, partial=True
        )
    except Exception as error:
        logger.exception("hybrid_part_failed", part="data", thread_id=state["thread_id"])
        return {"data_result": {"error": f"{type(error).__name__}: {error}"}}
    ctx.output.extra = agent.extra()
    if sql_state.result is not None:
        ctx.output.data_table = result_table_text(sql_state.result, settings.sql_summary_rows)
    problem = data_problem(sql_state)
    result = {
        "rows": None if sql_state.result is None else sql_state.result.row_count,
        "used_document_context": documents_first and passages is not None,
        "error": problem,
    }
    return {"data_result": result}


async def sql_node(state: GraphState, runtime: Runtime[GraphContext]) -> dict[str, Any]:
    ctx = runtime.context
    hybrid = is_hybrid(state)
    parent = "rag_node" if hybrid and read_plan(state).documents_first else "planner"
    data = {"query": turn_query(state), "final_answer": not hybrid}
    async with trace_step(ctx.run, "sql_node", data, parent=parent) as step:
        update = await query_for_hybrid(state, ctx) if hybrid else await answer_from_data(state, ctx)
        step.record(**(update["data_result"] or {}))
    return update


def tool_context(state: GraphState, ctx: GraphContext) -> ToolContext:
    return ToolContext(user_id=state["user_id"], session_factory=ctx.deps.session_factory, settings=ctx.deps.settings)


async def run_tool_call(state: GraphState, ctx: GraphContext, call: ToolCallRequest) -> dict[str, Any]:
    result = await ctx.deps.registry.run(call.tool, call.args, tool_context(state, ctx))
    ctx.output.tool_extra = tool_extra(result)
    return result.as_state()


async def choose_and_run_tool(state: GraphState, ctx: GraphContext) -> dict[str, Any]:
    selection = await select_tool(ctx.deps.structured, ctx.deps.registry, turn_query(state))
    if selection.tool is None:
        return {"no_match": True, "reason": selection.reason, "chat_requests": selection.chat_requests}
    outcome = await run_tool_call(state, ctx, ToolCallRequest(tool=selection.tool, args=selection.args))
    return {**outcome, "chat_requests": selection.chat_requests}


async def tool_node(state: GraphState, runtime: Runtime[GraphContext]) -> dict[str, Any]:
    ctx = runtime.context
    call = read_plan(state).tool_call
    data = {"tool_call": None if call is None else call.model_dump()}
    async with trace_step(ctx.run, "tool_node", data, parent="planner") as step:
        result = await run_tool_call(state, ctx, call) if call is not None else await choose_and_run_tool(state, ctx)
        step.record(**result)
    return {"tool_result": result}


def tool_summary(description: str) -> str:
    first_sentence = description.strip().split(". ", 1)[0].rstrip(".")
    if len(first_sentence) <= TOOL_DESCRIPTION_CHARACTERS:
        return first_sentence + "."
    return first_sentence[: TOOL_DESCRIPTION_CHARACTERS - 3].rstrip() + "..."


def tool_lines(tools: list[ToolDescription]) -> str:
    listed = tools[:MAX_LISTED_TOOLS]
    lines = "".join(f"- Tool {tool['name']}: {tool_summary(tool['description'])}\n" for tool in listed)
    hidden = len(tools) - len(listed)
    more = f"- And {hidden} more tools.\n" if hidden > 0 else ""
    return lines + more if lines else NO_TOOLS_LINE


def chat_system_prompt(tools: list[ToolDescription]) -> str:
    return CHAT_SYSTEM_PROMPT + CAPABILITIES_HEADING + UPLOAD_CAPABILITY + tool_lines(tools) + CAPABILITIES_RULE


def chat_messages(state: GraphState, ctx: GraphContext) -> list[ChatMessage]:
    return [
        {"role": "system", "content": chat_system_prompt(ctx.deps.registry.list_for_planner())},
        *ctx.history,
        {"role": "user", "content": state["question"]},
    ]


def rag_handed_off(state: GraphState) -> bool:
    return (state.get("doc_result") or {}).get("handoff") == "chat_node"


def chat_parent(state: GraphState) -> str:
    if rag_handed_off(state):
        return "rag_node"
    if (state.get("tool_result") or {}).get("no_match"):
        return "tool_node"
    return "planner"


async def chat_node(state: GraphState, runtime: Runtime[GraphContext]) -> dict[str, Any]:
    ctx = runtime.context
    async with trace_step(ctx.run, "chat_node", {"tier": CHAT_TIER}, parent=chat_parent(state)) as step:
        requests = await write_answer_text(ctx.deps.gateway, chat_messages(state, ctx), CHAT_TIER, ctx.emit_token)
        step.record(characters=len(ctx.output.text()), chat_requests=requests)
    return {"answered": True}

