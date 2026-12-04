from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypedDict, cast

from pydantic import BaseModel, ValidationError

ToolOutput = dict[str, Any]
ToolHandler = Callable[[Any], Awaitable[ToolOutput]]
MAX_ERROR_CHARACTERS = 500


class ToolDescription(TypedDict):
    name: str
    description: str
    input_schema: dict[str, Any]


class UnknownToolError(Exception):
    pass


class ToolArgumentsError(Exception):
    pass


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: ToolHandler
    spends_llm: bool = False

    def describe(self) -> ToolDescription:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_model.model_json_schema(),
        }


@dataclass(frozen=True)
class ToolResult:
    tool: str
    args: dict[str, Any]
    output: ToolOutput

    def as_state(self) -> dict[str, Any]:
        return {"tool": self.tool, "args": self.args, "output": self.output}


def short_validation_error(error: ValidationError) -> str:
    problems = [f"{'.'.join(str(part) for part in item['loc']) or 'args'}: {item['msg']}" for item in error.errors()]
    return "; ".join(problems)[:MAX_ERROR_CHARACTERS]


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register[InputT: BaseModel](
        self,
        name: str,
        description: str,
        input_model: type[InputT],
        handler: Callable[[InputT], Awaitable[ToolOutput]],
        spends_llm: bool = False,
    ) -> ToolSpec:
        if name in self._tools:
            raise ValueError(f"A tool named {name} is already registered")
        spec = ToolSpec(name, description, input_model, cast(ToolHandler, handler), spends_llm)
        self._tools[name] = spec
        return spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def is_empty(self) -> bool:
        return not self._tools

    def list_for_planner(self) -> list[ToolDescription]:
        return [spec.describe() for spec in self._tools.values()]

    def validate_call(self, name: str, args: dict[str, Any]) -> BaseModel:
        spec = self._tools.get(name)
        if spec is None:
            raise UnknownToolError(f"No tool named {name} is registered")
        try:
            return spec.input_model.model_validate(args)
        except ValidationError as error:
            raise ToolArgumentsError(short_validation_error(error)) from error

    async def run(self, name: str, args: dict[str, Any]) -> ToolResult:
        validated = self.validate_call(name, args)
        spec = self._tools[name]
        output = await spec.handler(validated)
        return ToolResult(tool=name, args=validated.model_dump(mode="json"), output=output)
