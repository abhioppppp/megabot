from collections.abc import Iterable
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

SQL_DIALECT = "sqlite"
DATASET_TABLE_PREFIX = "ds_"
RESERVED_NAME_PREFIXES: tuple[str, ...] = ("sqlite_", "pragma_", DATASET_TABLE_PREFIX)
SYSTEM_NAME_PREFIXES: tuple[str, ...] = ("sqlite_", "pragma_")

SAFE_FUNCTIONS: frozenset[str] = frozenset(
    {
        "abs", "avg", "ceil", "ceiling", "coalesce", "count", "cume_dist", "date", "datetime",
        "dense_rank", "first_value", "floor", "format", "glob", "group_concat", "ifnull", "iif",
        "instr", "julianday", "lag", "last_value", "lead", "length", "like", "lower", "ltrim",
        "max", "min", "mod", "nth_value", "ntile", "nullif", "percent_rank", "pow", "power",
        "printf", "rank", "replace", "round", "row_number", "rtrim", "sign", "sqrt",
        "string_agg", "strftime", "substr", "substring", "sum", "time", "total", "trim",
        "typeof", "unixepoch", "upper",
    }
)

FORBIDDEN_NODE_NAMES: tuple[str, ...] = (
    "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "AlterTable", "TruncateTable",
    "Command", "Pragma", "Attach", "Detach", "Transaction", "Commit", "Rollback", "Use", "Set",
    "LoadData", "Copy", "Analyze", "Into",
)
FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = tuple(
    node for name in FORBIDDEN_NODE_NAMES if isinstance(node := getattr(exp, name, None), type)
)
QUERY_ROOTS: tuple[type[exp.Expression], ...] = (exp.Select, exp.Union, exp.Intersect, exp.Except)


class SqlValidationError(Exception):
    pass


@dataclass(frozen=True)
class ValidatedSql:
    sql: str
    tables: list[str]


def parse_single_statement(sql: str) -> exp.Expression:
    try:
        parsed = sqlglot.parse(sql, read=SQL_DIALECT)
    except SqlglotError as error:
        raise SqlValidationError(f"The SQL could not be parsed: {error}") from error
    statements = [
        statement
        for statement in parsed
        if isinstance(statement, exp.Expression) and not isinstance(statement, exp.Semicolon)
    ]
    if len(statements) != 1:
        raise SqlValidationError(f"Exactly one SQL statement is allowed, found {len(statements)}")
    return statements[0]


def require_select_root(tree: exp.Expression) -> None:
    if not isinstance(tree, QUERY_ROOTS):
        raise SqlValidationError(f"Only SELECT queries are allowed, not {tree.key.upper()}")


def reject_forbidden_nodes(tree: exp.Expression) -> None:
    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise SqlValidationError(f"{node.key.upper()} is not allowed; only SELECT queries can run")


def function_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).lower()
    return node.sql_name().lower()


def reject_unsafe_functions(tree: exp.Expression) -> None:
    for node in tree.find_all(exp.Anonymous):
        name = function_name(node)
        if name not in SAFE_FUNCTIONS:
            raise SqlValidationError(f"The function {name}() is not allowed")


def cte_names(tree: exp.Expression) -> set[str]:
    names: set[str] = set()
    for cte in tree.find_all(exp.CTE):
        name = cte.alias_or_name.lower()
        if name.startswith(RESERVED_NAME_PREFIXES):
            raise SqlValidationError(f"The CTE name {name} is reserved; choose another name")
        names.add(name)
    return names


def referenced_table(table: exp.Table, ctes: set[str], allowed: frozenset[str]) -> str | None:
    name = table.name.lower()
    if table.args.get("db") is not None or table.args.get("catalog") is not None:
        raise SqlValidationError(f"Schema-qualified table names are not allowed: {table.sql(dialect=SQL_DIALECT)}")
    if name.startswith(SYSTEM_NAME_PREFIXES):
        raise SqlValidationError(f"System table {name} cannot be queried")
    if name in ctes:
        return None
    if name not in allowed:
        raise SqlValidationError(f"Unknown table {name}; use only the tables listed in the schema")
    return name


def referenced_tables(tree: exp.Expression, allowed: frozenset[str]) -> list[str]:
    ctes = cte_names(tree)
    tables: list[str] = []
    for table in tree.find_all(exp.Table):
        if not table.name:
            raise SqlValidationError("Table-valued functions are not allowed in FROM")
        name = referenced_table(table, ctes, allowed)
        if name is not None and name not in tables:
            tables.append(name)
    return tables


def limit_value(limit: exp.Expression | None) -> int | None:
    if limit is None:
        return None
    value = limit.args.get("expression")
    if isinstance(value, exp.Literal) and value.is_int:
        return int(value.this)
    return None


def apply_row_limit(tree: exp.Expression, max_rows: int) -> exp.Expression:
    current = limit_value(tree.args.get("limit"))
    if current is not None and current <= max_rows:
        return tree
    tree.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))
    return tree


def validate_sql(sql: str, allowed_tables: Iterable[str], max_rows: int) -> ValidatedSql:
    allowed = frozenset(name.lower() for name in allowed_tables)
    tree = parse_single_statement(sql)
    require_select_root(tree)
    reject_forbidden_nodes(tree)
    reject_unsafe_functions(tree)
    tables = referenced_tables(tree, allowed)
    limited = apply_row_limit(tree, max_rows)
    return ValidatedSql(sql=limited.sql(dialect=SQL_DIALECT, comments=False), tables=tables)
