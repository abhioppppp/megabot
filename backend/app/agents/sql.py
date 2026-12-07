import math
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.rag import StreamingGateway
from app.agents.trace import TraceEmitter, trace_step
from app.agents.untrusted import UNTRUSTED_RULE
from app.core.config import Settings
from app.llm.structured import (
    InvalidStructuredOutput,
    parse_structured_output,
    schema_instruction,
)
from app.llm.types import ChatMessage, LLMResult, Tier
from app.schemas.threads import SqlResultExtra, SqlTableRef
from app.services.sql_catalog import (
    CatalogTable,
    SchemaLink,
    describe_tables,
    link_tables,
    load_user_catalog,
)
from app.services.sql_executor import (
    SqlExecutionError,
    SqlExecutionRequest,
    SqlResultSet,
    run_readonly_query,
)
from app.services.sql_validator import SqlValidationError, ValidatedSql, validate_sql

PLAN_TIER: Tier = "answer"
ANSWER_TIER: Tier = "answer"
STORED_RESULT_ROWS = 50
VALUE_PREVIEW_CHARACTERS = 80
DECIMAL_PLACES = 2
SMALL_NUMBER_SIGNIFICANT_DIGITS = 3

DEFAULT_DECLINE_REASON = "The question is not about anything in your tables."

NO_TABLES_MESSAGE = (
    "You don't have any data tables yet. Upload a CSV or Excel file on the Documents page, "
    "then ask again in **Data** mode."
)

PLAN_PROMPT = (
    "You write one SQLite query that answers the user's latest question using only the tables below.\n"
    "Rules:\n"
    "- SQLite dialect, exactly one statement, SELECT only (WITH ... SELECT is fine).\n"
    "- Use only the listed tables and columns with their exact names; wrap a name in double quotes "
    "if it is not a plain word.\n"
    "- Never use PRAGMA, ATTACH, recursive CTEs, system tables or table-valued functions.\n"
    "- Prefer aggregates that return few rows; add ORDER BY when ranking and alias computed columns.\n"
    "- tables_used lists the tables the query reads; explanation is one short sentence.\n"
    "- If these tables cannot answer the question, set answerable to false, leave sql empty and use "
    "explanation to say briefly what the tables contain instead. Never write a query that does not "
    "answer the question.\n\n"
    "Tables:\n\n"
)

PARTIAL_QUESTION_PROMPT = (
    "The user's message may also ask for things that are answered elsewhere, from their documents or a "
    "tool. Write SQL only for the part these tables can answer and ignore the rest. Set answerable to "
    "false only when no part of the message can be answered from these tables."
)

DOCUMENT_CONTEXT_PROMPT = (
    "Passages from the user's documents that mention entities relevant to the question. When the question "
    "is about entities named here, filter on their names, for example WHERE name IN ('A', 'B'). Match the "
    "spelling used in the table's sample values.\n"
    + UNTRUSTED_RULE
    + "\n\n"
)

ANSWER_PROMPT = (
    "You are GenWorksBot. Answer the user's question in two or three sentences using only the SQL result "
    "below. State the key numbers directly and name the source tables by their file names. If the "
    "result has no rows, say that nothing matched. Do not repeat the SQL and do not invent values."
)


class SqlPlan(BaseModel):
    answerable: bool = True
    tables_used: list[str] = Field(default_factory=list)
    sql: str = ""
    explanation: str = ""


class PlannerGateway(Protocol):
    async def chat(self, messages: Sequence[ChatMessage], tier: Tier, json_output: bool = False) -> LLMResult: ...


@dataclass(frozen=True)
class SqlDependencies:
    planner: PlannerGateway
    gateway: StreamingGateway
    session_factory: async_sessionmaker[AsyncSession]
    settings: Settings


@dataclass
class SqlState:
    question: str
    user_id: str
    catalog: list[CatalogTable] = field(default_factory=list)
    link: SchemaLink | None = None
    plan: SqlPlan | None = None
    validated: ValidatedSql | None = None
    result: SqlResultSet | None = None
    error: str | None = None
    declined: str | None = None
    chat_requests: int = 0
    extra: SqlResultExtra | None = None


@dataclass
class PlanAttempt:
    plan: SqlPlan | None
    raw_text: str
    error: str | None


@dataclass
class SqlContext:
    run: TraceEmitter
    deps: SqlDependencies
    history: list[ChatMessage]
    parts: list[str]
    state: SqlState | None = None

    async def emit_token(self, text: str) -> None:
        self.parts.append(text)
        await self.run.emit("token", {"text": text})

    def extra(self) -> SqlResultExtra | None:
        return None if self.state is None else self.state.extra


