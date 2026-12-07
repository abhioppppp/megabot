import asyncio
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import BaseModel, Field

from app.agents.tools.registry import (
    ToolArgumentsError,
    ToolContext,
    ToolError,
    ToolOutput,
    ToolRegistry,
    UnknownToolError,
    cap_output,
)
from tests.conftest import build_test_settings


class AddInput(BaseModel):
    a: int
    b: int = Field(ge=0)


class NoInput(BaseModel):
    pass


def context(tmp_path: Path) -> ToolContext:
    return ToolContext(user_id="user-a", session_factory=cast(Any, None), settings=build_test_settings(tmp_path))


def recording_registry(timeout_seconds: float = 8.0) -> tuple[ToolRegistry, list[AddInput]]:
    registry = ToolRegistry(timeout_seconds=timeout_seconds)
    received: list[AddInput] = []

    async def add(args: AddInput, context: ToolContext) -> ToolOutput:
        received.append(args)
        return {"sum": args.a + args.b}

    registry.register("add", "Adds two integers.", AddInput, add, examples=("add 2 and 3",))
    return registry, received


def test_list_for_planner_exports_each_tools_json_schema_and_examples() -> None:
    registry, _ = recording_registry()

    [described] = registry.list_for_planner()

    assert described["name"] == "add"
    assert described["description"] == "Adds two integers."
    assert described["input_schema"] == AddInput.model_json_schema()
    assert described["input_schema"]["required"] == ["a", "b"]
    assert described["examples"] == ["add 2 and 3"]


async def test_valid_arguments_are_validated_then_passed_to_the_handler(tmp_path: Path) -> None:
    registry, received = recording_registry()

    result = await registry.run("add", {"a": "2", "b": 3}, context(tmp_path))

    assert result.output == {"sum": 5}
    assert result.args == {"a": 2, "b": 3}
    assert received == [AddInput(a=2, b=3)]
    assert result.as_state()["output"] == {"sum": 5}
    assert result.elapsed_ms >= 0


@pytest.mark.parametrize("args", [{}, {"a": "two", "b": 1}, {"a": 1, "b": -1}])
async def test_invalid_arguments_become_an_error_result_before_the_handler_runs(
    args: dict[str, object], tmp_path: Path
) -> None:
    registry, received = recording_registry()

    result = await registry.run("add", args, context(tmp_path))

    assert received == []
    assert result.error is not None and "output" not in result.as_state()
    with pytest.raises(ToolArgumentsError):
        registry.validate_call("add", args)


async def test_unknown_tools_become_an_error_result(tmp_path: Path) -> None:
    registry, _ = recording_registry()

    result = await registry.run("delete_everything", {}, context(tmp_path))

    assert result.error == "No tool named delete_everything is registered"
    with pytest.raises(UnknownToolError):
        registry.validate_call("delete_everything", {})


def test_tool_names_must_be_unique() -> None:
    registry, _ = recording_registry()

    async def other(args: AddInput, context: ToolContext) -> ToolOutput:
        return {}

    with pytest.raises(ValueError, match="already registered"):
        registry.register("add", "Another add.", AddInput, other)


async def test_a_slow_tool_times_out_without_raising(tmp_path: Path) -> None:
    registry = ToolRegistry(timeout_seconds=0.05)

    async def slow(args: NoInput, context: ToolContext) -> ToolOutput:
        await asyncio.sleep(5)
        return {}

    registry.register("slow", "Sleeps.", NoInput, slow)

    result = await registry.run("slow", {}, context(tmp_path))

    assert result.timed_out
    assert result.error is not None and "longer than 0.05 seconds" in result.error
    assert result.as_state()["timed_out"] is True


async def test_tool_errors_and_crashes_become_error_results(tmp_path: Path) -> None:
    registry = ToolRegistry()

    async def refuses(args: NoInput, context: ToolContext) -> ToolOutput:
        raise ToolError("no such table")

    async def crashes(args: NoInput, context: ToolContext) -> ToolOutput:
        raise RuntimeError("boom")

    registry.register("refuses", "Refuses.", NoInput, refuses)
    registry.register("crashes", "Crashes.", NoInput, crashes)

    refused = await registry.run("refuses", {}, context(tmp_path))
    crashed = await registry.run("crashes", {}, context(tmp_path))

    assert refused.error == "no such table"
    assert crashed.error == "RuntimeError: boom"


async def test_long_output_is_capped_and_marked_truncated(tmp_path: Path) -> None:
    registry = ToolRegistry(max_output_characters=300)

    async def chatty(args: NoInput, context: ToolContext) -> ToolOutput:
        return {"text": "x" * 5000, "items": list(range(1000))}

    registry.register("chatty", "Talks a lot.", NoInput, chatty)

    result = await registry.run("chatty", {}, context(tmp_path))

    assert result.truncated
    assert result.output is not None and len(str(result.output)) <= 400


def test_cap_output_leaves_small_output_alone() -> None:
    assert cap_output({"result": 1260}, 4000) == ({"result": 1260}, False)
