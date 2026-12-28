from collections.abc import AsyncIterator, Sequence

import pytest

from app.agents.answer_stream import (
    PLAIN_TEXT_REMINDER,
    TOOL_CODE_MESSAGE,
    write_answer_text,
)
from app.llm.types import ChatMessage, Tier

TOOL_CODE = [
    "<|tool",
    '_call|>[query_table(table_name="ds_3493793c05bc_1", ',
    'filters={"annual_salary_usd": 200000})]<|tool_call|>',
]
MESSAGES: list[ChatMessage] = [
    {"role": "system", "content": "Answer."},
    {"role": "user", "content": "Which presidents earned 200,000?"},
]


class ScriptedStreams:
    def __init__(self, *replies: list[str]) -> None:
        self.replies = list(replies)
        self.prompts: list[list[ChatMessage]] = []
        self.closed = 0

    def chat_stream(self, messages: Sequence[ChatMessage], tier: Tier) -> AsyncIterator[str]:
        self.prompts.append(list(messages))
        return self._stream(self.replies.pop(0))

    async def _stream(self, deltas: list[str]) -> AsyncIterator[str]:
        try:
            for delta in deltas:
                yield delta
        finally:
            self.closed += 1


async def written(gateway: ScriptedStreams) -> tuple[list[str], int]:
    shown: list[str] = []

    async def emit(text: str) -> None:
        shown.append(text)

    return shown, await write_answer_text(gateway, MESSAGES, "answer", emit)


async def test_a_normal_answer_is_streamed_as_it_arrives() -> None:
    gateway = ScriptedStreams(["Nixon", ", Reagan", " and Clinton."])

    assert await written(gateway) == (["Nixon", ", Reagan", " and Clinton."], 1)
    assert gateway.closed == 1


async def test_tool_code_is_never_shown_and_the_answer_is_asked_for_once_more() -> None:
    gateway = ScriptedStreams(TOOL_CODE, ["Nixon, Reagan and Clinton."])

    assert await written(gateway) == (["Nixon, Reagan and Clinton."], 2)
    assert gateway.prompts[1][-1]["content"].endswith(PLAIN_TEXT_REMINDER)
    assert MESSAGES[-1]["content"] == "Which presidents earned 200,000?"
    assert gateway.closed == 2


async def test_tool_code_twice_shows_a_clear_message() -> None:
    gateway = ScriptedStreams(TOOL_CODE, ["\n[TOOL_CALLS] [{}]"])

    assert await written(gateway) == ([TOOL_CODE_MESSAGE], 2)


@pytest.mark.parametrize(
    "deltas", [["<", "b>Bold</b> text"], ["<"], ["  ", "Hello"], ["A `<|tool_call|>` marker starts a tool call."]]
)
async def test_text_that_only_resembles_tool_code_is_kept(deltas: list[str]) -> None:
    shown, requests = await written(ScriptedStreams(deltas))

    assert "".join(shown) == "".join(deltas)
    assert requests == 1