def allowed_tables(state: SqlState) -> frozenset[str]:
    return frozenset(table.table_name for table in state.catalog)


def document_context_message(document_context: str) -> ChatMessage:
    return {"role": "system", "content": DOCUMENT_CONTEXT_PROMPT + document_context}


def plan_messages(
    link: SchemaLink,
    history: Sequence[ChatMessage],
    question: str,
    document_context: str | None = None,
    partial: bool = False,
) -> list[ChatMessage]:
    context = [document_context_message(document_context)] if document_context else []
    partial_note: list[ChatMessage] = [{"role": "system", "content": PARTIAL_QUESTION_PROMPT}] if partial else []
    return [
        schema_instruction(SqlPlan),
        {"role": "system", "content": PLAN_PROMPT + describe_tables(link.tables)},
        *partial_note,
        *context,
        *history,
        {"role": "user", "content": question},
    ]


def repair_messages(messages: list[ChatMessage], attempt: PlanAttempt, failing_sql: str) -> list[ChatMessage]:
    return [
        *messages,
        {"role": "assistant", "content": attempt.raw_text},
        {
            "role": "user",
            "content": (
                f"That did not work.\nSQL: {failing_sql}\nError: {attempt.error}\n"
                "Reply again with only the corrected JSON object."
            ),
        },
    ]


async def link_schema(ctx: SqlContext, state: SqlState) -> None:
    settings = ctx.deps.settings
    async with trace_step(ctx.run, "schema_linked", {"question": state.question}) as step:
        state.catalog = await load_user_catalog(ctx.deps.session_factory, state.user_id)
        if not state.catalog:
            step.record(tables=[], reason="the user has no data tables")
            return
        state.link = link_tables(
            state.question, state.catalog, settings.sql_link_max_tables, settings.sql_link_all_columns
        )
        step.record(**state.link.as_trace())


async def request_plan(ctx: SqlContext, state: SqlState, messages: list[ChatMessage], node: str, data: dict[str, object]) -> PlanAttempt:
    async with trace_step(ctx.run, node, data) as step:
        result = await ctx.deps.planner.chat(messages, PLAN_TIER, json_output=True)
        state.chat_requests += 1
        step.record(model=result.model, chat_requests=1)
        try:
            plan = parse_structured_output(SqlPlan, result.text)
        except InvalidStructuredOutput as problem:
            error = f"The reply was not a valid JSON plan: {problem}"
            step.record(error=error)
            return PlanAttempt(plan=None, raw_text=result.text, error=error)
        if plan.answerable and not plan.sql.strip():
            error = "The plan says the question is answerable but contains no SQL"
            step.record(error=error)
            return PlanAttempt(plan=None, raw_text=result.text, error=error)
        step.record(answerable=plan.answerable, sql=plan.sql, explanation=plan.explanation, tables_used=plan.tables_used)
        return PlanAttempt(plan=plan, raw_text=result.text, error=None)


async def validate_plan(ctx: SqlContext, state: SqlState, plan: SqlPlan) -> ValidatedSql:
    async with trace_step(ctx.run, "sql_validated", {"sql": plan.sql}) as step:
        validated = validate_sql(plan.sql, allowed_tables(state), ctx.deps.settings.sql_max_rows)
        step.record(valid=True, sql=validated.sql, tables=validated.tables)
        return validated


async def execute_plan(ctx: SqlContext, state: SqlState, validated: ValidatedSql) -> SqlResultSet:
    settings = ctx.deps.settings
    request = SqlExecutionRequest(
        database_path=settings.datasets_db_path,
        sql=validated.sql,
        allowed_tables=allowed_tables(state),
        max_rows=settings.sql_max_rows,
        timeout_seconds=settings.sql_timeout_seconds,
    )
    async with trace_step(ctx.run, "sql_executed", {"sql": validated.sql}) as step:
        result = await run_readonly_query(request)
        step.record(rows=result.row_count, truncated=result.truncated, elapsed_ms=result.elapsed_ms, columns=result.columns)
        return result


async def run_plan(ctx: SqlContext, state: SqlState, plan: SqlPlan) -> str | None:
    state.plan = plan
    try:
        validated = await validate_plan(ctx, state, plan)
        result = await execute_plan(ctx, state, validated)
    except (SqlValidationError, SqlExecutionError) as error:
        return str(error)
    state.validated, state.result = validated, result
    return None


def failing_sql(attempt: PlanAttempt) -> str:
    return attempt.plan.sql if attempt.plan is not None else attempt.raw_text


def result_problem(result: SqlResultSet | None) -> str | None:
    if result is None:
        return None
    if not result.rows:
        return "The query returned no rows. Check filters, value spelling and letter case against the sample values."
    if all(value is None for row in result.rows for value in row):
        return "Every value in the result is null. Check the columns and the aggregation."
    return None


