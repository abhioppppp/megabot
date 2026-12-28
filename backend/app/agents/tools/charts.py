from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, ToolRegistry
from app.ingestion.table_loading import DatasetColumn
from app.schemas.threads import ChartKind, ChartPoint, ChartResult
from app.services.sql_catalog import CatalogTable, load_user_catalog
from app.services.sql_executor import (
    SqlExecutionError,
    SqlExecutionRequest,
    SqlResultSet,
    run_readonly_query,
)
from app.services.sql_validator import SqlValidationError, validate_sql

Aggregate = Literal["sum", "avg", "count", "min", "max"]

DEFAULT_LIMIT = 20
MAX_LIMIT = 50
IDENTIFIER_PATTERN = r"^[A-Za-z0-9_]+$"
NUMERIC_TYPES = frozenset({"INTEGER", "REAL"})
NUMERIC_AGGREGATES: frozenset[Aggregate] = frozenset({"sum", "avg"})
BLANK_LABEL = "(blank)"
VALUE_DECIMALS = 2
AGGREGATE_SQL: dict[Aggregate, str] = {"sum": "SUM", "avg": "AVG", "count": "COUNT", "min": "MIN", "max": "MAX"}
AGGREGATE_WORDS: dict[Aggregate, str] = {
    "sum": "Total",
    "avg": "Average",
    "count": "Count",
    "min": "Minimum",
    "max": "Maximum",
}

MAKE_CHART_DESCRIPTION = (
    "Draws a bar, line or pie chart of the user's table with the given ds_ name by grouping on x_column and aggregating "
    "y_column with sum, avg, count, min or max. "
    "Use it when the user asks to chart, plot, graph or visualise their data; table must be a ds_ table name "
    "from the catalog and both columns must belong to it, and y_column may be left out only for count. "
    "Do not use it for documents, for questions that only need a number or a list, or for data the user has "
    "not uploaded."
)
MAKE_CHART_EXAMPLES = (
    "show sales by region as a bar chart",
    "plot the number of orders per month as a line chart",
    "pie chart of revenue by product",
)


class MakeChartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table: str = Field(min_length=1, max_length=128, description="A ds_ table name")
    x_column: str = Field(min_length=1, max_length=128, pattern=IDENTIFIER_PATTERN, description="Column to group by")
    y_column: str | None = Field(
        default=None, min_length=1, max_length=128, pattern=IDENTIFIER_PATTERN, description="Column to aggregate"
    )
    aggregate: Aggregate = "sum"
    kind: ChartKind = "bar"
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT)

    @model_validator(mode="after")
    def require_value_column(self) -> Self:
        if self.y_column is None and self.aggregate != "count":
            raise ValueError("y_column is required unless aggregate is count")
        return self


def has_columns(table: CatalogTable, wanted: set[str]) -> bool:
    return wanted <= {column.name.lower() for column in table.catalog.columns}


def requested_columns(args: MakeChartInput) -> set[str]:
    return {name.lower() for name in (args.x_column, args.y_column) if name is not None}


def find_table(tables: list[CatalogTable], args: MakeChartInput) -> CatalogTable:
    wanted = args.table.lower()
    for table in tables:
        if table.table_name == wanted:
            return table
    matching = [table for table in tables if has_columns(table, requested_columns(args))]
    if len(matching) == 1:
        return matching[0]
    raise ToolError(f"you have no table named {args.table}")


def chart_title(table: CatalogTable, label: DatasetColumn, y_label: str, args: MakeChartInput) -> str:
    title = f"{y_label} by {label.name}"
    return title if table.table_name == args.table.lower() else f"{title} from {table.filename}"


def find_column(table: CatalogTable, name: str) -> DatasetColumn:
    wanted = name.lower()
    for column in table.catalog.columns:
        if column.name.lower() == wanted:
            return column
    raise ToolError(f"the table {table.table_name} has no column named {name}")


def quoted(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def aggregate_expression(aggregate: Aggregate, value_column: DatasetColumn | None) -> str:
    target = "*" if value_column is None else quoted(value_column.name)
    return f"{AGGREGATE_SQL[aggregate]}({target})"


def chart_sql(table: str, label: DatasetColumn, value: DatasetColumn | None, args: MakeChartInput) -> str:
    order = "label ASC" if args.kind == "line" else "value DESC"
    return (
        f"SELECT {quoted(label.name)} AS label, {aggregate_expression(args.aggregate, value)} AS value "
        f"FROM {quoted(table)} GROUP BY {quoted(label.name)} ORDER BY {order} LIMIT {args.limit}"
    )


def check_numeric(column: DatasetColumn | None, aggregate: Aggregate) -> None:
    if column is not None and aggregate in NUMERIC_AGGREGATES and column.type.upper() not in NUMERIC_TYPES:
        raise ToolError(f"the column {column.name} holds text, so it cannot be used with {aggregate}")


def chart_value(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0.0
    return round(float(value), VALUE_DECIMALS)


def chart_points(result: SqlResultSet) -> list[ChartPoint]:
    return [
        ChartPoint(label=BLANK_LABEL if label is None else str(label), value=chart_value(value))
        for label, value in (row[:2] for row in result.rows)
    ]


def value_label(args: MakeChartInput, value: DatasetColumn | None) -> str:
    word = AGGREGATE_WORDS[args.aggregate]
    return f"{word} of rows" if value is None else f"{word} of {value.name}"


async def run_chart_query(sql: str, table: str, args: MakeChartInput, context: ToolContext) -> SqlResultSet:
    settings = context.settings
    max_rows = min(args.limit, settings.sql_max_rows)
    try:
        validated = validate_sql(sql, [table], max_rows)
        request = SqlExecutionRequest(
            database_path=settings.datasets_db_path,
            sql=validated.sql,
            allowed_tables=frozenset({table}),
            max_rows=max_rows,
            timeout_seconds=settings.sql_timeout_seconds,
        )
        return await run_readonly_query(request)
    except (SqlValidationError, SqlExecutionError) as error:
        raise ToolError(f"the chart query failed: {error}") from error


async def make_chart(args: MakeChartInput, context: ToolContext) -> ToolOutput:
    table = find_table(await load_user_catalog(context.session_factory, context.user_id), args)
    label = find_column(table, args.x_column)
    value = None if args.y_column is None else find_column(table, args.y_column)
    check_numeric(value, args.aggregate)
    result = await run_chart_query(chart_sql(table.table_name, label, value, args), table.table_name, args, context)
    y_label = value_label(args, value)
    chart = ChartResult(
        kind=args.kind,
        title=chart_title(table, label, y_label, args),
        x_label=label.name,
        y_label=y_label,
        data=chart_points(result),
    )
    return chart.model_dump(mode="json")


def register_make_chart(registry: ToolRegistry) -> None:
    registry.register("make_chart", MAKE_CHART_DESCRIPTION, MakeChartInput, make_chart, examples=MAKE_CHART_EXAMPLES)
