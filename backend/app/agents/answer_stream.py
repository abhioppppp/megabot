from collections.abc import AsyncIterable, Awaitable, Callable, Sequence
from typing import Protocol

import structlog

from app.llm.types import ChatMessage, Tier

logger = structlog.get_logger(__name__)

TOOL_CODE_MARKERS: tuple[str, ...] = ("<|tool_call", "<tool_call", "[tool_calls]")
PLAIN_TEXT_REMINDER = (
    "\n\nNo tools can be called now. Write the answer for the user as plain text, using only what is given above. "
    "If that is not enough, say what is missing."
)
TOOL_CODE_MESSAGE = (
    "I couldn't write a proper answer this time: the model replied with internal tool code instead of text. "
    "Please try again, or choose Data to query your tables or Docs to search your documents."
)

EmitText = Callable[[str], Awaitable[None]]


class StreamingGateway(Protocol):
    def chat_stream(self, messages: Sequence[ChatMessage], tier: Tier) -> AsyncIterable[str]: ...


async def close_stream(stream: object) -> None:
    aclose = getattr(stream, "aclose", None)
    if aclose is not None:
        await aclose()


def is_tool_code(text: str) -> bool:
    return text.lstrip().lower().startswith(TOOL_CODE_MARKERS)


def may_become_tool_code(text: str) -> bool:
    start = text.lstrip().lower()
    return any(marker.startswith(start) for marker in TOOL_CODE_MARKERS)


def with_plain_text_reminder(messages: Sequence[ChatMessage]) -> list[ChatMessage]:
    *earlier, last = messages
    reminded: ChatMessage = {"role": last["role"], "content": last["content"] + PLAIN_TEXT_REMINDER}
    return [*earlier, reminded]


async def emit_unless_tool_code(deltas: AsyncIterable[str], emit: EmitText) -> bool:
    held = ""
    releasing = False
    iterator = aiter(deltas)
    try:
        async for delta in iterator:
            if releasing:
                await emit(delta)
                continue
            held += delta
            if is_tool_code(held):
                return False
            if not may_become_tool_code(held):
                releasing = True
                await emit(held)
    finally:
        await close_stream(iterator)
    if held and not releasing:
        await emit(held)
    return True


async def write_answer_text(
    gateway: StreamingGateway, messages: Sequence[ChatMessage], tier: Tier, emit: EmitText
) -> int:
    if await emit_unless_tool_code(gateway.chat_stream(messages, tier), emit):
        return 1
    logger.warning("answer_was_tool_code", tier=tier)
    if not await emit_unless_tool_code(gateway.chat_stream(with_plain_text_reminder(messages), tier), emit):
        await emit(TOOL_CODE_MESSAGE)
    return 2
