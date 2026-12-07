from dataclasses import dataclass, field
from typing import Any

import structlog
from mcp.client.stdio import StdioServerParameters
from mcp_types import Tool
from pydantic import BaseModel

from app.agents.tools.mcp_client import McpConnection, call_output, model_from_schema
from app.agents.tools.registry import (
    ToolContext,
    ToolError,
    ToolHandler,
    ToolOutput,
    ToolRegistry,
)
from app.core.config import Settings
from app.schemas.integrations import IntegrationState, IntegrationStatus

TOOL_PREFIX = "github_"
TOKEN_VARIABLE = "GITHUB_PERSONAL_ACCESS_TOKEN"
ACCOUNT_TOOL = "get_me"
LOG_FILENAME = "github_mcp.log"
INTEGRATION_NAME = "github_mcp"
INTEGRATION_LABEL = "GitHub (MCP)"
MAX_REMOTE_DESCRIPTION = 300
MAX_REASON_CHARACTERS = 300

USE_SENTENCE = "Use it for questions about GitHub repositories, code, branches, commits or the connected account."
AVOID_SENTENCE = "Do not use it for the user's uploaded files, calculations or general knowledge."
KNOWN_EXAMPLES: dict[str, tuple[str, ...]] = {
    "search_repositories": ("which are my most starred repos", "find popular Python web frameworks on GitHub"),
    "get_me": ("what is my GitHub username", "which GitHub account is connected"),
    "list_commits": ("show the latest commits in my repo",),
    "list_branches": ("which branches does my repo have",),
    "get_file_contents": ("show the README of my repo",),
}

logger = structlog.get_logger(__name__)


@dataclass
class GithubConnection:
    status: IntegrationStatus
    connection: McpConnection | None = None
    registered: list[str] = field(default_factory=list)


def status(
    state: IntegrationState, detail: str | None = None, tools: list[str] | None = None, account: str | None = None
) -> IntegrationStatus:
    return IntegrationStatus(
        name=INTEGRATION_NAME, label=INTEGRATION_LABEL, state=state, detail=detail, tools=tools or [], account=account
    )


def configuration_problem(settings: Settings) -> str | None:
    if not settings.github_mcp_command:
        return "GITHUB_MCP_COMMAND is not set"
    if not settings.github_token:
        return "GITHUB_TOKEN is not set"
    if not settings.github_mcp_tools:
        return "GITHUB_MCP_TOOLS lists no tools"
    return None


def server_parameters(settings: Settings) -> StdioServerParameters:
    return StdioServerParameters(
        command=settings.github_mcp_command,
        args=list(settings.github_mcp_args),
        env={TOKEN_VARIABLE: settings.github_token},
    )


def account_login(output: ToolOutput) -> str | None:
    result = output.get("result")
    if isinstance(result, dict):
        login = result.get("login")
        if isinstance(login, str) and login:
            return login
    return None


async def read_account(connection: McpConnection, tools: list[Tool], timeout_seconds: float) -> str | None:
    if not any(tool.name == ACCOUNT_TOOL for tool in tools):
        return None
    try:
        output = call_output(await connection.call(ACCOUNT_TOOL, {}, timeout_seconds))
    except ToolError as error:
        raise ToolError(f"GitHub rejected the token: {error}") from error
    return account_login(output)


def first_sentences(text: str) -> str:
    clean = " ".join(text.split()).strip()
    if not clean:
        return "Calls a GitHub tool."
    clipped = clean[:MAX_REMOTE_DESCRIPTION]
    return clipped if clipped.endswith(".") else clipped.rstrip(".") + "."


def tool_description(tool: Tool, account: str | None) -> str:
    parts = [first_sentences(tool.description or ""), USE_SENTENCE, AVOID_SENTENCE]
    if account is not None:
        parts.append(f"The connected GitHub account is {account}; for the user's own repositories search with user:{account}.")
    return " ".join(parts)


def model_name(tool_name: str) -> str:
    return "Github" + "".join(part.capitalize() for part in tool_name.split("_")) + "Input"


def github_handler(connection: McpConnection, remote_name: str, timeout_seconds: float) -> ToolHandler:
    async def handler(args: BaseModel, context: ToolContext) -> ToolOutput:
        arguments: dict[str, Any] = args.model_dump(mode="json", exclude_none=True)
        return call_output(await connection.call(remote_name, arguments, timeout_seconds))

    return handler


def allowed_tools(tools: list[Tool], allowlist: list[str]) -> list[Tool]:
    wanted = {name.strip() for name in allowlist if name.strip()}
    return [tool for tool in tools if tool.name in wanted]


def register_github_tools(
    registry: ToolRegistry, connection: McpConnection, tools: list[Tool], settings: Settings, account: str | None
) -> list[str]:
    prepared: list[tuple[str, str, type[BaseModel], ToolHandler, tuple[str, ...]]] = []
    for tool in allowed_tools(tools, settings.github_mcp_tools):
        input_model = model_from_schema(model_name(tool.name), tool.input_schema)
        if input_model is None:
            logger.warning("github_tool_skipped", tool=tool.name, reason="unsupported input schema")
            continue
        handler = github_handler(connection, tool.name, settings.tool_timeout_seconds)
        examples = KNOWN_EXAMPLES.get(tool.name, ())
        prepared.append((TOOL_PREFIX + tool.name, tool_description(tool, account), input_model, handler, examples))
    for name, description, input_model, handler, examples in prepared:
        registry.register(name, description, input_model, handler, examples=examples)
    return [name for name, *_ in prepared]


def leaf_error(error: BaseException) -> BaseException:
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return error


def describe_error(error: BaseException) -> str:
    leaf = leaf_error(error)
    message = str(leaf) or "no details"
    text = message if isinstance(leaf, ToolError) else f"{type(leaf).__name__}: {message}"
    return text[:MAX_REASON_CHARACTERS]


async def open_connection(settings: Settings, registry: ToolRegistry) -> GithubConnection:
    connection = McpConnection(
        server_parameters(settings), settings.data_dir / LOG_FILENAME, settings.github_mcp_startup_timeout_seconds
    )
    try:
        tools = await connection.start()
        account = await read_account(connection, tools, settings.tool_timeout_seconds)
        registered = register_github_tools(registry, connection, tools, settings, account)
    except Exception as error:
        await connection.aclose()
        reason = describe_error(error)
        logger.exception("github_mcp_failed", reason=reason)
        return GithubConnection(status("failed", reason))
    if not registered:
        await connection.aclose()
        return GithubConnection(status("failed", "none of the allowlisted tools are offered by the server"))
    logger.info("github_mcp_connected", tools=registered, account=account)
    return GithubConnection(status("connected", None, registered, account), connection, registered)


async def connect_github(settings: Settings, registry: ToolRegistry) -> GithubConnection:
    if not settings.github_mcp_enabled:
        return GithubConnection(status("disabled", "GITHUB_MCP_ENABLED is off"))
    problem = configuration_problem(settings)
    if problem is not None:
        logger.warning("github_mcp_failed", reason=problem)
        return GithubConnection(status("failed", problem))
    return await open_connection(settings, registry)
