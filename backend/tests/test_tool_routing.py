import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from app.agents.planner.catalog import (
    CatalogColumn,
    CatalogDocument,
    CatalogTableEntry,
    PlannerCatalog,
)
from app.agents.planner.planner import decide_plan, planner_instructions
from app.agents.planner.schema import Plan, ToolCallRequest
from app.agents.tools.defaults import build_local_registry
from app.agents.tools.mcp_client import model_from_schema
from app.agents.tools.registry import ToolContext, ToolOutput, ToolRegistry
from app.agents.tools.wikipedia import WikipediaClient, register_wikipedia
from app.llm.types import ChatMessage, StructuredResult, Tier
from tests.conftest import build_test_settings

SEARCH_SCHEMA = {
    "type": "object",
    "properties": {"query": {"type": "string"}, "perPage": {"type": "integer", "minimum": 1, "maximum": 100}},
    "required": ["query"],
}


@dataclass
class OnePlan:
    plan: Plan

    async def generate_structured[SchemaType: BaseModel](
        self, schema: type[SchemaType], messages: Sequence[ChatMessage], tier: Tier
    ) -> StructuredResult[SchemaType]:
        return StructuredResult(value=schema.model_validate(self.plan.model_dump()), calls=[])


async def fake_search(args: BaseModel, context: ToolContext) -> ToolOutput:
    return {"result": []}


def full_registry(tmp_path: Path) -> ToolRegistry:
    registry = build_local_registry(build_test_settings(tmp_path))
    register_wikipedia(registry, WikipediaClient(1.0, "https://example.org/contact", httpx.MockTransport(lambda request: httpx.Response(404))))
    search_model = model_from_schema("GithubSearchRepositoriesInput", SEARCH_SCHEMA)
    assert search_model is not None
    registry.register(
        "github_search_repositories",
        "Searches GitHub repositories.",
        search_model,
        fake_search,
        examples=("which are my most starred repos",),
    )
    return registry


def catalog_for(registry: ToolRegistry) -> PlannerCatalog:
    columns = [CatalogColumn("region", ""), CatalogColumn("revenue", "")]
    return PlannerCatalog(
        documents=[CatalogDocument("sales.csv", "table")],
        tables=[CatalogTableEntry("ds_sales", "sales.csv", columns, 0)],
        tools=registry.list_for_planner(),
        column_names=frozenset({"region", "revenue"}),
    )


@pytest.mark.parametrize(
    ("question", "tool", "args"),
    [
        ("What is 15 percent of 8400", "calculator", {"expression": "0.15 * 8400"}),
        ("What files do I have", "list_documents", {}),
        (
            "Show sales by region as a bar chart",
            "make_chart",
            {"table": "ds_sales", "x_column": "region", "y_column": "revenue", "aggregate": "sum", "kind": "bar"},
        ),
        ("Who was Alan Turing", "wikipedia_lookup", {"query": "Alan Turing"}),
        ("Which are my most starred repos", "github_search_repositories", {"query": "user:octo sort:stars"}),
    ],
)
async def test_sanitize_keeps_a_valid_tool_call_for_each_tool(
    question: str, tool: str, args: dict[str, Any], tmp_path: Path
) -> None:
    registry = full_registry(tmp_path)
    plan = Plan(route="tool", tool_call=ToolCallRequest(tool=tool, args=args), reason="A tool does this.")

    decision = await decide_plan(OnePlan(plan), registry, question, [], catalog_for(registry), 6, 4000)

    assert decision.dropped == []
    assert decision.plan.route == "tool"
    assert decision.plan.tool_call is not None
    assert decision.plan.tool_call.tool == tool


async def test_invalid_tool_arguments_drop_only_the_tool_part(tmp_path: Path) -> None:
    registry = full_registry(tmp_path)
    plan = Plan(
        route="hybrid",
        combine=["data", "tool"],
        tool_call=ToolCallRequest(tool="make_chart", args={"table": "ds_sales", "sql": "DROP TABLE ds_sales"}),
    )

    decision = await decide_plan(OnePlan(plan), registry, "Chart it", [], catalog_for(registry), 6, 4000)

    assert decision.plan.route == "sql"
    assert decision.plan.tool_call is None
    assert [part.part for part in decision.dropped] == ["tool"]


def test_the_planner_prompt_lists_every_tool_with_its_schema_and_examples(tmp_path: Path) -> None:
    registry = full_registry(tmp_path)

    prompt = planner_instructions(catalog_for(registry), 8000)

    for tool in registry.list_for_planner():
        assert f"- {tool['name']}: {tool['description']}" in prompt
        assert json.dumps(tool["input_schema"], separators=(",", ":")) in prompt
    assert '"what is 15 percent of 8400" -> route tool, tool_call calculator' in prompt
    assert '"what files do I have" -> route tool, tool_call list_documents' in prompt
    assert '"show sales by region as a bar chart" -> route tool, tool_call make_chart' in prompt
    assert '"who was Alan Turing" -> route tool, tool_call wikipedia_lookup' in prompt
    assert '"which are my most starred repos" -> route tool, tool_call github_search_repositories' in prompt
