from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.sql import PlannerGateway
from app.agents.trace import TraceEmitter, trace_step
from app.core.config import Settings
from app.llm.errors import LLMError
from app.llm.types import ChatMessage, Tier, to_message_role
from app.models import Message, Thread
from app.models.base import insertion_order
from app.services.threads import count_messages

SUMMARY_TIER: Tier = "router"
SUMMARY_MAX_CHARACTERS = 2000
SUMMARY_MESSAGE_CHARACTERS = 1500
SUMMARY_HEADER = "Summary of the earlier conversation:"

SUMMARY_PROMPT = (
    "You maintain a running summary of a conversation between a user and GenWorksBot. Merge the previous "
    "summary with the new messages into one short summary of at most 150 words. Keep names, numbers, "
    "decisions, open questions and what the user is working on. Write plain sentences without a title."
)


@dataclass(frozen=True)
class SummaryPlan:
    previous_summary: str | None
    messages: list[Message]
    summarize_until: int


def last_trigger_count(summarized_count: int, keep_recent: int) -> int:
    return summarized_count + keep_recent if summarized_count > 0 else 0


def should_summarize(total: int, summarized_count: int, settings: Settings) -> bool:
    if total - last_trigger_count(summarized_count, settings.summary_keep_recent) < settings.summary_every:
        return False
    return total - settings.summary_keep_recent > summarized_count


def summary_messages(previous_summary: str | None, messages: Sequence[Message]) -> list[ChatMessage]:
    transcript = "\n".join(
        f"{message.role}: {message.content[:SUMMARY_MESSAGE_CHARACTERS]}" for message in messages
    )
    previous = previous_summary or "(none yet)"
    return [
        {"role": "system", "content": SUMMARY_PROMPT},
        {"role": "user", "content": f"Previous summary:\n{previous}\n\nNew messages:\n{transcript}"},
    ]


def summary_history_message(summary: str) -> ChatMessage:
    return {"role": "system", "content": f"{SUMMARY_HEADER}\n{summary}"}


def history_with_summary(thread: Thread, total: int, recent: Sequence[Message]) -> list[ChatMessage]:
    first_recent_position = total - len(recent)
    skip = max(0, thread.summarized_count - first_recent_position)
    unsummarized: list[ChatMessage] = [
        {"role": to_message_role(message.role), "content": message.content} for message in recent[skip:]
    ]
    if not thread.summary:
        return unsummarized
    return [summary_history_message(thread.summary), *unsummarized]


async def ordered_messages(session: AsyncSession, thread_id: str, start: int, stop: int) -> list[Message]:
    statement = (
        select(Message)
        .where(Message.thread_id == thread_id)
        .order_by(Message.created_at, insertion_order(Message))
        .offset(start)
        .limit(stop - start)
    )
    return list((await session.scalars(statement)).all())


async def plan_summary(session: AsyncSession, thread: Thread, total: int, settings: Settings) -> SummaryPlan | None:
    if not should_summarize(total, thread.summarized_count, settings):
        return None
    until = total - settings.summary_keep_recent
    messages = await ordered_messages(session, thread.id, thread.summarized_count, until)
    return SummaryPlan(previous_summary=thread.summary, messages=messages, summarize_until=until)


async def save_summary(
    session_factory: async_sessionmaker[AsyncSession], thread_id: str, summary: str, summarized_count: int
) -> None:
    async with session_factory() as session:
        thread = await session.get(Thread, thread_id)
        if thread is None:
            return
        thread.summary = summary
        thread.summarized_count = summarized_count
        await session.commit()


async def write_summary(run: TraceEmitter, gateway: PlannerGateway, plan: SummaryPlan) -> str | None:
    data = {"messages": len(plan.messages), "had_summary": plan.previous_summary is not None}
    async with trace_step(run, "summary_memory", data) as step:
        try:
            result = await gateway.chat(summary_messages(plan.previous_summary, plan.messages), SUMMARY_TIER)
        except LLMError as error:
            step.record(skipped=f"the summary could not be written: {error}", chat_requests=None)
            return None
        summary = result.text.strip()[:SUMMARY_MAX_CHARACTERS]
        step.record(model=result.model, summarized_until=plan.summarize_until, characters=len(summary), chat_requests=1)
        return summary or None


async def update_thread_summary(
    run: TraceEmitter,
    gateway: PlannerGateway,
    session_factory: async_sessionmaker[AsyncSession],
    thread_id: str,
    settings: Settings,
) -> None:
    async with session_factory() as session:
        thread = await session.get(Thread, thread_id)
        if thread is None:
            return
        total = await count_messages(session, thread_id)
        plan = await plan_summary(session, thread, total, settings)
    if plan is None or not plan.messages:
        return
    summary = await write_summary(run, gateway, plan)
    if summary is not None:
        await save_summary(session_factory, thread_id, summary, plan.summarize_until)
