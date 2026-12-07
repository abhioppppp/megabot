from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse

from app.agents.graph.runtime import GraphDependencies
from app.api.dependencies import (
    ActiveRunsDependency,
    ChatGatewayDependency,
    ChatGraphDependency,
    CheckpointerDependency,
    CurrentUser,
    LLMServicesDependency,
    RetrievalDependency,
    SessionDependency,
    SessionFactoryDependency,
    SettingsDependency,
    SqlPlannerDependency,
    StructuredGatewayDependency,
    ToolRegistryDependency,
)
from app.core.config import Settings
from app.models import Message, Thread
from app.schemas.threads import (
    ChatRequest,
    CreateThreadRequest,
    MessageListResponse,
    ThreadListResponse,
    ThreadResponse,
)
from app.schemas.traces import TraceListResponse
from app.services.chat import (
    TurnRequest,
    history_messages,
    launch_chat_run,
    stream_run_events,
)
from app.services.documents import missing_document_ids
from app.services.summary_memory import history_with_summary
from app.services.threads import (
    add_user_message,
    count_messages,
    create_thread,
    delete_thread,
    find_thread,
    list_messages,
    list_threads,
    recent_messages,
    to_message_response,
    to_thread_response,
)
from app.services.traces import (
    find_thread_message,
    load_run_events,
    run_id_for,
    to_stored_event,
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
    if request.mode != "documents" or request.document_ids is None:
        return
    missing = await missing_document_ids(session, user_id, request.document_ids)
    if missing:
        raise invalid_document_scope(missing)


def scoped_document_ids(request: ChatRequest) -> list[str] | None:
    if request.mode != "documents" or request.document_ids is None:
        return None
    return list(dict.fromkeys(request.document_ids))


def turn_request(request: ChatRequest, user_id: str, history: list[Message]) -> TurnRequest:
    return TurnRequest(
        question=request.content,
        user_id=user_id,
        mode=request.mode,
        history=history_messages(history[:-1]),
        document_ids=scoped_document_ids(request),
    )


async def summarized_turn_request(
    session: SessionDependency, request: ChatRequest, thread: Thread, history: list[Message]
) -> TurnRequest:
    total = await count_messages(session, thread.id)
    earlier = history[:-1]
    return TurnRequest(
        question=request.content,
        user_id=thread.user_id,
        mode=request.mode,
        history=history_with_summary(thread, total - 1, earlier),
        document_ids=scoped_document_ids(request),
        history_from_request=True,
    )


async def build_turn_request(
    session: SessionDependency, settings: Settings, request: ChatRequest, thread: Thread, history: list[Message]
) -> TurnRequest:
    if settings.summary_memory and thread.summary:
        return await summarized_turn_request(session, request, thread, history)
    return turn_request(request, thread.user_id, history)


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
    checkpointer: CheckpointerDependency,
) -> Response:
    await require_thread(session, user.id, thread_id)
    if active_runs.is_running(thread_id):
        raise thread_busy()
    await delete_thread(session, user.id, thread_id)
    await checkpointer.adelete_thread(thread_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{thread_id}/messages", response_model=MessageListResponse)
async def read_messages(
    thread_id: str, user: CurrentUser, session: SessionDependency
) -> MessageListResponse:
    await require_thread(session, user.id, thread_id)
    messages = await list_messages(session, user.id, thread_id)
    return MessageListResponse(messages=[to_message_response(message) for message in messages])


@router.get("/{thread_id}/traces", response_model=TraceListResponse)
async def read_traces(
    thread_id: str,
    message_id: Annotated[str, Query(min_length=1, max_length=64)],
    user: CurrentUser,
    session: SessionDependency,
) -> TraceListResponse:
    await require_thread(session, user.id, thread_id)
    message = await find_thread_message(session, user.id, thread_id, message_id)
    run_id = None if message is None else await run_id_for(session, user.id, thread_id, message)
    if run_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
    events = await load_run_events(session, thread_id, run_id)
    return TraceListResponse(run_id=run_id, message_id=message_id, events=[to_stored_event(event) for event in events])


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
    structured: StructuredGatewayDependency,
    planner: SqlPlannerDependency,
    registry: ToolRegistryDependency,
    graph: ChatGraphDependency,
    llm: LLMServicesDependency,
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
        deps = GraphDependencies(
            gateway=gateway,
            structured=structured,
            sql_planner=planner,
            retrieval=retrieval,
            session_factory=session_factory,
            settings=settings,
            registry=registry,
        )
        run = await launch_chat_run(
            thread_id=thread_id,
            user_message_id=user_message.id,
            request=await build_turn_request(session, settings, request, thread, history),
            graph=graph,
            deps=deps,
            settings=settings,
            active_runs=active_runs,
            quota=llm.quota,
        )
    except BaseException:
        active_runs.release(thread_id)
        raise
    return StreamingResponse(
        stream_run_events(run), media_type="text/event-stream", headers=SSE_HEADERS
    )
