from collections.abc import Sequence

from sqlalchemy import Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.scoping import scoped_select
from app.llm.types import to_message_role
from app.models import Message, Thread
from app.models.base import insertion_order
from app.schemas.threads import (
    Citation,
    MessageResponse,
    ThreadResponse,
)
from app.services.message_extra import unpack_extra

THREAD_TITLE_LENGTH = 50


def thread_title_from(content: str) -> str:
    return " ".join(content.split())[:THREAD_TITLE_LENGTH]


def to_thread_response(thread: Thread) -> ThreadResponse:
    return ThreadResponse(id=thread.id, title=thread.title, created_at=thread.created_at)


def to_message_response(message: Message) -> MessageResponse:
    extra, tool = unpack_extra(message.extra)
    return MessageResponse(
        id=message.id,
        role=to_message_role(message.role),
        content=message.content,
        citations=[Citation.model_validate(item) for item in message.citations or []],
        extra=extra,
        tool=tool,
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
