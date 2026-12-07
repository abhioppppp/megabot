import asyncio
import json
from pathlib import Path
from typing import Annotated, Any, Literal, cast

import structlog
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp_types import CallToolResult, TextContent, Tool
from pydantic import BaseModel, ConfigDict, Field, create_model

from app.agents.tools.registry import ToolError, ToolOutput

MAX_STRING_CHARACTERS = 500
MAX_ARRAY_ITEMS = 20
MAX_FIELD_DESCRIPTION = 200
MAX_REMOTE_ERROR = 300
CLOSE_TIMEOUT_SECONDS = 5.0
SIMPLE_TYPES: dict[str, type] = {"string": str, "integer": int, "number": float, "boolean": bool}

logger = structlog.get_logger(__name__)


class McpNotConnected(ToolError):
    pass


class McpConnection:
    def __init__(self, parameters: StdioServerParameters, errlog_path: Path, startup_timeout_seconds: float) -> None:
        self._parameters = parameters
        self._errlog_path = errlog_path
        self._startup_timeout = startup_timeout_seconds
        self._session: ClientSession | None = None
        self._ready: asyncio.Future[list[Tool]] | None = None
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    @property
    def connected(self) -> bool:
        return self._session is not None

    async def start(self) -> list[Tool]:
        self._ready = asyncio.get_running_loop().create_future()
        self._task = asyncio.create_task(self._serve(self._ready), name="mcp-session")
        try:
            return await asyncio.wait_for(asyncio.shield(self._ready), timeout=self._startup_timeout)
        except TimeoutError as error:
            await self.aclose()
            raise ToolError(f"the MCP server did not start within {self._startup_timeout:g} seconds") from error

    async def _serve(self, ready: asyncio.Future[list[Tool]]) -> None:
        self._errlog_path.parent.mkdir(parents=True, exist_ok=True)
        with self._errlog_path.open("a", encoding="utf-8") as errlog:
            try:
                async with (
                    stdio_client(self._parameters, errlog=errlog) as (read, write),
                    ClientSession(read, write) as session,
                ):
                    await session.initialize()
                    tools = await list_all_tools(session)
                    self._session = session
                    ready.set_result(tools)
                    await self._stop.wait()
            except Exception as error:
                logger.exception("mcp_session_failed")
                if not ready.done():
                    ready.set_exception(error)
            finally:
                self._session = None

    async def call(self, name: str, arguments: dict[str, Any], timeout_seconds: float) -> CallToolResult:
        session = self._session
        if session is None:
            raise McpNotConnected("the MCP server is not connected")
        result = await session.call_tool(name, arguments, read_timeout_seconds=timeout_seconds)
        if not isinstance(result, CallToolResult):
            raise ToolError(f"the MCP tool {name} asked for input this app cannot give")
        return result

    async def aclose(self) -> None:
        self._stop.set()
        task = self._task
        if task is None or task.done():
            return
        try:
            await asyncio.wait_for(task, timeout=CLOSE_TIMEOUT_SECONDS)
        except (TimeoutError, asyncio.CancelledError):
            task.cancel()


async def list_all_tools(session: ClientSession) -> list[Tool]:
    return list((await session.list_tools()).tools)


def schema_type_name(schema: dict[str, Any]) -> str | None:
    declared = schema.get("type")
    if isinstance(declared, list):
        names = [name for name in declared if name != "null"]
        return names[0] if len(names) == 1 else None
    return declared if isinstance(declared, str) else None


def enum_type(values: Any) -> Any | None:
    if isinstance(values, list) and values and all(isinstance(value, str) for value in values):
        return Literal.__getitem__(tuple(values))
    return None


def scalar_field_type(schema: dict[str, Any]) -> Any | None:
    choices = enum_type(schema.get("enum"))
    if choices is not None:
        return choices
    name = schema_type_name(schema)
    base = SIMPLE_TYPES.get(name or "")
    if base is None:
        return None
    if base is str:
        limit = min(int(schema.get("maxLength", MAX_STRING_CHARACTERS)), MAX_STRING_CHARACTERS)
        return Annotated[str, Field(max_length=limit)]
    if base in (int, float):
        return Annotated[base, Field(ge=schema.get("minimum"), le=schema.get("maximum"))]
    return base


def field_type(schema: dict[str, Any]) -> Any | None:
    if schema_type_name(schema) != "array":
        return scalar_field_type(schema)
    items = schema.get("items")
    item_type = scalar_field_type(items) if isinstance(items, dict) else None
    if item_type is None:
        return None
    return Annotated[cast(Any, list)[item_type], Field(max_length=MAX_ARRAY_ITEMS)]


def field_definition(schema: dict[str, Any], required: bool) -> tuple[Any, Any] | None:
    python_type = field_type(schema)
    if python_type is None:
        return None
    description = str(schema.get("description", ""))[:MAX_FIELD_DESCRIPTION]
    if required:
        return python_type, Field(description=description)
    return python_type | None, Field(default=None, description=description)


def is_plain_field_name(name: str) -> bool:
    return name.isidentifier() and not name.startswith("_")


def model_from_schema(model_name: str, schema: dict[str, Any]) -> type[BaseModel] | None:
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    fields: dict[str, Any] = {}
    for name, property_schema in properties.items():
        definition = field_definition(property_schema, name in required) if isinstance(property_schema, dict) else None
        if definition is None or not is_plain_field_name(name):
            if name in required:
                return None
            continue
        fields[name] = definition
    return create_model(model_name, __config__=ConfigDict(extra="forbid"), **fields)


def result_text(result: CallToolResult) -> str:
    return "\n".join(block.text for block in result.content if isinstance(block, TextContent))


def parse_text(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return text


def call_output(result: CallToolResult) -> ToolOutput:
    text = result_text(result)
    if result.is_error:
        raise ToolError(f"the MCP tool reported an error: {text[:MAX_REMOTE_ERROR] or 'no details'}")
    if text.strip():
        return {"result": parse_text(text)}
    return {"result": result.structured_content}
