from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from langgraph.checkpoint.base import BaseCheckpointSaver
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.graph.builder import ChatGraph
from app.agents.rag import StreamingGateway, StructuredGateway
from app.agents.sql import PlannerGateway
from app.agents.tools.defaults import ToolServices
from app.agents.tools.registry import ToolRegistry
from app.core.config import Settings
from app.core.security import InvalidTokenError, read_user_id_from_token
from app.db.session import get_session
from app.ingestion.worker import IngestionSignal
from app.llm.services import LLMServices
from app.models import User
from app.services.auth import find_user_by_id
from app.services.chat import ActiveRuns
from app.services.retrieval import RetrievalService

bearer_scheme = HTTPBearer(auto_error=False)

UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_llm_services(request: Request) -> LLMServices:
    return request.app.state.llm_services


def get_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    return request.app.state.session_factory


def get_chat_gateway(request: Request) -> StreamingGateway:
    return request.app.state.llm_services.gateway


def get_sql_planner(request: Request) -> PlannerGateway:
    return request.app.state.llm_services.gateway


def get_structured_gateway(request: Request) -> StructuredGateway:
    return request.app.state.llm_services.gateway


def get_tool_registry(request: Request) -> ToolRegistry:
    return request.app.state.tool_registry


def get_tool_services(request: Request) -> ToolServices:
    return request.app.state.tool_services


def get_chat_graph(request: Request) -> ChatGraph:
    return request.app.state.chat_graph


def get_checkpointer(request: Request) -> BaseCheckpointSaver[Any]:
    return request.app.state.checkpointer


def get_retrieval_service(request: Request) -> RetrievalService:
    settings: Settings = request.app.state.settings
    return RetrievalService(
        request.app.state.session_factory,
        request.app.state.llm_services.embeddings,
        settings.rag_max_vector_distance,
    )


def get_active_runs(request: Request) -> ActiveRuns:
    return request.app.state.active_runs


def get_ingestion_signal(request: Request) -> IngestionSignal:
    return request.app.state.ingestion_signal


SessionDependency = Annotated[AsyncSession, Depends(get_session)]
SessionFactoryDependency = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]
SettingsDependency = Annotated[Settings, Depends(get_app_settings)]
LLMServicesDependency = Annotated[LLMServices, Depends(get_llm_services)]
ChatGatewayDependency = Annotated[StreamingGateway, Depends(get_chat_gateway)]
ActiveRunsDependency = Annotated[ActiveRuns, Depends(get_active_runs)]
RetrievalDependency = Annotated[RetrievalService, Depends(get_retrieval_service)]
SqlPlannerDependency = Annotated[PlannerGateway, Depends(get_sql_planner)]
StructuredGatewayDependency = Annotated[StructuredGateway, Depends(get_structured_gateway)]
ToolRegistryDependency = Annotated[ToolRegistry, Depends(get_tool_registry)]
ToolServicesDependency = Annotated[ToolServices, Depends(get_tool_services)]
ChatGraphDependency = Annotated[ChatGraph, Depends(get_chat_graph)]
CheckpointerDependency = Annotated[BaseCheckpointSaver[Any], Depends(get_checkpointer)]
IngestionSignalDependency = Annotated[IngestionSignal, Depends(get_ingestion_signal)]


def unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers=UNAUTHORIZED_HEADERS
    )


async def get_current_user(
    session: SessionDependency,
    settings: SettingsDependency,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized("Not authenticated")
    try:
        user_id = read_user_id_from_token(credentials.credentials, settings)
    except InvalidTokenError as error:
        raise unauthorized("Invalid or expired token") from error
    user = await find_user_by_id(session, user_id)
    if user is None:
        raise unauthorized("User no longer exists")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
