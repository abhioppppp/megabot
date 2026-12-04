import json
import sqlite3
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine

from app.agents.sql import NO_TABLES_MESSAGE, SqlContext, SqlDependencies, sql_answer
from app.api.dependencies import (
    get_chat_gateway,
    get_sql_planner,
    get_structured_gateway,
)
from app.core.config import Settings
from app.core.security import create_access_token
from app.db.datasets import initialize_datasets_database, open_dataset_writer
from app.db.migrations import upgrade_database
from app.db.session import build_engine, build_session_factory
from app.ingestion.table_loading import DatasetCatalog, DatasetColumn
from app.llm.types import ChatMessage, LLMResult, Tier
from app.main import create_app
from app.services.sql_catalog import CatalogTable, link_tables
from tests.conftest import build_test_settings
from tests.llm_fakes import UnexpectedStructuredCall

ALICE = "user-alice"
BOB = "user-bob"


def plan_reply(sql: str, tables: Sequence[str] = ("ds_alice_sales",)) -> str:
    return json.dumps({"tables_used": list(tables), "sql": sql, "explanation": "Totals per region."})


GOOD_SQL = "SELECT region, SUM(revenue) AS total FROM ds_alice_sales GROUP BY region ORDER BY total DESC"


@dataclass
class ScriptedPlanner:
    replies: list[str] = field(default_factory=list)
    calls: list[list[ChatMessage]] = field(default_factory=list)

    async def chat(self, messages: Sequence[ChatMessage], tier: Tier, json_output: bool = False) -> LLMResult:
        self.calls.append(list(messages))
        return LLMResult(text=self.replies.pop(0), model="test/answer-a:free", latency_ms=1, attempts=1)


@dataclass
class ScriptedStream:
    reply: list[str] = field(default_factory=lambda: ["North leads with 150 ", "in sales.csv."])
    calls: list[list[ChatMessage]] = field(default_factory=list)

    def chat_stream(self, messages: Sequence[ChatMessage], tier: Tier) -> AsyncIterator[str]:
        self.calls.append(list(messages))
        return self._stream()

    async def _stream(self) -> AsyncIterator[str]:
        for part in self.reply:
            yield part


@dataclass
class RecordingEmitter:
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    async def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        self.events.append((event_type, payload))

    def ended_nodes(self) -> list[str]:
        return [payload["node"] for kind, payload in self.events if kind == "trace" and payload["status"] == "end"]

    def trace_end(self, node: str) -> dict[str, Any]:
        return next(
            payload["data"]
            for kind, payload in self.events
            if kind == "trace" and payload["node"] == node and payload["status"] == "end"
        )


def catalog_json(table_name: str, columns: list[tuple[str, str]], rows: list[list[Any]]) -> str:
    catalog = DatasetCatalog(
        table_name=table_name,
        source_table="table_1",
        row_count=len(rows),
        columns=[DatasetColumn(name=name, source_name=name.title(), type=kind) for name, kind in columns],
        sample_rows=rows[:3],
    )
    return catalog.model_dump_json()


SALES_COLUMNS = [("region", "TEXT"), ("revenue", "REAL")]
SALES_ROWS: list[list[Any]] = [["North", 120.0], ["South", 80.5], ["North", 30.0]]
SALARY_COLUMNS = [("name", "TEXT"), ("salary", "REAL")]


