from pydantic import BaseModel, Field

from app.agents.tools.registry import ToolOutput, ToolRegistry

ECHO_DESCRIPTION = "Repeats the given text back unchanged. Use it only when the user explicitly asks to echo text."


class EchoInput(BaseModel):
    text: str = Field(min_length=1, max_length=2000, description="The exact text to repeat")


async def echo(args: EchoInput) -> ToolOutput:
    return {"text": args.text}


def register_echo(registry: ToolRegistry) -> None:
    registry.register("echo", ECHO_DESCRIPTION, EchoInput, echo)


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    register_echo(registry)
    return registry
