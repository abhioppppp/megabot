import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from app.agents.tools.charts import MakeChartInput, find_table, register_make_chart
from app.agents.tools.documents import fit_listing, register_list_documents
from app.agents.tools.extras import tool_extra
from app.agents.tools.registry import ToolContext, ToolError, ToolRegistry, json_size
from app.core.config import Settings
from app.db.migrations import upgrade_database
from app.db.session import build_engine, build_session_factory
from app.ingestion.table_loading import DatasetCatalog, DatasetColumn
from app.models import Dataset, Document, Message, Thread
from app.schemas.threads import SqlResultExtra
from app.services.message_extra import pack_extra, unpack_extra
from app.services.sql_catalog import CatalogTable
from app.services.threads import to_message_response
from tests.conftest import build_test_settings
from tests.test_sql_agent import ALICE, BOB, seed_data


def add_prose_document(settings: Settings) -> None:
    connection = sqlite3.connect(settings.app_db_path)
    connection.execute(
        "INSERT INTO documents (id, user_id, filename, mime_type, size_bytes, content_hash, version, "
        "detected_type, store, status, created_at) VALUES ('doc-p', ?, 'notes.pdf', 'application/pdf', 1, "
        "'hash-p', 1, 'unstructured', 'vector', 'processing', '2026-01-02')",
        (ALICE,),
    )
    connection.commit()
    connection.close()


@pytest.fixture
def data_settings(tmp_path: Path) -> Settings:
    settings = build_test_settings(tmp_path / "data")
    upgrade_database(settings)
    seed_data(settings)
    add_prose_document(settings)
    return settings


@pytest.fixture
async def engine(data_settings: Settings) -> AsyncIterator[AsyncEngine]:
    engine = build_engine(data_settings.app_db_path)
    try:
        yield engine
    finally:
        await engine.dispose()


def data_registry() -> ToolRegistry:
    registry = ToolRegistry()
    register_list_documents(registry)
    register_make_chart(registry)
    return registry


def context_for(user_id: str, settings: Settings, engine: AsyncEngine) -> ToolContext:
    return ToolContext(user_id=user_id, session_factory=build_session_factory(engine), settings=settings)


async def test_list_documents_returns_only_the_current_users_files(data_settings: Settings, engine: AsyncEngine) -> None:
    registry = data_registry()

    alice = await registry.run("list_documents", {}, context_for(ALICE, data_settings, engine))
    bob = await registry.run("list_documents", {}, context_for(BOB, data_settings, engine))

    assert alice.output is not None and bob.output is not None
    assert alice.output["count"] == 2
    assert alice.output["status_counts"] == {"processing": 1, "ready": 1}
    assert alice.output["documents"] == [
        {"filename": "notes.pdf", "store": "prose", "status": "processing"},
        {
            "filename": "sales.csv",
            "store": "table",
            "status": "ready",
            "tables": [{"table_name": "ds_alice_sales", "columns": ["region", "revenue"], "row_count": 3}],
        },
    ]
    assert [document["filename"] for document in bob.output["documents"]] == ["salaries.csv"]


async def chart(settings: Settings, engine: AsyncEngine, **args: Any) -> dict[str, Any]:
    result = await data_registry().run("make_chart", args, context_for(ALICE, settings, engine))
    return result.as_state()


async def test_make_chart_sums_by_group(data_settings: Settings, engine: AsyncEngine) -> None:
    state = await chart(data_settings, engine, table="ds_alice_sales", x_column="region", y_column="revenue")

    assert state["output"] == {
        "type": "chart",
        "kind": "bar",
        "title": "Total of revenue by region",
        "x_label": "region",
        "y_label": "Total of revenue",
        "data": [{"label": "North", "value": 150.0}, {"label": "South", "value": 80.5}],
    }


@pytest.mark.parametrize(
    ("aggregate", "expected"),
    [
        ("avg", [{"label": "South", "value": 80.5}, {"label": "North", "value": 75.0}]),
        ("min", [{"label": "South", "value": 80.5}, {"label": "North", "value": 30.0}]),
        ("max", [{"label": "North", "value": 120.0}, {"label": "South", "value": 80.5}]),
        ("count", [{"label": "North", "value": 2.0}, {"label": "South", "value": 1.0}]),
    ],
)
async def test_make_chart_builds_each_aggregate(
    aggregate: str, expected: list[dict[str, Any]], data_settings: Settings, engine: AsyncEngine
) -> None:
    state = await chart(
        data_settings, engine, table="ds_alice_sales", x_column="region", y_column="revenue", aggregate=aggregate
    )

    assert state["output"]["data"] == expected


async def test_make_chart_counts_rows_without_a_value_column(data_settings: Settings, engine: AsyncEngine) -> None:
    state = await chart(data_settings, engine, table="DS_ALICE_SALES", x_column="Region", aggregate="count", kind="pie")

    assert state["output"]["kind"] == "pie"
    assert state["output"]["y_label"] == "Count of rows"
    assert state["output"]["data"] == [{"label": "North", "value": 2.0}, {"label": "South", "value": 1.0}]