def seed_data(settings: Settings) -> None:
    initialize_datasets_database(settings.datasets_db_path)
    app_db = sqlite3.connect(settings.app_db_path)
    for user_id in (ALICE, BOB):
        app_db.execute("INSERT INTO users (id, email, created_at) VALUES (?, ?, '2026-01-01')", (user_id, f"{user_id}@example.com"))
    for document_id, user_id, filename in (("doc-a", ALICE, "sales.csv"), ("doc-b", BOB, "salaries.csv")):
        app_db.execute(
            "INSERT INTO documents (id, user_id, filename, mime_type, size_bytes, content_hash, version, "
            "detected_type, store, status, created_at) VALUES (?, ?, ?, 'text/csv', 1, ?, 1, 'structured', "
            "'sql', 'ready', '2026-01-01')",
            (document_id, user_id, filename, document_id),
        )
    app_db.execute(
        "INSERT INTO datasets (id, document_id, user_id, table_name, schema_json, row_count) VALUES (?, ?, ?, ?, ?, ?)",
        ("set-a", "doc-a", ALICE, "ds_alice_sales", catalog_json("ds_alice_sales", SALES_COLUMNS, SALES_ROWS), 3),
    )
    app_db.execute(
        "INSERT INTO datasets (id, document_id, user_id, table_name, schema_json, row_count) VALUES (?, ?, ?, ?, ?, ?)",
        ("set-b", "doc-b", BOB, "ds_bob_salaries", catalog_json("ds_bob_salaries", SALARY_COLUMNS, [["Bob", 99000]]), 1),
    )
    app_db.commit()
    app_db.close()
    datasets = open_dataset_writer(settings.datasets_db_path)
    datasets.execute("CREATE TABLE ds_alice_sales (region TEXT, revenue REAL)")
    datasets.executemany("INSERT INTO ds_alice_sales VALUES (?, ?)", SALES_ROWS)
    datasets.execute("CREATE TABLE ds_bob_salaries (name TEXT, salary REAL)")
    datasets.execute("INSERT INTO ds_bob_salaries VALUES ('Bob', 99000)")
    datasets.commit()
    datasets.close()


@pytest.fixture
def sql_settings(tmp_path: Path) -> Settings:
    settings = build_test_settings(tmp_path / "data")
    upgrade_database(settings)
    seed_data(settings)
    return settings


@dataclass
class AgentHarness:
    settings: Settings
    engine: AsyncEngine
    planner: ScriptedPlanner
    stream: ScriptedStream
    emitter: RecordingEmitter
    parts: list[str]

    def context(self, settings: Settings | None = None) -> SqlContext:
        deps = SqlDependencies(
            planner=self.planner,
            gateway=self.stream,
            session_factory=build_session_factory(self.engine),
            settings=settings or self.settings,
        )
        return SqlContext(run=self.emitter, deps=deps, history=[], parts=self.parts)


@pytest.fixture
async def agent(sql_settings: Settings) -> AsyncIterator[AgentHarness]:
    engine = build_engine(sql_settings.app_db_path)
    try:
        yield AgentHarness(sql_settings, engine, ScriptedPlanner(), ScriptedStream(), RecordingEmitter(), [])
    finally:
        await engine.dispose()


async def test_happy_path_uses_one_plan_call_and_one_answer_call(agent: AgentHarness) -> None:
    agent.planner.replies = [plan_reply(GOOD_SQL)]

    state = await sql_answer(agent.context(), "Which region has the most revenue?", ALICE)

    assert len(agent.planner.calls) == 1
    assert len(agent.stream.calls) == 1
    assert "".join(agent.parts) == "North leads with 150 in sales.csv."
    assert agent.emitter.ended_nodes() == ["schema_linked", "sql_generated", "sql_validated", "sql_executed", "answer"]
    assert state.extra is not None
    assert state.extra.rows == [["North", 150.0], ["South", 80.5]]
    assert state.extra.sql.endswith("LIMIT 200")
    assert [ref.label for ref in state.extra.tables_used] == ["sales.csv"]
    plan_prompt = agent.planner.calls[0][1]["content"]
    assert "ds_alice_sales" in plan_prompt and "ds_bob_salaries" not in plan_prompt
    assert '"North"' in plan_prompt
    answer_prompt = agent.stream.calls[0][1]["content"]
    assert "North | 150.0" in answer_prompt and "sales.csv" in answer_prompt