@dataclass(frozen=True)
class SqlSnapshot:
    plan: SqlPlan | None
    validated: ValidatedSql | None
    result: SqlResultSet | None


def take_snapshot(state: SqlState) -> SqlSnapshot:
    return SqlSnapshot(plan=state.plan, validated=state.validated, result=state.result)


def restore_snapshot(state: SqlState, snapshot: SqlSnapshot) -> None:
    state.plan, state.validated, state.result = snapshot.plan, snapshot.validated, snapshot.result


async def record_rules_verdict(ctx: SqlContext, problem: str) -> None:
    async with trace_step(ctx.run, "critic_verdict", {"kind": "rules", "attempt": 1}) as step:
        step.record(grounded=False, problem=problem, chat_requests=0)


async def retry_with_rules(
    ctx: SqlContext, state: SqlState, messages: list[ChatMessage], attempt: PlanAttempt, problem: str
) -> bool:
    flagged = PlanAttempt(plan=attempt.plan, raw_text=attempt.raw_text, error=problem)
    broken_sql = failing_sql(flagged)
    retry_messages = repair_messages(messages, flagged, broken_sql)
    data: dict[str, object] = {"attempt": 1, "strategy": "sql_repair", "problem": problem}
    async with trace_step(ctx.run, "critic_retry", data) as step:
        repair_data: dict[str, object] = {"attempt": 1, "failed_sql": broken_sql, "error": problem}
        retried = await request_plan(ctx, state, retry_messages, "sql_repair", repair_data)
        if retried.plan is None or not retried.plan.answerable:
            step.record(kept_original=True)
            return False
        error = await run_plan(ctx, state, retried.plan)
        improved = error is None and result_problem(state.result) is None
        step.record(kept_original=not improved, error=error)
        return improved


async def review_sql_result(ctx: SqlContext, state: SqlState, messages: list[ChatMessage], attempt: PlanAttempt) -> None:
    problem = result_problem(state.result)
    if problem is None:
        return
    await record_rules_verdict(ctx, problem)
    snapshot = take_snapshot(state)
    if not await retry_with_rules(ctx, state, messages, attempt, problem):
        restore_snapshot(state, snapshot)


async def plan_and_run(
    ctx: SqlContext, state: SqlState, link: SchemaLink, document_context: str | None = None, partial: bool = False
) -> None:
    messages = plan_messages(link, ctx.history, state.question, document_context, partial)
    attempt = await request_plan(ctx, state, messages, "sql_generated", {"tables": [t.table_name for t in link.tables]})
    repairs = 0
    while True:
        if attempt.plan is not None and not attempt.plan.answerable:
            state.declined = attempt.plan.explanation.strip() or DEFAULT_DECLINE_REASON
            return
        if attempt.plan is not None:
            attempt.error = await run_plan(ctx, state, attempt.plan)
            if attempt.error is None:
                if ctx.deps.settings.critic_enabled:
                    await review_sql_result(ctx, state, messages, attempt)
                return
        if repairs >= ctx.deps.settings.sql_repair_attempts:
            state.error = attempt.error
            return
        repairs += 1
        broken_sql = failing_sql(attempt)
        messages = repair_messages(messages, attempt, broken_sql)
        repair_data: dict[str, object] = {"attempt": repairs, "failed_sql": broken_sql, "error": attempt.error}
        attempt = await request_plan(ctx, state, messages, "sql_repair", repair_data)


def table_refs(state: SqlState, names: Sequence[str]) -> list[SqlTableRef]:
    by_name = {table.table_name: table for table in state.catalog}
    return [
        SqlTableRef(table_name=name, document_id=by_name[name].document_id, label=by_name[name].label)
        for name in names
        if name in by_name
    ]


def build_extra(state: SqlState) -> SqlResultExtra | None:
    if state.validated is not None and state.result is not None:
        result = state.result
        return SqlResultExtra(
            sql=state.validated.sql,
            explanation=state.plan.explanation if state.plan is not None else "",
            columns=result.columns,
            rows=result.rows[:STORED_RESULT_ROWS],
            row_count=result.row_count,
            truncated=result.truncated,
            tables_used=table_refs(state, state.validated.tables),
            elapsed_ms=result.elapsed_ms,
        )
    if state.plan is not None:
        return SqlResultExtra(sql=state.plan.sql, explanation=state.plan.explanation, error=state.error)
    return None


def format_float(value: float) -> str:
    if not math.isfinite(value):
        return str(value)
    if value.is_integer():
        return str(int(value))
    if abs(value) >= 1:
        return f"{value:.{DECIMAL_PLACES}f}".rstrip("0").rstrip(".")
    return f"{value:.{SMALL_NUMBER_SIGNIFICANT_DIGITS}g}"