async def test_a_line_chart_is_ordered_by_label(data_settings: Settings, engine: AsyncEngine) -> None:
    state = await chart(
        data_settings, engine, table="ds_alice_sales", x_column="region", y_column="revenue", kind="line", limit=1
    )

    assert state["output"]["data"] == [{"label": "North", "value": 150.0}]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({"table": "ds_missing", "x_column": "country", "y_column": "revenue"}, "no table named ds_missing"),
        ({"table": "ds_bob_salaries", "x_column": "name", "y_column": "salary"}, "no table named ds_bob_salaries"),
        ({"table": "ds_alice_sales", "x_column": "country", "y_column": "revenue"}, "no column named country"),
        ({"table": "ds_alice_sales", "x_column": "region", "y_column": "region"}, "holds text"),
        ({"table": "ds_alice_sales", "x_column": "region"}, "y_column is required"),
        ({"table": "users", "x_column": "id", "aggregate": "count"}, "no table named users"),
        ({"table": "ds_alice_sales", "x_column": "region; DROP TABLE x", "aggregate": "count"}, "x_column"),
        ({"table": "ds_alice_sales", "x_column": "region", "aggregate": "count", "limit": 500}, "limit"),
        ({"table": "ds_alice_sales", "x_column": "region", "aggregate": "count", "sql": "SELECT 1"}, "sql"),
    ],
)
async def test_make_chart_rejects_bad_tables_columns_and_raw_sql(
    args: dict[str, Any], message: str, data_settings: Settings, engine: AsyncEngine
) -> None:
    state = await chart(data_settings, engine, **args)

    assert "output" not in state
    assert message in state["error"]


async def test_a_chart_round_trips_through_message_extra_data(data_settings: Settings, engine: AsyncEngine) -> None:
    result = await data_registry().run(
        "make_chart",
        {"table": "ds_alice_sales", "x_column": "region", "y_column": "revenue"},
        context_for(ALICE, data_settings, engine),
    )
    extra = tool_extra(result)
    sql = SqlResultExtra(sql="SELECT 1", columns=["a"], rows=[[1]], row_count=1)
    session_factory = build_session_factory(engine)

    async with session_factory() as session:
        thread = Thread(user_id=ALICE, title="Charts")
        session.add(thread)
        await session.flush()
        message = Message(thread_id=thread.id, role="assistant", content="Here.", extra=pack_extra(sql, extra))
        session.add(message)
        await session.commit()
        message_id = message.id
    async with session_factory() as session:
        stored = await session.get(Message, message_id)

    assert stored is not None
    response = to_message_response(stored)
    assert extra is not None and extra.chart is not None
    assert response.tool == extra
    assert response.extra == sql
    assert response.tool is not None and response.tool.chart is not None
    assert [point.value for point in response.tool.chart.data] == [150.0, 80.5]


def test_old_sql_only_extra_data_still_loads() -> None:
    sql = SqlResultExtra(sql="SELECT 1")

    assert unpack_extra(sql.model_dump(mode="json")) == (sql, None)
    assert pack_extra(sql, None) == sql.model_dump(mode="json")
    assert unpack_extra(None) == (None, None)


@pytest.mark.parametrize("table", ["ds_sales", "sales.csv", "sales 2026.csv"])
async def test_a_wrong_table_name_uses_the_only_table_with_those_columns(
    table: str, data_settings: Settings, engine: AsyncEngine
) -> None:
    state = await chart(data_settings, engine, table=table, x_column="region", y_column="revenue")

    assert state["output"]["title"] == "Total of revenue by region from sales.csv"
    assert state["output"]["data"] == [{"label": "North", "value": 150.0}, {"label": "South", "value": 80.5}]


def sales_catalog() -> DatasetCatalog:
    columns = [DatasetColumn(name=name, source_name=name, type="TEXT") for name in ("region", "revenue")]
    return DatasetCatalog(table_name="ds_sales", source_table="sales", row_count=1, columns=columns, sample_rows=[])


def test_a_wrong_table_name_is_not_guessed_when_two_tables_match() -> None:
    tables = [CatalogTable(f"ds_{year}", f"doc-{year}", f"{year}.csv", sales_catalog()) for year in (2025, 2026)]
    args = MakeChartInput(table="ds_sales", x_column="region", y_column="revenue")

    with pytest.raises(ToolError, match="no table named ds_sales"):
        find_table(tables, args)


def listed_document(index: int, status: str = "ready") -> Document:
    return Document(id=f"doc-{index}", filename=f"file_{index}.pdf", store="both", status=status)


def test_every_file_and_status_is_listed_when_table_details_do_not_fit() -> None:
    documents = [listed_document(index, "failed" if index == 15 else "ready") for index in range(16)]
    schema = sales_catalog().model_dump(mode="json")
    datasets = {
        document.id: [
            Dataset(document_id=document.id, table_name=f"ds_{document.id}_{number}", schema_json=schema, row_count=1)
            for number in range(20 if document.id == "doc-0" else 1)
        ]
        for document in documents
    }

    output = fit_listing(documents, datasets, 4000)

    assert json_size(output) <= 4000
    assert [entry["filename"] for entry in output["documents"]] == [f"file_{index}.pdf" for index in range(16)]
    assert output["status_counts"] == {"ready": 15, "failed": 1}
    assert output["documents"][15]["status"] == "failed"
    assert output["documents"][0]["table_count"] == 20
    assert output["documents"][1]["tables"][0]["columns"] == ["region", "revenue"]


def test_a_listing_that_cannot_show_every_file_says_how_many_are_hidden() -> None:
    output = fit_listing([listed_document(index) for index in range(200)], {}, 4000)

    assert json_size(output) <= 4000
    assert output["count"] == 200
    assert output["files_not_shown"] == 200 - len(output["documents"])
