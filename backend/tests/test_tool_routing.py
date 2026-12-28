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
    render_catalog,
)
from app.agents.planner.planner import decide_plan, planner_instructions
from app.agents.planner.schema import Plan, ToolCallRequest
from app.agents.tools.defaults import build_local_registry
from app.agents.tools.mcp_client import model_from_schema
from app.agents.tools.registry import ToolContext, ToolOutput, ToolRegistry
from app.agents.tools.signatures import tool_signature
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


def test_the_planner_prompt_lists_every_tool_with_its_arguments_and_examples(tmp_path: Path) -> None:
    registry = full_registry(tmp_path)

    prompt = planner_instructions(catalog_for(registry), 8000)

    for tool in registry.list_for_planner():
        assert f"- {tool_signature(tool)}: {tool['description']}" in prompt
    assert "github_search_repositories(query: text, perPage?: integer)" in prompt
    assert "kind?: bar|line|pie" in prompt
    assert '"what is 15 percent of 8400" -> route tool, tool_call calculator' in prompt
    assert '"what files do I have" -> route tool, tool_call list_documents' in prompt
    assert '"show sales by region as a bar chart" -> route tool, tool_call make_chart' in prompt
    assert '"who was Alan Turing" -> route tool, tool_call wikipedia_lookup' in prompt
    assert '"which are my most starred repos" -> route tool, tool_call github_search_repositories' in prompt


def salaries_catalog(registry: ToolRegistry) -> PlannerCatalog:
    names = ("name", "president_number", "term", "annual_salary_usd", "what_it_does", "how", "the_file")
    return PlannerCatalog(
        documents=[CatalogDocument("president_salaries.csv", "table"), CatalogDocument("handbook.pdf", "prose")],
        tables=[
            CatalogTableEntry("ds_salaries", "president_salaries.csv", [CatalogColumn(name, "") for name in names], 0)
        ],
        tools=registry.list_for_planner(),
        column_names=frozenset(names),
    )


async def listing_decision(question: str, tmp_path: Path) -> Plan:
    registry = full_registry(tmp_path)
    plan = Plan(route="tool", tool_call=ToolCallRequest(tool="list_documents", args={}), reason="Inspect the tables.")
    return (await decide_plan(OnePlan(plan), registry, question, [], salaries_catalog(registry), 6, 4000)).plan


@pytest.mark.parametrize(
    "question",
    [
        "Which presidents in my salary table earned 200,000 dollars a year?",
        "What was the highest salary in the file I uploaded?",
        "How many presidents are listed?",
    ],
)
async def test_listing_files_for_a_data_question_becomes_sql(question: str, tmp_path: Path) -> None:
    plan = await listing_decision(question, tmp_path)

    assert plan.route == "sql"
    assert plan.tool_call is None
    assert "list your files" in plan.reason


@pytest.mark.parametrize(
    "question",
    [
        "What files do I have?",
        "How many files do I have?",
        "Which tables did I upload and what columns do they have?",
        "What columns does president_salaries.csv have?",
        "Is president_salaries.csv ready yet?",
        "Is my latest upload ready yet?",
    ],
)
async def test_questions_about_the_files_themselves_keep_the_listing_tool(question: str, tmp_path: Path) -> None:
    assert (await listing_decision(question, tmp_path)).route == "tool"


def test_the_prompt_says_not_to_look_up_tables_only_when_there_are_tables(tmp_path: Path) -> None:
    registry = full_registry(tmp_path)
    rule = "never use a tool to look them up first"

    assert rule in planner_instructions(salaries_catalog(registry), 8000)
    assert rule not in planner_instructions(PlannerCatalog(tools=registry.list_for_planner()), 8000)


def wide_schema(required: list[str]) -> dict[str, Any]:
    optional = {f"option_{index}": {"type": "string", "description": "d" * 200} for index in range(8)}
    return {"type": "object", "properties": {**{name: {"type": "string"} for name in required}, **optional}, "required": required}


def registry_with_github(tmp_path: Path) -> ToolRegistry:
    registry = full_registry(tmp_path)
    for name in ("get_file_contents", "list_branches", "list_commits", "get_me"):
        model = model_from_schema(name, wide_schema(["owner", "repo"]))
        assert model is not None
        registry.register(f"github_{name}", f"Reads {name} from GitHub. {'More detail. ' * 20}", model, fake_search)
    return registry


def test_many_tools_never_push_files_and_tables_out_of_the_catalog(tmp_path: Path) -> None:
    registry = registry_with_github(tmp_path)
    tools = registry.list_for_planner()
    documents = [CatalogDocument(f"file_{index}.pdf", "prose") for index in range(15)]
    tables = [
        CatalogTableEntry(f"ds_{index}", f"table_{index}.csv", [CatalogColumn("region", ""), CatalogColumn("revenue", "")], 0)
        for index in range(60)
    ]

    text = render_catalog(PlannerCatalog(documents=documents, tables=tables, tools=tools), 4000)

    assert len(text) <= 4000
    assert all(tool_signature(tool) in text for tool in tools)
    assert all(f"file {index}.pdf" in text for index in range(15))
    assert "- ds_0 from table_0.csv: region, revenue" in text
