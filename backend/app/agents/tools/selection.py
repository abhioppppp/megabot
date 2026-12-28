import json
from typing import Any

from pydantic import BaseModel, Field

from app.agents.rag import StructuredGateway
from app.agents.tools.registry import ToolRegistry
from app.llm.types import ChatMessage, Tier

SELECTION_TIER: Tier = "router"
NO_TOOL_REASON = "no registered tool fits the question"

SELECTION_PROMPT = (
    "Choose the one tool below that does what the user asks and fill its arguments so they match the tool's "
    "input schema exactly. If no tool fits, set tool to null and explain why in reason.\n\nTools:\n"
)


class ToolChoice(BaseModel):
    tool: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""


class ToolSelection(BaseModel):
    tool: str | None
    args: dict[str, Any]
    reason: str
    chat_requests: int


def tool_lines(registry: ToolRegistry) -> str:
    return "\n".join(
        f"- {tool['name']}: {tool['description']} Input schema: {json.dumps(tool['input_schema'], separators=(',', ':'))}"
        for tool in registry.list_for_planner()
    )


def selection_messages(question: str, registry: ToolRegistry) -> list[ChatMessage]:
    return [
        {"role": "system", "content": SELECTION_PROMPT + tool_lines(registry)},
        {"role": "user", "content": question},
    ]


async def select_tool(gateway: StructuredGateway, registry: ToolRegistry, question: str) -> ToolSelection:
    if registry.is_empty():
        return ToolSelection(tool=None, args={}, reason="no tools are registered", chat_requests=0)
    result = await gateway.generate_structured(ToolChoice, selection_messages(question, registry), SELECTION_TIER)
    choice = result.value
    reason = choice.reason if choice.tool is not None else choice.reason or NO_TOOL_REASON
    return ToolSelection(tool=choice.tool, args=choice.args, reason=reason, chat_requests=len(result.calls))
