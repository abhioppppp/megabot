import asyncio
import sqlite3
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field

import pytest

from app.agents.events import StreamEvent
from app.core.config import Settings
from app.db.session import build_engine, build_session_factory
from app.llm.types import ChatMessage, Tier
from app.models import Message, Thread, User
from app.services.chat import ActiveRuns, launch_chat_run


@dataclass
class HangingGateway:
    first_token: str = "Partial answer"
    upstream_closed: asyncio.Event = field(default_factory=asyncio.Event)

    def chat_stream(self, messages: Sequence[ChatMessage], tier: Tier) -> AsyncIterator[str]:
        return self._deltas()

    async def _deltas(self) -> AsyncIterator[str]:
        try:
            yield self.first_token
            await asyncio.Event().wait()
        finally:
            self.upstream_closed.set()


async def seed_thread(settings: Settings) -> tuple[str, str]:
    engine = build_engine(settings.app_db_path)
    try:
        async with build_session_factory(engine)() as session:
            user = User(email="alice@example.com")
            session.add(user)
            await session.flush()
            thread = Thread(user_id=user.id)
            session.add(thread)
            await session.flush()
            message = Message(thread_id=thread.id, role="user", content="Question")
            session.add(message)
            await session.commit()
            return thread.id, message.id
    finally:
        await engine.dispose()


async def drain(queue: asyncio.Queue[StreamEvent | None]) -> list[StreamEvent]:
    events: list[StreamEvent] = []
    while (event := await queue.get()) is not None:
        events.append(event)
    return events


async def test_cancelling_a_run_closes_upstream_and_keeps_partial_reply(
    migrated_settings: Settings,
) -> None:
    thread_id, user_message_id = await seed_thread(migrated_settings)
    engine = build_engine(migrated_settings.app_db_path)
    gateway = HangingGateway()
    active_runs = ActiveRuns()
    assert active_runs.claim(thread_id)
    try:
        run = await launch_chat_run(
            thread_id=thread_id,
            user_message_id=user_message_id,
            prompt=[{"role": "user", "content": "Question"}],
            gateway=gateway,
            session_factory=build_session_factory(engine),
            settings=migrated_settings,
            active_runs=active_runs,
        )
        first = await asyncio.wait_for(run.queue.get(), timeout=5)
        assert first is not None and first.type == "token"

        run.task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run.task

        remaining = await asyncio.wait_for(drain(run.queue), timeout=5)
        assert gateway.upstream_closed.is_set()
        assert [event.type for event in remaining] == ["message_saved", "done"]
        assert not active_runs.is_running(thread_id)
    finally:
        await engine.dispose()

    with sqlite3.connect(migrated_settings.app_db_path) as connection:
        contents = connection.execute(
            "SELECT role, content FROM messages WHERE thread_id = ? ORDER BY created_at", (thread_id,)
        ).fetchall()
    assert contents == [("user", "Question"), ("assistant", "Partial answer")]
