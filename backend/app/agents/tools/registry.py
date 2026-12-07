import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, TypedDict, cast

import structlog
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings

ToolOutput = dict[str, Any]
MAX_ERROR_CHARACTERS = 500
DEFAULT_TIMEOUT_SECONDS = 8.0
DEFAULT_MAX_OUTPUT_CHARACTERS = 4000
TRUNCATION_MARK = "…"
MIN_TEXT_LIMIT = 40
MIN_LIST_LIMIT = 1
START_LIST_LIMIT = 200

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class ToolContext:
    user_id: str
    session_factory: async_sessionmaker[AsyncSession]
    settings: Settings


ToolHandler = Callable[[Any, ToolContext], Awaitable[ToolOutput]]


class ToolDescription(TypedDict):
    name: str
    description: str
    input_schema: dict[str, Any]
    examples: list[str]


class UnknownToolError(Exception):
    pass


class ToolArgumentsError(Exception):
    pass


class ToolError(Exception):
    pass


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: ToolHandler
    spends_llm: bool = False
    examples: tuple[str, ...] = ()

    def describe(self) -> ToolDescription:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_model.model_json_schema(),
            "examples": list(self.examples),
        }


@dataclass(frozen=True)
class ToolResult:
    tool: str
    args: dict[str, Any]
    output: ToolOutput | None = None
    error: str | None = None
    elapsed_ms: int = 0
    timed_out: bool = False
    truncated: bool = False

    @property
    def succeeded(self) -> bool:
        return self.error is None and self.output is not None

    def as_state(self) -> dict[str, Any]:
        state: dict[str, Any] = {"tool": self.tool, "args": self.args, "elapsed_ms": self.elapsed_ms}
        if self.succeeded:
            state["output"] = self.output
            state["truncated"] = self.truncated
        else:
            state["error"] = self.error
            state["timed_out"] = self.timed_out
        return state


def short_validation_error(error: ValidationError) -> str:
    problems = [f"{'.'.join(str(part) for part in item['loc']) or 'args'}: {item['msg']}" for item in error.errors()]
    return "; ".join(problems)[:MAX_ERROR_CHARACTERS]


def json_size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str))


def shorten(value: Any, text_limit: int, list_limit: int) -> Any:
    if isinstance(value, str):
        return value if len(value) <= text_limit else value[:text_limit] + TRUNCATION_MARK
    if isinstance(value, bool | int | float) or value is None:
        return value
    if isinstance(value, list | tuple):
        return [shorten(item, text_limit, list_limit) for item in list(value)[:list_limit]]
    if isinstance(value, dict):
        return {str(key): shorten(item, text_limit, list_limit) for key, item in value.items()}
    return shorten(str(value), text_limit, list_limit)


def cap_output(output: ToolOutput, max_characters: int) -> tuple[ToolOutput, bool]:
    if json_size(output) <= max_characters:
        return output, False
    text_limit, list_limit = max_characters, START_LIST_LIMIT
    while text_limit >= MIN_TEXT_LIMIT:
        shortened = cast(ToolOutput, shorten(output, text_limit, list_limit))
        if json_size(shortened) <= max_characters:
            return shortened, True
        text_limit //= 2
        list_limit = max(list_limit // 2, MIN_LIST_LIMIT)
    preview = json.dumps(output, ensure_ascii=False, default=str)[:max_characters]
    return {"preview": preview}, True


def elapsed_since(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


@dataclass
class ToolRegistry:
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_output_characters: int = DEFAULT_MAX_OUTPUT_CHARACTERS
    _tools: dict[str, ToolSpec] = field(default_factory=dict)

    def register[InputT: BaseModel](
        self,
        name: str,
        description: str,
        input_model: type[InputT],
        handler: Callable[[InputT, ToolContext], Awaitable[ToolOutput]],
        spends_llm: bool = False,
        examples: tuple[str, ...] = (),
    ) -> ToolSpec:
        if name in self._tools:
            raise ValueError(f"A tool named {name} is already registered")
        spec = ToolSpec(name, description, input_model, cast(ToolHandler, handler), spends_llm, examples)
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

    async def run(self, name: str, args: dict[str, Any], context: ToolContext) -> ToolResult:
        started = time.perf_counter()
        try:
            validated = self.validate_call(name, args)
        except (UnknownToolError, ToolArgumentsError) as error:
            return ToolResult(tool=name, args=args, error=str(error), elapsed_ms=elapsed_since(started))
        clean_args = validated.model_dump(mode="json", exclude_none=True)
        return await self.call_handler(self._tools[name], validated, clean_args, context, started)

    async def call_handler(
        self, spec: ToolSpec, validated: BaseModel, args: dict[str, Any], context: ToolContext, started: float
    ) -> ToolResult:
        try:
            output = await asyncio.wait_for(spec.handler(validated, context), timeout=self.timeout_seconds)
        except TimeoutError:
            message = f"the tool took longer than {self.timeout_seconds:g} seconds and was stopped"
            return ToolResult(spec.name, args, error=message, elapsed_ms=elapsed_since(started), timed_out=True)
        except ToolError as error:
            return ToolResult(spec.name, args, error=str(error)[:MAX_ERROR_CHARACTERS], elapsed_ms=elapsed_since(started))
        except Exception as error:
            logger.exception("tool_failed", tool=spec.name)
            message = f"{type(error).__name__}: {error}"[:MAX_ERROR_CHARACTERS]
            return ToolResult(spec.name, args, error=message, elapsed_ms=elapsed_since(started))
        capped, truncated = cap_output(output, self.max_output_characters)
        return ToolResult(spec.name, args, output=capped, elapsed_ms=elapsed_since(started), truncated=truncated)
