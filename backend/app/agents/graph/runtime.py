from dataclasses import dataclass, field
from typing import Any, TypedDict

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.answer_stream import StreamingGateway
from app.agents.rag import RagDependencies, StructuredGateway
from app.agents.sql import PlannerGateway, SqlDependencies
from app.agents.tools.registry import ToolRegistry
from app.agents.trace import TraceEmitter
from app.core.config import Settings
from app.llm.decisions import DecisionGateway
from app.llm.types import ChatMessage
from app.schemas.threads import ChatMode, Citation, SqlResultExtra, ToolResultExtra
from app.services.citations import NumberedSource
from app.services.graph_retrieval import GraphRetrieval
from app.services.retrieval import RetrievalService


class GraphState(TypedDict, total=False):
    question: str
    thread_id: str
    user_id: str
    mode_override: ChatMode
    plan: dict[str, Any] | None
    doc_result: dict[str, Any] | None
    data_result: dict[str, Any] | None
    tool_result: dict[str, Any] | None
    answer: str
    answered: bool
    errors: list[dict[str, str]]
    history: list[ChatMessage]
    multi_hop_hint: float | None


@dataclass(frozen=True)
class GraphDependencies:
    gateway: StreamingGateway
    structured: StructuredGateway
    sql_planner: PlannerGateway
    retrieval: RetrievalService
    session_factory: async_sessionmaker[AsyncSession]
    settings: Settings
    registry: ToolRegistry
    decisions: DecisionGateway | None = None
    graph: GraphRetrieval | None = None

    def rag(self) -> RagDependencies:
        return RagDependencies(
            retrieval=self.retrieval,
            gateway=self.gateway,
            settings=self.settings,
            structured=self.structured,
            graph=self.graph,
        )

    def sql(self) -> SqlDependencies:
        return SqlDependencies(self.sql_planner, self.gateway, self.session_factory, self.settings)


@dataclass
class TurnOutput:
    parts: list[str] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    extra: SqlResultExtra | None = None
    tool_extra: ToolResultExtra | None = None
    sources: list[NumberedSource] = field(default_factory=list)
    data_table: str | None = None
    route: str | None = None
    critic_grounded: bool | None = None

    def text(self) -> str:
        return "".join(self.parts)


@dataclass
class GraphContext:
    run: TraceEmitter
    deps: GraphDependencies
    history: list[ChatMessage]
    document_ids: list[str] | None = None
    output: TurnOutput = field(default_factory=TurnOutput)
    history_from_request: bool = False

    async def emit_token(self, text: str) -> None:
        self.output.parts.append(text)
        await self.run.emit("token", {"text": text})
