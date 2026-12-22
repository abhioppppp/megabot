from dataclasses import dataclass, replace

from app.agents.critic import CriticVerdict, critique, stricter_instruction
from app.agents.graph.runtime import GraphContext
from app.agents.rag import RagContext, RagState, gather_sources, generate
from app.agents.trace import trace_step


@dataclass(frozen=True)
class AnsweredFromDocuments:
    agent: RagContext
    state: RagState


async def reset_answer(ctx: GraphContext, reason: str) -> None:
    ctx.output.parts.clear()
    await ctx.run.emit("answer_reset", {"reason": reason})


def deeper_agent(agent: RagContext, multiplier: int) -> RagContext:
    settings = agent.deps.settings
    deeper = settings.model_copy(
        update={
            "rag_search_k": settings.rag_search_k * multiplier,
            "rag_top_n": settings.rag_top_n * multiplier,
            "rag_context_tokens": settings.rag_context_tokens * multiplier,
            "graph_normal_slots": settings.graph_normal_slots * multiplier,
            "graph_slots": settings.graph_slots * multiplier,
        }
    )
    return RagContext(run=agent.run, deps=replace(agent.deps, settings=deeper), history=agent.history, parts=agent.parts)


async def regenerate_deeper(answered: AnsweredFromDocuments, ctx: GraphContext) -> AnsweredFromDocuments:
    previous = answered.state
    agent = deeper_agent(answered.agent, ctx.deps.settings.critic_retrieval_multiplier)
    rag_state = await gather_sources(
        agent, previous.query, previous.user_id, previous.document_ids, previous.multi_hop_hint
    )
    if rag_state.no_sources_reason is not None or not rag_state.sources:
        agent.state = rag_state = previous
    await generate(agent, rag_state)
    return AnsweredFromDocuments(agent, rag_state)


async def regenerate_stricter(answered: AnsweredFromDocuments, verdict: CriticVerdict) -> AnsweredFromDocuments:
    await generate(answered.agent, answered.state, stricter_instruction(verdict))
    return answered


async def retry_answer(
    ctx: GraphContext, answered: AnsweredFromDocuments, verdict: CriticVerdict, attempt: int
) -> AnsweredFromDocuments:
    strategy = ctx.deps.settings.critic_retry_strategy
    data = {"attempt": attempt, "strategy": strategy, "unsupported_claims": verdict.claims()}
    async with trace_step(ctx.run, "critic_retry", data) as step:
        await reset_answer(ctx, "critic_retry")
        if strategy == "deeper_retrieval":
            retried = await regenerate_deeper(answered, ctx)
        else:
            retried = await regenerate_stricter(answered, verdict)
        step.record(sources=len(retried.state.sources), chat_requests=1)
    return retried


async def review_answer(ctx: GraphContext, answered: AnsweredFromDocuments, question: str) -> AnsweredFromDocuments:
    settings = ctx.deps.settings
    retries = 0
    while True:
        verdict = await critique(
            ctx.run, ctx.deps.structured, question, ctx.output.text(), answered.state.sources, retries + 1
        )
        ctx.output.critic_grounded = None if verdict is None else verdict.grounded
        if verdict is None or verdict.grounded or retries >= settings.critic_max_retries:
            return answered
        retries += 1
        answered = await retry_answer(ctx, answered, verdict, retries)
        if retries >= settings.critic_max_retries:
            ctx.output.critic_grounded = False
            return answered
