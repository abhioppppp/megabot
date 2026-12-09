from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.scoping import scoped_select
from app.llm.types import to_message_role
from app.models import Message, Thread, TraceEvent
from app.models.base import insertion_order, utc_now
from app.schemas.threads import (
    Citation,
    MessageFeedback,
    MessageResponse,
    ThreadResponse,
)
from app.services.message_extra import unpack_extra

THREAD_TITLE_LENGTH = 50


def thread_title_from(content: str) -> str:
    return " ".join(content.split())[:THREAD_TITLE_LENGTH]


def to_thread_response(thread: Thread) -> ThreadResponse:
    return ThreadResponse(
        id=thread.id, title=thread.title, pinned_at=thread.pinned_at, created_at=thread.created_at
    )


def to_feedback(value: str | None) -> MessageFeedback | None:
    if value == "up":
        return "up"
    if value == "down":
        return "down"
    return None


def to_message_response(message: Message) -> MessageResponse:
    extra, tool = unpack_extra(message.extra)
    return MessageResponse(
        id=message.id,
        role=to_message_role(message.role),
        content=message.content,
        citations=[Citation.model_validate(item) for item in message.citations or []],
        extra=extra,
        tool=tool,
        feedback=to_feedback(message.feedback),
        created_at=message.created_at,
    )


async def list_threads(session: AsyncSession, user_id: str) -> Sequence[Thread]:
    statement = scoped_select(Thread, user_id).order_by(
        Thread.created_at.desc(), insertion_order(Thread).desc()
    )
    return (await session.scalars(statement)).all()


async def create_thread(session: AsyncSession, user_id: str) -> Thread:
    thread = Thread(user_id=user_id)
    session.add(thread)
    await session.commit()
    return thread


async def find_thread(session: AsyncSession, user_id: str, thread_id: str) -> Thread | None:
    return await session.scalar(scoped_select(Thread, user_id).where(Thread.id == thread_id))


def next_pinned_at(thread: Thread, pinned: bool) -> datetime | None:
    if not pinned:
        return None
    return thread.pinned_at or utc_now()


async def update_thread(
    session: AsyncSession, thread: Thread, title: str | None, pinned: bool | None
) -> Thread:
    if title is not None:
        thread.title = title
    if pinned is not None:
        thread.pinned_at = next_pinned_at(thread, pinned)
    await session.commit()
    return thread


async def delete_thread(session: AsyncSession, user_id: str, thread_id: str) -> bool:
    result = await session.execute(
        delete(Thread).where(Thread.id == thread_id, Thread.user_id == user_id)
    )
    await session.commit()
    return bool(getattr(result, "rowcount", 0))


def thread_messages_statement(user_id: str, thread_id: str) -> Select[Message]:
    return (
        select(Message)
        .join(Thread, Thread.id == Message.thread_id)
        .where(Thread.id == thread_id, Thread.user_id == user_id)
    )


async def list_messages(session: AsyncSession, user_id: str, thread_id: str) -> Sequence[Message]:
    statement = thread_messages_statement(user_id, thread_id).order_by(
        Message.created_at, insertion_order(Message)
    )
    return (await session.scalars(statement)).all()


async def recent_messages(
    session: AsyncSession, user_id: str, thread_id: str, limit: int
) -> list[Message]:
    statement = (
        thread_messages_statement(user_id, thread_id)
        .order_by(Message.created_at.desc(), insertion_order(Message).desc())
        .limit(limit)
    )
    newest_first = (await session.scalars(statement)).all()
    return list(reversed(newest_first))


async def count_messages(session: AsyncSession, thread_id: str) -> int:
    count = await session.scalar(
        select(func.count()).select_from(Message).where(Message.thread_id == thread_id)
    )
    return count or 0


async def add_user_message(session: AsyncSession, thread: Thread, content: str) -> Message:
    if await count_messages(session, thread.id) == 0:
        thread.title = thread_title_from(content) or thread.title
    message = Message(thread_id=thread.id, role="user", content=content)
    session.add(message)
    await session.commit()
    return message


async def find_message(session: AsyncSession, user_id: str, thread_id: str, message_id: str) -> Message | None:
    return await session.scalar(thread_messages_statement(user_id, thread_id).where(Message.id == message_id))


async def set_feedback(session: AsyncSession, message: Message, value: MessageFeedback | None) -> Message:
    message.feedback = value
    await session.commit()
    return message


async def last_user_message(session: AsyncSession, user_id: str, thread_id: str) -> Message | None:
    statement = (
        thread_messages_statement(user_id, thread_id)
        .where(Message.role == "user")
        .order_by(insertion_order(Message).desc())
        .limit(1)
    )
    return await session.scalar(statement)


async def message_position(session: AsyncSession, message: Message) -> int | None:
    return await session.scalar(select(insertion_order(Message)).where(Message.id == message.id))


async def discard_reply_to(session: AsyncSession, question: Message) -> None:
    position = await message_position(session, question)
    if position is None:
        return
    await session.execute(
        delete(Message).where(Message.thread_id == question.thread_id, insertion_order(Message) > position)
    )
    await session.execute(
        delete(TraceEvent).where(TraceEvent.thread_id == question.thread_id, TraceEvent.message_id == question.id)
    )
    await session.commit()
