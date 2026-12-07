from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.tools.registry import ToolContext, ToolOutput, ToolRegistry
from app.core.config import Settings

ECHO_DESCRIPTION = "Repeats the given text back unchanged. Use it only when the user explicitly asks to echo text."


class EchoInput(BaseModel):
    text: str = Field(min_length=1, max_length=2000, description="The exact text to repeat")


async def echo(args: EchoInput, context: ToolContext) -> ToolOutput:
    return {"text": args.text}


def build_echo_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register("echo", ECHO_DESCRIPTION, EchoInput, echo, examples=("echo hello back to me",))
    return registry


def tool_context(
    settings: Settings, session_factory: async_sessionmaker[AsyncSession], user_id: str = "user-a"
) -> ToolContext:
    return ToolContext(user_id=user_id, session_factory=session_factory, settings=settings)
