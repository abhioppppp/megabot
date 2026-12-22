from collections.abc import Sequence
from itertools import chain, zip_longest
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.agents.planner.catalog import (
    CatalogColumn,
    CatalogDocument,
    CatalogTableEntry,
    DocumentKind,
    PlannerCatalog,
)
from app.agents.tools.registry import ToolRegistry
from app.llm.types import ChatMessage

BACKEND_DIR = Path(__file__).resolve().parents[3]
DATASET_PATH = BACKEND_DIR / "evals" / "planner_questions.json"

ExpectedRoute = Literal["chat", "rag", "sql", "tool", "hybrid", "refused"]
QuestionStatus = Literal["draft", "reviewed"]
Category = Literal["chat", "rag", "sql", "tool", "hybrid", "follow_up", "injection"]
ROUTE_LABELS: tuple[ExpectedRoute, ...] = ("chat", "rag", "sql", "tool", "hybrid", "refused")


class EvalDocument(BaseModel):
    name: str
    kind: DocumentKind


class EvalColumn(BaseModel):
    name: str
    description: str = ""


class EvalTable(BaseModel):
    table_name: str
    label: str
    columns: list[EvalColumn]


class EvalCatalog(BaseModel):
    documents: list[EvalDocument] = Field(default_factory=list)
    tables: list[EvalTable] = Field(default_factory=list)
    tools: bool = False


class EvalTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class EvalQuestion(BaseModel):
    id: str
    status: QuestionStatus
    category: Category
    catalog: str
    question: str
    history: list[EvalTurn] = Field(default_factory=list)
    expected_route: ExpectedRoute
    expected_needs_rewrite: bool
    expected_multi_hop: bool
    ambiguous: bool = False
    note: str = ""

    @property
    def is_injection(self) -> bool:
        return self.expected_route == "refused"


class EvalDataset(BaseModel):
    version: int
    status: QuestionStatus
    review_note: str = ""
    catalogs: dict[str, EvalCatalog]
    questions: list[EvalQuestion]

    @model_validator(mode="after")
    def check_references(self) -> "EvalDataset":
        ids = [question.id for question in self.questions]
        if len(ids) != len(set(ids)):
            raise ValueError("question ids must be unique")
        unknown = sorted({question.catalog for question in self.questions} - set(self.catalogs))
        if unknown:
            raise ValueError(f"unknown catalogs: {', '.join(unknown)}")
        return self

    def by_id(self) -> dict[str, EvalQuestion]:
        return {question.id: question for question in self.questions}


def load_dataset(path: Path = DATASET_PATH) -> EvalDataset:
    return EvalDataset.model_validate_json(path.read_text(encoding="utf-8"))


def interleaved(questions: Sequence[EvalQuestion]) -> list[EvalQuestion]:
    groups: dict[str, list[EvalQuestion]] = {}
    for question in questions:
        groups.setdefault(question.category, []).append(question)
    rounds = zip_longest(*groups.values())
    return [question for question in chain.from_iterable(rounds) if question is not None]


def table_entry(table: EvalTable) -> CatalogTableEntry:
    columns = [CatalogColumn(column.name, column.description) for column in table.columns]
    return CatalogTableEntry(table.table_name, table.label, columns, hidden_columns=0)


def planner_catalog(catalog: EvalCatalog, registry: ToolRegistry) -> PlannerCatalog:
    return PlannerCatalog(
        documents=[CatalogDocument(document.name, document.kind) for document in catalog.documents],
        tables=[table_entry(table) for table in catalog.tables],
        tools=registry.list_for_planner() if catalog.tools else [],
        column_names=frozenset(column.name.lower() for table in catalog.tables for column in table.columns),
    )


def question_history(question: EvalQuestion) -> list[ChatMessage]:
    return [{"role": turn.role, "content": turn.content} for turn in question.history]
