from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import StreamingResponse

from app.agents.rag import RagDependencies
from app.agents.sql import SqlDependencies
from app.api.dependencies import (
    ActiveRunsDependency,
    ChatGatewayDependency,
    CurrentUser,
    LLMServicesDependency,
    RetrievalDependency,
    SessionDependency,
    SessionFactoryDependency,
    SettingsDependency,
    SqlPlannerDependency,
)
from app.models import Message, Thread
from app.schemas.threads import (
    ChatRequest,
    CreateThreadRequest,
    MessageListResponse,
    ThreadListResponse,
    ThreadResponse,
)
from app.core.config import Settings
from app.services.chat import RagTurn, SqlTurn, build_prompt, history_messages, launch_chat_run, stream_run_events
from app.services.documents import missing_document_ids
from app.services.threads import (
    add_user_message,
    create_thread,
    delete_thread,
    find_thread,
    list_messages,
    list_threads,
    recent_messages,
    to_message_response,
    to_thread_response,
)

router = APIRouter(prefix="/threads", tags=["threads"])

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def thread_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")


def thread_busy() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail="This chat is already answering a message"
    )


def invalid_document_scope(missing: list[str]) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=f"Unknown documents in the scope: {', '.join(missing)}",
    )


async def require_document_scope(session: SessionDependency, user_id: str, request: ChatRequest) -> None:
    if request.retrieval != "rag" or request.document_ids is None:
        return
    missing = await missing_document_ids(session, user_id, request.document_ids)
    if missing:
        raise invalid_document_scope(missing)


def rag_turn_for(
    request: ChatRequest,
    user_id: str,
    history: list[Message],
    deps: RagDependencies,
) -> RagTurn | None:
    if request.retrieval != "rag":
        return None
    return RagTurn(
        deps=deps,
        query=request.content,
        user_id=user_id,
        document_ids=None if request.document_ids is None else list(dict.fromkeys(request.document_ids)),
        history=history_messages(history[:-1]),
    )


def sql_turn_for(request: ChatRequest, user_id: str, history: list[Message], deps: SqlDependencies) -> SqlTurn | None:
    if request.retrieval != "sql":
        return None
    return SqlTurn(deps=deps, question=request.content, user_id=user_id, history=history_messages(history[:-1]))


def rag_dependencies(
    retrieval: RetrievalDependency, gateway: ChatGatewayDependency, llm: LLMServicesDependency, settings: Settings
) -> RagDependencies:
    return RagDependencies(retrieval=retrieval, gateway=gateway, settings=settings, structured=llm.gateway)


async def require_thread(session: SessionDependency, user_id: str, thread_id: str) -> Thread:
    thread = await find_thread(session, user_id, thread_id)
    if thread is None:
        raise thread_not_found()
    return thread


@router.get("", response_model=ThreadListResponse)
async def read_threads(user: CurrentUser, session: SessionDependency) -> ThreadListResponse:
    threads = await list_threads(session, user.id)
    return ThreadListResponse(threads=[to_thread_response(thread) for thread in threads])


@router.post("", response_model=ThreadResponse, status_code=status.HTTP_201_CREATED)
async def start_thread(
    _request: CreateThreadRequest, user: CurrentUser, session: SessionDependency
) -> ThreadResponse:
    return to_thread_response(await create_thread(session, user.id))


@router.delete("/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_thread(
    thread_id: str,
    user: CurrentUser,
    session: SessionDependency,
    active_runs: ActiveRunsDependency,
) -> Response:
    await require_thread(session, user.id, thread_id)
    if active_runs.is_running(thread_id):
        raise thread_busy()
    await delete_thread(session, user.id, thread_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{thread_id}/messages", response_model=MessageListResponse)
async def read_messages(
    thread_id: str, user: CurrentUser, session: SessionDependency
) -> MessageListResponse:
    await require_thread(session, user.id, thread_id)
    messages = await list_messages(session, user.id, thread_id)
    return MessageListResponse(messages=[to_message_response(message) for message in messages])


@router.post(
    "/{thread_id}/chat",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def chat(
    thread_id: str,
    request: ChatRequest,
    user: CurrentUser,
    session: SessionDependency,
    session_factory: SessionFactoryDependency,
    settings: SettingsDependency,
    gateway: ChatGatewayDependency,
    active_runs: ActiveRunsDependency,
    retrieval: RetrievalDependency,
    llm: LLMServicesDependency,
    planner: SqlPlannerDependency,
) -> StreamingResponse:
    thread = await require_thread(session, user.id, thread_id)
    await require_document_scope(session, user.id, request)
    if len(request.content) > settings.chat_max_input_chars:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Message is longer than {settings.chat_max_input_chars} characters",
        )
    if not active_runs.claim(thread_id):
        raise thread_busy()
    try:
        user_message = await add_user_message(session, thread, request.content)
        history = await recent_messages(session, user.id, thread_id, settings.chat_history_messages)
        run = await launch_chat_run(
            thread_id=thread_id,
            user_message_id=user_message.id,
            prompt=build_prompt(history),
            gateway=gateway,
            session_factory=session_factory,
            settings=settings,
            active_runs=active_runs,
            rag=rag_turn_for(request, user.id, history, rag_dependencies(retrieval, gateway, llm, settings)),
            sql=sql_turn_for(
                request, user.id, history, SqlDependencies(planner, gateway, session_factory, settings)
            ),
        )
    except BaseException:
        active_runs.release(thread_id)
        raise
    return StreamingResponse(
        stream_run_events(run), media_type="text/event-stream", headers=SSE_HEADERS
    )