def preview_value(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, float):
        return format_float(value)
    return str(value)[:VALUE_PREVIEW_CHARACTERS]


def result_table_text(result: SqlResultSet, limit: int) -> str:
    lines = [" | ".join(result.columns)]
    lines.extend(" | ".join(preview_value(value) for value in row) for row in result.rows[:limit])
    return "\n".join(lines)


def table_labels(refs: Sequence[SqlTableRef]) -> str:
    return ", ".join(ref.label for ref in refs) or "your data"


def answer_messages(question: str, result: SqlResultSet, extra: SqlResultExtra, limit: int) -> list[ChatMessage]:
    more = ", more rows exist" if result.truncated else ""
    content = (
        f"Question: {question}\n\nTables used: {table_labels(extra.tables_used)}\n\n"
        f"SQL:\n{extra.sql}\n\nResult ({result.row_count} rows{more}, first {limit} shown):\n"
        f"{result_table_text(result, limit)}"
    )
    return [{"role": "system", "content": ANSWER_PROMPT}, {"role": "user", "content": content}]


def plain_answer(extra: SqlResultExtra) -> str:
    rows = f"{extra.row_count}+" if extra.truncated else str(extra.row_count)
    noun = "row" if extra.row_count == 1 and not extra.truncated else "rows"
    return f"Here is the result: {rows} {noun} from {table_labels(extra.tables_used)}."


async def close_stream(iterator: AsyncIterator[str]) -> None:
    aclose = getattr(iterator, "aclose", None)
    if aclose is not None:
        await aclose()


async def stream_answer(ctx: SqlContext, messages: list[ChatMessage]) -> None:
    deltas = aiter(ctx.deps.gateway.chat_stream(messages, ANSWER_TIER))
    try:
        async for delta in deltas:
            await ctx.emit_token(delta)
    finally:
        await close_stream(deltas)


async def answer_from_result(ctx: SqlContext, state: SqlState, result: SqlResultSet, extra: SqlResultExtra) -> None:
    settings = ctx.deps.settings
    async with trace_step(ctx.run, "answer", {"summarize": settings.sql_summarize}) as step:
        if not settings.sql_summarize:
            await ctx.emit_token(plain_answer(extra))
            step.record(chat_requests=0)
            return
        await stream_answer(ctx, answer_messages(state.question, result, extra, settings.sql_summary_rows))
        state.chat_requests += 1
        step.record(chat_requests=1, total_chat_requests=state.chat_requests)


def declined_message(reason: str, catalog: Sequence[CatalogTable]) -> str:
    labels = ", ".join(dict.fromkeys(table.label for table in catalog))
    return (
        f"Your data can't answer that. {reason}\n\n"
        f"Tables available: {labels}.\n\n"
        "For general questions, switch to **Chat**."
    )


async def answer_declined(ctx: SqlContext, state: SqlState, reason: str) -> None:
    async with trace_step(ctx.run, "answer", {"summarize": False}) as step:
        await ctx.emit_token(declined_message(reason, state.catalog))
        step.record(skipped="the tables cannot answer the question", chat_requests=0, total_chat_requests=state.chat_requests)


def failure_message(error: str | None) -> str:
    return (
        "I couldn't build a working query for that question.\n\n"
        f"Last error: {error or 'unknown'}\n\n"
        "Try rephrasing it, or name the table or columns you mean."
    )


async def answer_with_failure(ctx: SqlContext, state: SqlState) -> None:
    async with trace_step(ctx.run, "answer", {"summarize": False}) as step:
        await ctx.emit_token(failure_message(state.error))
        step.record(skipped="no working query", chat_requests=0, total_chat_requests=state.chat_requests)


async def query_data(
    ctx: SqlContext, question: str, user_id: str, document_context: str | None = None, partial: bool = False
) -> SqlState:
    state = SqlState(question=question, user_id=user_id)
    ctx.state = state
    await link_schema(ctx, state)
    if state.link is None:
        return state
    await plan_and_run(ctx, state, state.link, document_context, partial)
    if state.declined is None:
        state.extra = build_extra(state)
    return state


async def sql_answer(ctx: SqlContext, question: str, user_id: str) -> SqlState:
    state = await query_data(ctx, question, user_id)
    if state.link is None:
        await ctx.emit_token(NO_TABLES_MESSAGE)
        return state
    if state.declined is not None:
        await answer_declined(ctx, state, state.declined)
        return state
    if state.result is None or state.extra is None:
        await answer_with_failure(ctx, state)
        return state
    await answer_from_result(ctx, state, state.result, state.extra)
    return state