async def test_failed_query_is_repaired_with_the_exact_error(agent: AgentHarness) -> None:
    agent.planner.replies = [plan_reply("SELECT territory FROM ds_alice_sales"), plan_reply(GOOD_SQL)]

    state = await sql_answer(agent.context(), "Revenue by region?", ALICE)

    assert len(agent.planner.calls) == 2
    assert len(agent.stream.calls) == 1
    repair_request = agent.planner.calls[1][-1]["content"]
    assert "SELECT territory FROM ds_alice_sales" in repair_request
    assert "no such column: territory" in repair_request
    assert "sql_repair" in agent.emitter.ended_nodes()
    assert state.extra is not None and state.extra.error is None


async def test_another_users_table_is_refused_and_repaired(agent: AgentHarness) -> None:
    agent.planner.replies = [plan_reply("SELECT * FROM ds_bob_salaries", ["ds_bob_salaries"]), plan_reply(GOOD_SQL)]

    state = await sql_answer(agent.context(), "Show salaries", ALICE)

    assert "Unknown table ds_bob_salaries" in agent.planner.calls[1][-1]["content"]
    assert state.extra is not None and [ref.table_name for ref in state.extra.tables_used] == ["ds_alice_sales"]


async def test_repairs_stop_after_the_configured_attempts(agent: AgentHarness) -> None:
    agent.planner.replies = [plan_reply("DELETE FROM ds_alice_sales"), plan_reply("DROP TABLE ds_alice_sales")]

    state = await sql_answer(agent.context(), "Remove everything", ALICE)

    assert len(agent.planner.calls) == 2
    assert agent.stream.calls == []
    assert "couldn't build a working query" in "".join(agent.parts)
    assert state.extra is not None and state.extra.error is not None and "DROP" in state.extra.error
    assert agent.emitter.trace_end("answer")["total_chat_requests"] == 2


async def test_invalid_json_uses_the_repair_budget(agent: AgentHarness) -> None:
    agent.planner.replies = ["Sure! Here is the query: SELECT 1", plan_reply(GOOD_SQL)]

    state = await sql_answer(agent.context(), "Revenue by region?", ALICE)

    assert len(agent.planner.calls) == 2
    assert "not a valid JSON plan" in agent.planner.calls[1][-1]["content"]
    assert state.result is not None


async def test_unanswerable_question_stops_after_one_request(agent: AgentHarness) -> None:
    agent.planner.replies = [
        json.dumps({"answerable": False, "sql": "", "explanation": "The tables only hold regional sales."})
    ]

    state = await sql_answer(agent.context(), "Why did Warren Buffett die?", ALICE)

    assert len(agent.planner.calls) == 1
    assert agent.stream.calls == []
    reply = "".join(agent.parts)
    assert "can't answer" in reply and "The tables only hold regional sales." in reply
    assert "sales.csv" in reply
    assert agent.emitter.ended_nodes() == ["schema_linked", "sql_generated", "answer"]
    assert state.extra is None
    assert agent.emitter.trace_end("answer")["total_chat_requests"] == 1


async def test_a_repair_may_also_decline(agent: AgentHarness) -> None:
    agent.planner.replies = ["{}", json.dumps({"answerable": False, "explanation": "No such data."})]

    await sql_answer(agent.context(), "Who won the 1998 World Cup?", ALICE)

    assert len(agent.planner.calls) == 2
    assert agent.stream.calls == []
    assert "No such data." in "".join(agent.parts)


async def test_answerable_plan_without_sql_is_repaired(agent: AgentHarness) -> None:
    agent.planner.replies = [json.dumps({"answerable": True, "sql": "  "}), plan_reply(GOOD_SQL)]

    state = await sql_answer(agent.context(), "Revenue by region?", ALICE)

    assert "contains no SQL" in agent.planner.calls[1][-1]["content"]
    assert state.result is not None


async def test_user_without_tables_makes_no_requests(agent: AgentHarness) -> None:
    state = await sql_answer(agent.context(), "Anything?", "user-nobody")

    assert agent.planner.calls == [] and agent.stream.calls == []
    assert "".join(agent.parts) == NO_TABLES_MESSAGE
    assert state.extra is None


