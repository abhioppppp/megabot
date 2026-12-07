import sys
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from app.agents.tools.defaults import ToolServices, start_tool_services
from app.agents.tools.mcp_client import model_from_schema
from app.agents.tools.registry import ToolContext
from app.core.config import Settings
from app.core.security import create_access_token
from app.db.migrations import upgrade_database
from app.main import create_app
from tests.conftest import build_test_settings
from tests.test_sql_agent import ALICE, seed_data

FAKE_SERVER = Path(__file__).with_name("fake_mcp_server.py")
LOCAL_TOOLS = ["calculator", "list_documents", "make_chart"]


def github_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "wikipedia_enabled": False,
        "github_mcp_enabled": True,
        "github_mcp_command": sys.executable,
        "github_mcp_args": [str(FAKE_SERVER)],
        "github_mcp_tools": ["get_me", "search_repositories", "list_commits"],
        "github_token": "good-token",
        "github_mcp_startup_timeout_seconds": 30.0,
        "tool_timeout_seconds": 15.0,
    }
    values.update(overrides)
    return build_test_settings(tmp_path / "data", **values)


def tool_context(settings: Settings) -> ToolContext:
    return ToolContext(user_id=ALICE, session_factory=cast(Any, None), settings=settings)


async def started(settings: Settings) -> ToolServices:
    return await start_tool_services(settings)


async def test_with_the_flag_off_nothing_is_registered(tmp_path: Path) -> None:
    services = await started(github_settings(tmp_path, github_mcp_enabled=False))
    try:
        assert services.registry.names() == LOCAL_TOOLS
        wikipedia, status = services.integrations
        assert wikipedia.state == "disabled"
        assert status.state == "disabled"
        assert status.tools == []
    finally:
        await services.aclose()


async def test_only_allowlisted_tools_are_registered_from_the_server(tmp_path: Path) -> None:
    settings = github_settings(tmp_path)
    services = await started(settings)
    try:
        status = services.integrations[-1]
        assert status.state == "connected", status.detail
        assert status.account == "octo-tester"
        assert services.registry.names() == [*LOCAL_TOOLS, "github_get_me", "github_search_repositories"]
        assert services.registry.get("github_delete_repository") is None
        spec = services.registry.get("github_search_repositories")
        assert spec is not None and "user:octo-tester" in spec.description
        assert spec.examples and "which are my most starred repos" in spec.examples

        result = await services.registry.run(
            "github_search_repositories", {"query": "user:octo-tester sort:stars", "perPage": 5}, tool_context(settings)
        )

        assert result.error is None, result.error
        assert result.output is not None
        assert result.output["result"]["items"][0]["full_name"] == "octo-tester/stars"
        assert result.output["result"]["per_page"] == 5
        rejected = await services.registry.run("github_search_repositories", {"q": "x"}, tool_context(settings))
        assert rejected.error is not None
    finally:
        await services.aclose()


async def test_an_invalid_token_registers_nothing(tmp_path: Path) -> None:
    services = await started(github_settings(tmp_path, github_token="bad-token"))
    try:
        status = services.integrations[-1]
        assert status.state == "failed"
        assert status.detail is not None and "GitHub rejected the token" in status.detail
        assert services.registry.names() == LOCAL_TOOLS
    finally:
        await services.aclose()


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"github_mcp_command": str(Path("missing") / "github-mcp-server.exe")}, ""),
        ({"github_mcp_command": ""}, "GITHUB_MCP_COMMAND is not set"),
        ({"github_token": ""}, "GITHUB_TOKEN is not set"),
        ({"github_mcp_tools": ["delete_repository_typo"]}, "none of the allowlisted tools"),
    ],
)
async def test_startup_failures_are_reported_and_register_nothing(
    overrides: dict[str, Any], reason: str, tmp_path: Path
) -> None:
    services = await started(github_settings(tmp_path, **overrides))
    try:
        status = services.integrations[-1]
        assert status.state == "failed"
        assert status.detail is not None and reason in status.detail
        assert services.registry.names() == LOCAL_TOOLS
    finally:
        await services.aclose()


def test_the_app_starts_and_reports_a_failed_mcp_server(tmp_path: Path) -> None:
    settings = github_settings(tmp_path, github_mcp_command=str(tmp_path / "no-such-server.exe"))
    upgrade_database(settings)
    seed_data(settings)
    headers = {"Authorization": f"Bearer {create_access_token(ALICE, settings)}"}

    with TestClient(create_app(settings)) as client:
        response = client.get("/integrations", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["tools"] == LOCAL_TOOLS
    assert [item["name"] for item in body["integrations"]] == ["wikipedia", "github_mcp"]
    assert body["integrations"][1]["state"] == "failed"
    assert body["integrations"][1]["detail"]


def test_schemas_with_unsupported_required_fields_are_skipped() -> None:
    supported = model_from_schema(
        "Example",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "maxLength": 50},
                "sort": {"type": "string", "enum": ["stars", "forks"]},
                "page": {"type": "integer", "minimum": 1},
                "labels": {"type": "array", "items": {"type": "string"}},
                "filter": {"type": "object"},
            },
            "required": ["query"],
        },
    )
    unsupported = model_from_schema(
        "Nested", {"type": "object", "properties": {"filter": {"type": "object"}}, "required": ["filter"]}
    )

    assert supported is not None
    assert set(supported.model_fields) == {"query", "sort", "page", "labels"}
    assert supported.model_validate({"query": "x", "sort": "stars", "page": 2}).model_dump(exclude_none=True) == {
        "query": "x",
        "sort": "stars",
        "page": 2,
    }
    with pytest.raises(ValueError):
        supported.model_validate({"query": "x" * 51})
    with pytest.raises(ValueError):
        supported.model_validate({"query": "x", "page": 0})
    with pytest.raises(ValueError):
        supported.model_validate({"query": "x", "extra": 1})
    assert unsupported is None
