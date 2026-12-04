import pytest
from pydantic import BaseModel, Field

from app.agents.tools.echo import EchoInput, build_default_registry
from app.agents.tools.registry import (
    ToolArgumentsError,
    ToolOutput,
    ToolRegistry,
    UnknownToolError,
)


class AddInput(BaseModel):
    a: int
    b: int = Field(ge=0)


def recording_registry() -> tuple[ToolRegistry, list[AddInput]]:
    registry = ToolRegistry()
    received: list[AddInput] = []

    async def add(args: AddInput) -> ToolOutput:
        received.append(args)
        return {"sum": args.a + args.b}

    registry.register("add", "Adds two integers.", AddInput, add)
    return registry, received


def test_list_for_planner_exports_each_tools_json_schema() -> None:
    registry, _ = recording_registry()

    [described] = registry.list_for_planner()

    assert described["name"] == "add"
    assert described["description"] == "Adds two integers."
    assert described["input_schema"] == AddInput.model_json_schema()
    assert described["input_schema"]["required"] == ["a", "b"]


async def test_valid_arguments_are_validated_then_passed_to_the_handler() -> None:
    registry, received = recording_registry()

    result = await registry.run("add", {"a": "2", "b": 3})

    assert result.output == {"sum": 5}
    assert result.args == {"a": 2, "b": 3}
    assert received == [AddInput(a=2, b=3)]


@pytest.mark.parametrize("args", [{}, {"a": "two", "b": 1}, {"a": 1, "b": -1}])
async def test_invalid_arguments_are_rejected_before_the_handler_runs(args: dict[str, object]) -> None:
    registry, received = recording_registry()

    with pytest.raises(ToolArgumentsError):
        await registry.run("add", args)

    assert received == []


async def test_unknown_tools_are_rejected() -> None:
    registry, _ = recording_registry()

    with pytest.raises(UnknownToolError):
        await registry.run("delete_everything", {})


def test_tool_names_must_be_unique() -> None:
    registry, _ = recording_registry()

    async def other(args: AddInput) -> ToolOutput:
        return {}

    with pytest.raises(ValueError, match="already registered"):
        registry.register("add", "Another add.", AddInput, other)


async def test_default_registry_has_only_the_echo_placeholder() -> None:
    registry = build_default_registry()

    result = await registry.run("echo", {"text": "hello"})

    spec = registry.get("echo")
    assert registry.names() == ["echo"]
    assert result.output == {"text": "hello"}
    assert spec is not None and spec.input_model is EchoInput
    assert spec.spends_llm is False