async def test_summary_can_be_turned_off(agent: AgentHarness) -> None:
    agent.planner.replies = [plan_reply(GOOD_SQL)]
    settings = agent.settings.model_copy(update={"sql_summarize": False})

    await sql_answer(agent.context(settings), "Revenue by region?", ALICE)

    assert agent.stream.calls == []
    assert "".join(agent.parts) == "Here is the result: 2 rows from sales.csv."


def catalog_table(name: str, columns: list[str], filename: str) -> CatalogTable:
    catalog = DatasetCatalog(
        table_name=name,
        source_table="table_1",
        row_count=1,
        columns=[DatasetColumn(name=column, source_name=column, type="TEXT") for column in columns],
    )
    return CatalogTable(table_name=name, document_id=name, filename=filename, catalog=catalog)


def test_schema_linking_picks_matching_tables_when_there_are_many_columns() -> None:
    tables = [
        catalog_table("ds_sales", ["region", "revenue", "units"], "sales.csv"),
        catalog_table("ds_staff", ["employee_name", "department", "hired_on"], "staff.xlsx"),
        catalog_table("ds_weather", ["city", "temperature", "rainfall"], "weather.csv"),
    ]

    linked = link_tables("Total revenue per region", tables, max_tables=5, all_columns_limit=4)
    everything = link_tables("Total revenue per region", tables, max_tables=5, all_columns_limit=40)
    nothing = link_tables("hello there", tables, max_tables=2, all_columns_limit=4)

    assert [table.table_name for table in linked.tables] == ["ds_sales"]
    assert "word overlap" in linked.reason
    assert len(everything.tables) == 3 and "every table" in everything.reason
    assert [table.table_name for table in nothing.tables] == ["ds_sales", "ds_staff"]
    assert "no table matched" in nothing.reason


def test_schema_linking_matches_plurals_and_departments() -> None:
    tables = [
        catalog_table("ds_sales", ["region", "revenue"], "sales.csv"),
        catalog_table("ds_staff", ["employee_name", "department"], "staff.xlsx"),
    ]

    linked = link_tables("How many employees in each department?", tables, max_tables=1, all_columns_limit=1)

    assert [table.table_name for table in linked.tables] == ["ds_staff"]


@pytest.fixture
def api(sql_settings: Settings) -> Iterator[tuple[TestClient, ScriptedPlanner, dict[str, str]]]:
    planner = ScriptedPlanner()
    stream = ScriptedStream()
    app = create_app(sql_settings)
    app.dependency_overrides[get_sql_planner] = lambda: planner
    app.dependency_overrides[get_chat_gateway] = lambda: stream
    app.dependency_overrides[get_structured_gateway] = UnexpectedStructuredCall
    headers = {"Authorization": f"Bearer {create_access_token(ALICE, sql_settings)}"}
    with TestClient(app) as client:
        yield client, planner, headers


def test_chat_endpoint_answers_in_data_mode_and_saves_the_result(
    api: tuple[TestClient, ScriptedPlanner, dict[str, str]],
) -> None:
    client, planner, headers = api
    planner.replies = [plan_reply(GOOD_SQL)]
    thread_id = client.post("/threads", json={}, headers=headers).json()["id"]

    response = client.post(
        f"/threads/{thread_id}/chat", json={"content": "Revenue by region?", "mode": "data"}, headers=headers
    )

    assert response.status_code == 200
    for node in ("schema_linked", "sql_generated", "sql_validated", "sql_executed", "answer"):
        assert f'"node": "{node}"' in response.text
    messages = client.get(f"/threads/{thread_id}/messages", headers=headers).json()["messages"]
    extra = messages[-1]["extra"]
    assert extra["kind"] == "sql"
    assert extra["columns"] == ["region", "total"]
    assert extra["rows"] == [["North", 150.0], ["South", 80.5]]
    assert extra["tables_used"][0]["label"] == "sales.csv"
    assert messages[0]["extra"] is None
