from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.tools.registry import ToolDescription, ToolRegistry
from app.agents.tools.signatures import tool_signature
from app.llm.types import ChatMessage
from app.models import Document
from app.services.sql_catalog import CatalogTable, identifier_tokens, load_user_catalog

DocumentKind = Literal["prose", "table", "hybrid"]

STORE_KINDS: dict[str, DocumentKind] = {"vector": "prose", "sql": "table", "both": "hybrid"}
SEARCHABLE_KINDS: frozenset[DocumentKind] = frozenset({"prose", "hybrid"})
READY_STATUS = "ready"
DESCRIPTION_CHARACTERS = 60
QUESTION_WEIGHT = 3
EARLIER_QUESTION_WEIGHT = 1
TRUNCATION_NOTE = "\n(catalog truncated)"
SECTION_SEPARATOR = "\n\n"
TOOLS_SHARE = 0.6
DOCUMENTS_SHARE = 0.5
TOOLS_HEADING = "Tools (arguments marked ? are optional)"


@dataclass(frozen=True)
class CatalogDocument:
    name: str
    kind: DocumentKind


@dataclass(frozen=True)
class CatalogColumn:
    name: str
    description: str


@dataclass(frozen=True)
class CatalogTableEntry:
    table_name: str
    label: str
    columns: list[CatalogColumn]
    hidden_columns: int


@dataclass(frozen=True)
class PlannerCatalog:
    documents: list[CatalogDocument] = field(default_factory=list)
    tables: list[CatalogTableEntry] = field(default_factory=list)
    tools: list[ToolDescription] = field(default_factory=list)
    column_names: frozenset[str] = frozenset()

    @property
    def has_documents(self) -> bool:
        return any(document.kind in SEARCHABLE_KINDS for document in self.documents)

    @property
    def has_tables(self) -> bool:
        return bool(self.tables)

    @property
    def has_tools(self) -> bool:
        return bool(self.tools)

    @property
    def is_empty(self) -> bool:
        return not (self.has_documents or self.has_tables or self.has_tools)

    def tool_names(self) -> set[str]:
        return {tool["name"] for tool in self.tools}


def table_entry(table: CatalogTable, columns_per_table: int) -> CatalogTableEntry:
    columns = [
        CatalogColumn(column.name, (column.description or "")[:DESCRIPTION_CHARACTERS])
        for column in table.catalog.columns[:columns_per_table]
    ]
    hidden = max(len(table.catalog.columns) - columns_per_table, 0)
    return CatalogTableEntry(table.table_name, table.label, columns, hidden)


async def load_documents(session_factory: async_sessionmaker[AsyncSession], user_id: str) -> list[CatalogDocument]:
    statement = (
        select(Document.filename, Document.store)
        .where(Document.user_id == user_id, Document.status == READY_STATUS)
        .order_by(Document.created_at.desc())
    )
    async with session_factory() as session:
        rows = (await session.execute(statement)).all()
    return [CatalogDocument(filename, STORE_KINDS[store]) for filename, store in rows if store in STORE_KINDS]


async def build_catalog(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: str,
    registry: ToolRegistry,
    columns_per_table: int,
) -> PlannerCatalog:
    documents = await load_documents(session_factory, user_id)
    tables = await load_user_catalog(session_factory, user_id)
    column_names = frozenset(column.name.lower() for table in tables for column in table.catalog.columns)
    return PlannerCatalog(
        documents=documents,
        tables=[table_entry(table, columns_per_table) for table in tables],
        tools=registry.list_for_planner(),
        column_names=column_names,
    )


def table_words(table: CatalogTableEntry) -> set[str]:
    columns = " ".join(f"{column.name} {column.description}" for column in table.columns)
    return identifier_tokens(f"{table.label} {columns}")


def previous_question(history: Sequence[ChatMessage]) -> str:
    return next((message["content"] for message in reversed(history) if message["role"] == "user"), "")


def most_relevant_first(catalog: PlannerCatalog, question: str, history: Sequence[ChatMessage]) -> PlannerCatalog:
    asked = identifier_tokens(question)
    asked_before = identifier_tokens(previous_question(history))

    def relevance(words: set[str]) -> int:
        return QUESTION_WEIGHT * len(words & asked) + EARLIER_QUESTION_WEIGHT * len(words & asked_before)

    return replace(
        catalog,
        documents=sorted(catalog.documents, key=lambda document: -relevance(identifier_tokens(document.name))),
        tables=sorted(catalog.tables, key=lambda table: -relevance(table_words(table))),
    )


def render_column(column: CatalogColumn) -> str:
    return f"{column.name} ({column.description})" if column.description else column.name


def render_table(table: CatalogTableEntry) -> str:
    columns = ", ".join(render_column(column) for column in table.columns)
    more = f", +{table.hidden_columns} more" if table.hidden_columns else ""
    return f"- {table.table_name} from {table.label}: {columns}{more}"


def readable_name(filename: str) -> str:
    return " ".join(filename.replace("_", " ").split())


def render_document(document: CatalogDocument) -> str:
    return f"- {readable_name(document.name)} ({document.kind})"


def render_tool(tool: ToolDescription) -> str:
    return f"- {tool_signature(tool)}: {tool['description']}"


def render_section(title: str, lines: list[str]) -> str:
    return f"{title}:\n" + ("\n".join(lines) if lines else "- none")


def fit_section(title: str, lines: list[str], room: int) -> str:
    text = render_section(title, lines)
    if len(text) <= room:
        return text
    cut = text[: max(room - len(TRUNCATION_NOTE), 0)]
    whole_lines = cut.rsplit("\n", 1)[0] if cut.count("\n") > 1 else cut
    return whole_lines + TRUNCATION_NOTE


def shared_room(room: int, share: float, size_of_the_rest: int) -> int:
    return max(int(room * share), room - size_of_the_rest)


def render_short_tool(tool: ToolDescription) -> str:
    first_sentence = tool["description"].split(". ", 1)[0].rstrip(".")
    return f"- {tool_signature(tool)}: {first_sentence}."


def fit_tool_lines(tools: list[ToolDescription], room: int) -> list[str]:
    lines = [render_tool(tool) for tool in tools]
    for index in sorted(range(len(lines)), key=lambda position: -len(lines[position])):
        if len(render_section(TOOLS_HEADING, lines)) <= room:
            break
        lines[index] = render_short_tool(tools[index])
    return lines


def render_catalog(catalog: PlannerCatalog, max_characters: int) -> str:
    document_lines = [render_document(document) for document in catalog.documents]
    table_lines = [render_table(table) for table in catalog.tables]
    room = max_characters - 2 * len(SECTION_SEPARATOR)
    documents_size = len(render_section("Documents", document_lines))
    tables_size = len(render_section("Tables", table_lines))
    tools_room = shared_room(room, TOOLS_SHARE, documents_size + tables_size)
    tools = fit_section(TOOLS_HEADING, fit_tool_lines(catalog.tools, tools_room), tools_room)
    files_room = room - len(tools)
    documents = fit_section("Documents", document_lines, shared_room(files_room, DOCUMENTS_SHARE, tables_size))
    tables = fit_section("Tables", table_lines, files_room - len(documents))
    return SECTION_SEPARATOR.join([tools, documents, tables])
