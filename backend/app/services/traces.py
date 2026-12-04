from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Message
from app.models import TraceEvent as TraceEventRecord
from app.models.base import insertion_order
from app.schemas.traces import StoredTraceEvent
from app.services.threads import thread_messages_statement

STREAMED_ONLY_TYPES = ("token",)


async def find_thread_message(session: AsyncSession, user_id: str, thread_id: str, message_id: str) -> Message | None:
    statement = thread_messages_statement(user_id, thread_id).where(Message.id == message_id)
    return await session.scalar(statement)


async def run_id_for(session: AsyncSession, user_id: str, thread_id: str, message: Message) -> str | None:
    if message.role == "user":
        return message.id
    position = await session.scalar(select(insertion_order(Message)).where(Message.id == message.id))
    if position is None:
        return None
    statement = (
        thread_messages_statement(user_id, thread_id)
        .where(Message.role == "user", insertion_order(Message) < position)
        .order_by(insertion_order(Message).desc())
        .limit(1)
    )
    question = await session.scalar(statement)
    return None if question is None else question.id


async def load_run_events(session: AsyncSession, thread_id: str, run_id: str) -> Sequence[TraceEventRecord]:
    statement = (
        select(TraceEventRecord)
        .where(
            TraceEventRecord.thread_id == thread_id,
            TraceEventRecord.message_id == run_id,
            TraceEventRecord.type.not_in(STREAMED_ONLY_TYPES),
        )
        .order_by(TraceEventRecord.seq)
    )
    return (await session.scalars(statement)).all()


def to_stored_event(record: TraceEventRecord) -> StoredTraceEvent:
    return StoredTraceEvent(seq=record.seq, type=record.type, payload=record.payload, created_at=record.created_at)
