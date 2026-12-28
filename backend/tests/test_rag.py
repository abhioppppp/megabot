import math
import sqlite3
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import sqlite_vec
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.agents.rag import NO_ANSWER_MESSAGE, RagContext, RagDependencies, rag_answer
from app.api.dependencies import (
    get_chat_gateway,
    get_retrieval_service,
    get_structured_gateway,
)
from app.core.config import Settings
from app.core.security import create_access_token
from app.db.migrations import upgrade_database
from app.db.session import build_engine, build_session_factory
from app.llm.types import ChatMessage, EmbeddingResult, Tier
from app.main import create_app
from app.services.citations import NumberedSource, extract_markers, map_citations
from app.services.retrieval import (
    KeywordHit,
    RetrievalService,
    VectorHit,
    reciprocal_rank_fusion,
    sanitize_fts_query,
)
from tests.conftest import build_test_settings
from tests.llm_fakes import UnexpectedStructuredCall

DIMENSION = 4
USER_A = "user-a"
USER_B = "user-b"


def unit(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector]


@dataclass
class ScriptedEmbedder:
    vectors: dict[str, list[float]] = field(default_factory=dict)
    calls: list[list[str]] = field(default_factory=list)

    async def embed_texts(self, texts: Sequence[str]) -> EmbeddingResult:
        self.calls.append(list(texts))
        vectors = [unit(self.vectors.get(text, [0.0, 0.0, 0.0, 1.0])) for text in texts]
        return EmbeddingResult(vectors=vectors, model="test", cache_hits=0, requests=1, latency_ms=0)


@dataclass
class ScriptedAnswerGateway:
    reply: list[str] = field(default_factory=lambda: ["The answer [1]."])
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

    def traces(self) -> list[tuple[str, str]]:
        return [(payload["node"], payload["status"]) for kind, payload in self.events if kind == "trace"]

    def trace_end(self, node: str) -> dict[str, Any]:
        return next(
            payload["data"]
            for kind, payload in self.events
            if kind == "trace" and payload["node"] == node and payload["status"] == "end"
        )


class Corpus:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.connection = sqlite3.connect(settings.app_db_path)
        self.connection.enable_load_extension(True)
        sqlite_vec.load(self.connection)
        self.connection.execute("PRAGMA foreign_keys=ON")

    def user(self, user_id: str) -> None:
        self.connection.execute(
            "INSERT INTO users (id, email, created_at) VALUES (?, ?, '2026-01-01')", (user_id, f"{user_id}@example.com")
        )

    def document(self, document_id: str, user_id: str, filename: str) -> None:
        self.connection.execute(
            "INSERT INTO documents (id, user_id, filename, mime_type, size_bytes, content_hash, version, "
            "detected_type, store, status, created_at) VALUES (?, ?, ?, 'text/plain', 1, ?, 1, 'unstructured', "
            "'vector', 'ready', '2026-01-01')",
            (document_id, user_id, filename, document_id),
        )

    def insert_chunk(self, document_id: str, user_id: str, content: str, parent_id: int | None, page: int) -> int:
        cursor = self.connection.execute(
            "INSERT INTO chunks (document_id, user_id, parent_chunk_id, ordinal, content, content_hash, page, metadata) "
            "VALUES (?, ?, ?, 0, ?, 'hash', ?, '{\"heading_path\": [\"Handbook\"]}')",
            (document_id, user_id, parent_id, content, page),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def passage(self, document_id: str, user_id: str, text: str, vector: Sequence[float], page: int = 1) -> int:
        parent_id = self.insert_chunk(document_id, user_id, f"Parent section. {text} More context follows.", None, page)
        child_id = self.insert_chunk(document_id, user_id, text, parent_id, page)
        self.connection.execute(
            "INSERT INTO chunk_vectors (chunk_id, user_id, document_id, embedding) VALUES (?, ?, ?, ?)",
            (child_id, user_id, document_id, sqlite_vec.serialize_float32(unit(vector))),
        )
        self.connection.commit()
        return child_id

    def parent_of(self, child_id: int) -> int:
        return int(self.connection.execute("SELECT parent_chunk_id FROM chunks WHERE id = ?", (child_id,)).fetchone()[0])

    def close(self) -> None:
        self.connection.commit()
        self.connection.close()


@dataclass
class RagEnvironment:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    corpus: Corpus
    embedder: ScriptedEmbedder
    gateway: ScriptedAnswerGateway

    def retrieval(self) -> RetrievalService:
        return RetrievalService(self.session_factory, self.embedder, self.settings.rag_max_vector_distance)

    def context(self, emitter: RecordingEmitter, parts: list[str]) -> RagContext:
        deps = RagDependencies(retrieval=self.retrieval(), gateway=self.gateway, settings=self.settings)
        return RagContext(run=emitter, deps=deps, history=[], parts=parts)


@pytest.fixture
def rag_settings(tmp_path: Path) -> Settings:
    settings = build_test_settings(tmp_path / "data", embedding_dim=DIMENSION)
    upgrade_database(settings)
    return settings


@pytest.fixture
async def rag(rag_settings: Settings) -> AsyncIterator[RagEnvironment]:
    corpus = Corpus(rag_settings)
    corpus.user(USER_A)
    corpus.user(USER_B)
    corpus.document("doc-a", USER_A, "a-handbook.pdf")
    corpus.document("doc-a2", USER_A, "a-notes.pdf")
    corpus.document("doc-b", USER_B, "b-secrets.pdf")
    corpus.connection.commit()
    engine = build_engine(rag_settings.app_db_path)
    try:
        yield RagEnvironment(
            rag_settings, engine, build_session_factory(engine), corpus, ScriptedEmbedder(), ScriptedAnswerGateway()
        )
    finally:
        corpus.close()
        await engine.dispose()


def test_reciprocal_rank_fusion_orders_by_combined_rank() -> None:
    vector = [VectorHit(1, 11, "d", 0.1), VectorHit(2, 12, "d", 0.2), VectorHit(3, 13, "d", 0.3)]
    keyword = [KeywordHit(3, 13, "d", -5.0), KeywordHit(4, 14, "d", -4.0)]

    fused = reciprocal_rank_fusion(vector, keyword)

    assert [hit.chunk_id for hit in fused] == [3, 1, 2, 4]
    first = fused[0]
    assert (first.vector_rank, first.keyword_rank) == (3, 1)
    assert first.fused_score == pytest.approx(1 / 63 + 1 / 61)
    assert fused[1].fused_score == pytest.approx(1 / 61)
    assert fused[2].fused_score == pytest.approx(fused[3].fused_score) == pytest.approx(1 / 62)
    assert (fused[3].vector_rank, fused[3].keyword_rank) == (None, 2)


def test_fts_sanitizer_quotes_tokens_and_drops_operators() -> None:
    assert sanitize_fts_query('What does "clause" 4.2.1 say -NOT (x') == '"clause" OR "4.2.1" OR "say" OR "x"'
    assert sanitize_fts_query("what is the") is None
    assert sanitize_fts_query('he said ""quoted"" AND/OR') == '"he" OR "said" OR "quoted"'


def test_fts_sanitizer_strips_possessives_with_either_apostrophe() -> None:
    assert sanitize_fts_query("Ravi's budget") == '"Ravi" OR "budget"'
    assert sanitize_fts_query("Ravi\u2019s budget") == '"Ravi" OR "budget"'
    assert sanitize_fts_query("RAVI'S team and Ravi") == '"RAVI" OR "team" OR "Ravi"'
    assert sanitize_fts_query("it's") is None
    assert sanitize_fts_query("Ravi's Ravi\u2019s") == '"Ravi"'


async def test_keyword_search_matches_possessives_and_word_forms_within_one_user(rag: RagEnvironment) -> None:
    budget = rag.corpus.passage("doc-a", USER_A, "Ravi approved the hardware budget.", [1.0, 0.0, 0.0, 0.0])
    vendor = rag.corpus.passage("doc-a2", USER_A, "Nimbus Systems supplied the sensors.", [0.0, 1.0, 0.0, 0.0])
    rag.corpus.passage("doc-b", USER_B, "Ravi supplied his own budget notes.", [1.0, 0.0, 0.0, 0.0])
    retrieval = rag.retrieval()

    straight = await retrieval.keyword_search("Ravi's", 10, USER_A)
    curly = await retrieval.keyword_search("Ravi\u2019s", 10, USER_A)
    supplies = await retrieval.keyword_search("supplies", 10, USER_A)
    other_user = await retrieval.keyword_search("Ravi's supplies", 10, USER_B)

    assert [hit.chunk_id for hit in straight] == [budget]
    assert [hit.chunk_id for hit in curly] == [budget]
    assert [hit.chunk_id for hit in supplies] == [vendor]
    assert {hit.document_id for hit in other_user} == {"doc-b"}


async def test_user_never_retrieves_another_users_chunks(rag: RagEnvironment) -> None:
    query_vector = [1.0, 0.0, 0.0, 0.0]
    rag.corpus.passage("doc-b", USER_B, "Secret launch codes for project falcon.", query_vector)
    own = rag.corpus.passage("doc-a", USER_A, "Holiday policy for project falcon staff.", [0.7, 0.7, 0.0, 0.0])
    rag.embedder.vectors["project falcon"] = query_vector
    retrieval = rag.retrieval()

    vector_hits = await retrieval.vector_search(unit(query_vector), 10, USER_A)
    keyword_hits = await retrieval.keyword_search("secret launch codes", 10, USER_A)
    hybrid = await retrieval.hybrid_search("project falcon", 10, USER_A)

    assert [hit.chunk_id for hit in vector_hits] == [own]
    assert keyword_hits == []
    assert [hit.chunk_id for hit in hybrid.hits] == [own]
    assert {hit.document_id for hit in hybrid.hits} == {"doc-a"}
    other_user = await retrieval.vector_search(unit(query_vector), 10, USER_B)
    assert [hit.document_id for hit in other_user] == ["doc-b"]


async def test_document_scope_limits_results(rag: RagEnvironment) -> None:
    first = rag.corpus.passage("doc-a", USER_A, "Expense rules for travel.", [1.0, 0.0, 0.0, 0.0])
    rag.corpus.passage("doc-a2", USER_A, "Expense rules for meals.", [1.0, 0.1, 0.0, 0.0])
    retrieval = rag.retrieval()

    scoped = await retrieval.vector_search(unit([1.0, 0.0, 0.0, 0.0]), 10, USER_A, ["doc-a"])
    keyword = await retrieval.keyword_search("expense rules", 10, USER_A, ["doc-a"])

    assert [hit.chunk_id for hit in scoped] == [first]
    assert [hit.chunk_id for hit in keyword] == [first]
    assert await retrieval.keyword_search("expense", 10, USER_A, []) == []


async def test_hostile_keyword_queries_do_not_raise(rag: RagEnvironment) -> None:
    target = rag.corpus.passage("doc-a", USER_A, 'The "net-zero" target (2030) applies.', [1.0, 0.0, 0.0, 0.0])
    retrieval = rag.retrieval()

    for query in ['"net-zero" -target (2030', 'NEAR( "unbalanced', "*:^ AND OR NOT", '""', "-", ")))"]:
        await retrieval.keyword_search(query, 10, USER_A)

    hits = await retrieval.keyword_search('what about the "net-zero target (2030', 10, USER_A)
    assert [hit.chunk_id for hit in hits] == [target]


async def test_exact_term_is_found_by_hybrid_search_when_vectors_rank_it_lower(rag: RagEnvironment) -> None:
    query = "What does clause 4.2.1 say?"
    query_vector = [1.0, 0.0, 0.0, 0.0]
    rag.embedder.vectors[query] = query_vector
    rag.corpus.passage("doc-a", USER_A, "Termination rules are explained in general terms.", [1.0, 0.1, 0.0, 0.0])
    rag.corpus.passage("doc-a", USER_A, "Each section of the contract may be amended.", [1.0, 0.2, 0.0, 0.0])
    exact = rag.corpus.passage(
        "doc-a", USER_A, "Clause 4.2.1: the supplier must give ninety days notice.", [1.0, 0.6, 0.0, 0.0]
    )
    retrieval = rag.retrieval()

    vector_only = await retrieval.vector_search(unit(query_vector), 10, USER_A)
    hybrid = await retrieval.hybrid_search(query, 10, USER_A)

    assert [hit.chunk_id for hit in vector_only].index(exact) == 2
    assert hybrid.hits[0].chunk_id == exact
    assert (hybrid.hits[0].vector_rank, hybrid.hits[0].keyword_rank) == (3, 1)


async def test_no_relevant_hits_answers_without_any_chat_request(rag: RagEnvironment) -> None:
    rag.corpus.passage("doc-a", USER_A, "Bees forage in spring.", [0.0, 1.0, 0.0, 0.0])
    rag.embedder.vectors["quarterly tax filing deadline"] = [1.0, 0.0, 0.0, 0.0]
    emitter = RecordingEmitter()
    parts: list[str] = []

    state = await rag_answer(rag.context(emitter, parts), "quarterly tax filing deadline", USER_A, None)

    assert rag.gateway.calls == []
    assert "".join(parts) == NO_ANSWER_MESSAGE
    assert state.citations == []
    assert emitter.traces() == [("retrieval", "start"), ("retrieval", "end"), ("generation", "start"), ("generation", "end")]
    assert emitter.trace_end("generation")["chat_requests"] == 0


async def test_scope_without_indexed_chunks_makes_no_requests_at_all(rag: RagEnvironment) -> None:
    emitter = RecordingEmitter()
    parts: list[str] = []

    await rag_answer(rag.context(emitter, parts), "anything at all", USER_A, ["doc-a2"])

    assert rag.embedder.calls == []
    assert rag.gateway.calls == []
    assert "".join(parts) == NO_ANSWER_MESSAGE


async def test_rag_answer_uses_parent_text_and_maps_citations(rag: RagEnvironment) -> None:
    query = "When is the falcon launch?"
    rag.embedder.vectors[query] = [1.0, 0.0, 0.0, 0.0]
    child = rag.corpus.passage("doc-a", USER_A, "The falcon launch is on 12 May.", [1.0, 0.05, 0.0, 0.0], page=4)
    rag.gateway.reply = ["It launches on 12 May ", "[1]. See also [7]."]
    emitter = RecordingEmitter()
    parts: list[str] = []

    state = await rag_answer(rag.context(emitter, parts), query, USER_A, None)

    system_prompt = rag.gateway.calls[0][0]["content"]
    assert "<<<SOURCE 1 | a-handbook.pdf, page 4 - Handbook>>>" in system_prompt
    assert "<<<END SOURCE 1>>>" in system_prompt
    assert "Parent section. The falcon launch is on 12 May. More context follows." in system_prompt
    assert rag.gateway.calls[0][-1] == {"role": "user", "content": query}
    assert [(citation.n, citation.chunk_id, citation.page) for citation in state.citations] == [
        (1, rag.corpus.parent_of(child), 4)
    ]
    assert state.citations[0].snippet == "The falcon launch is on 12 May."
    assert [node for node, status in emitter.traces() if status == "end"] == ["retrieval", "context", "generation"]
    context = emitter.trace_end("context")
    assert context["chunks"] == 1 and context["approx_tokens"] > 0
    top_hit = emitter.trace_end("retrieval")["top_hits"][0]
    assert {"vector_rank", "keyword_rank", "fused_score"} <= set(top_hit)


async def test_children_of_one_parent_become_a_single_source(rag: RagEnvironment) -> None:
    query = "falcon budget"
    rag.embedder.vectors[query] = [1.0, 0.0, 0.0, 0.0]
    first = rag.corpus.passage("doc-a", USER_A, "Falcon budget is 2 million.", [1.0, 0.0, 0.0, 0.0])
    parent = rag.corpus.parent_of(first)
    sibling = rag.corpus.insert_chunk("doc-a", USER_A, "The falcon budget was approved.", parent, 1)
    rag.corpus.connection.execute(
        "INSERT INTO chunk_vectors (chunk_id, user_id, document_id, embedding) VALUES (?, ?, 'doc-a', ?)",
        (sibling, USER_A, sqlite_vec.serialize_float32(unit([1.0, 0.05, 0.0, 0.0]))),
    )
    rag.corpus.connection.commit()
    emitter = RecordingEmitter()

    state = await rag_answer(rag.context(emitter, []), query, USER_A, None)

    assert [source.chunk_id for source in state.sources] == [parent]


def numbered(n: int, chunk_id: int) -> NumberedSource:
    return NumberedSource(
        n=n, chunk_id=chunk_id, document_id="d", filename="f.pdf", page=n, heading_path=[], content="c",
        snippet=f"snippet {n}", score=0.01,
    )


def test_citation_mapping_ignores_markers_that_do_not_exist() -> None:
    sources = [numbered(1, 101), numbered(2, 102)]
    answer = "First [2]. Second [1, 2]. Bad [0] and [9]. Code `items[1]` and\n```\nx[2]\n```\nAgain [1]."

    citations = map_citations(answer, sources)

    assert extract_markers(answer) == [2, 1, 0, 9]
    assert [(citation.n, citation.chunk_id) for citation in citations] == [(2, 102), (1, 101)]


@dataclass
class ApiHarness:
    client: TestClient
    alice: dict[str, str]
    corpus: Corpus
    embedder: ScriptedEmbedder
    gateway: ScriptedAnswerGateway


@pytest.fixture
def api(rag_settings: Settings) -> Iterator[ApiHarness]:
    corpus = Corpus(rag_settings)
    corpus.user(USER_A)
    corpus.user(USER_B)
    corpus.document("doc-a", USER_A, "a-handbook.pdf")
    corpus.document("doc-b", USER_B, "b-secrets.pdf")
    corpus.connection.commit()
    embedder = ScriptedEmbedder()
    gateway = ScriptedAnswerGateway()
    app = create_app(rag_settings)
    app.dependency_overrides[get_chat_gateway] = lambda: gateway
    app.dependency_overrides[get_structured_gateway] = UnexpectedStructuredCall
    try:
        with TestClient(app) as client:
            app.dependency_overrides[get_retrieval_service] = lambda: RetrievalService(
                app.state.session_factory, embedder, rag_settings.rag_max_vector_distance
            )
            alice = {"Authorization": f"Bearer {create_access_token(USER_A, rag_settings)}"}
            yield ApiHarness(client, alice, corpus, embedder, gateway)
    finally:
        corpus.close()


def new_thread(api: ApiHarness) -> str:
    response = api.client.post("/threads", json={}, headers=api.alice)
    assert response.status_code == 201
    return str(response.json()["id"])


def test_chat_with_rag_saves_citations_and_streams_trace_events(api: ApiHarness) -> None:
    child = api.corpus.passage("doc-a", USER_A, "Refunds are issued within 14 days.", [1.0, 0.0, 0.0, 0.0], page=2)
    api.embedder.vectors["How fast are refunds?"] = [1.0, 0.0, 0.0, 0.0]
    api.gateway.reply = ["Within 14 days [1]."]
    thread_id = new_thread(api)

    response = api.client.post(
        f"/threads/{thread_id}/chat",
        json={"content": "How fast are refunds?", "mode": "documents", "document_ids": ["doc-a"]},
        headers=api.alice,
    )

    assert response.status_code == 200
    assert '"type": "trace"' in response.text
    assert '"node": "retrieval"' in response.text
    messages = api.client.get(f"/threads/{thread_id}/messages", headers=api.alice).json()["messages"]
    citation = messages[-1]["citations"][0]
    assert (citation["n"], citation["chunk_id"], citation["filename"], citation["page"]) == (
        1, api.corpus.parent_of(child), "a-handbook.pdf", 2,
    )
    source = api.client.get(f"/documents/doc-a/chunks/{citation['chunk_id']}", headers=api.alice)
    assert source.status_code == 200
    assert source.json()["content"].startswith("Parent section. Refunds are issued")


def test_chat_rejects_documents_outside_the_users_scope(api: ApiHarness) -> None:
    thread_id = new_thread(api)

    response = api.client.post(
        f"/threads/{thread_id}/chat",
        json={"content": "hi", "mode": "documents", "document_ids": ["doc-b"]},
        headers=api.alice,
    )

    assert response.status_code == 422
    assert "doc-b" in response.json()["detail"]


def test_source_chunks_are_private_to_their_owner(api: ApiHarness, rag_settings: Settings) -> None:
    child = api.corpus.passage("doc-b", USER_B, "Private note.", [1.0, 0.0, 0.0, 0.0])

    response = api.client.get(f"/documents/doc-b/chunks/{api.corpus.parent_of(child)}", headers=api.alice)

    assert response.status_code == 404


def test_chunk_preview_lists_the_first_indexed_chunks_in_order(api: ApiHarness) -> None:
    for index in range(3):
        api.corpus.passage("doc-a", USER_A, f"Passage {index}.", [1.0, 0.0, 0.0, 0.0], page=index + 1)

    response = api.client.get("/documents/doc-a/chunks?limit=2", headers=api.alice)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert [chunk["content"] for chunk in body["chunks"]] == ["Passage 0.", "Passage 1."]
    assert body["chunks"][0]["filename"] == "a-handbook.pdf"
    assert body["chunks"][0]["heading_path"] == ["Handbook"]


def test_chunk_preview_is_private_and_bounded(api: ApiHarness) -> None:
    api.corpus.passage("doc-b", USER_B, "Private note.", [1.0, 0.0, 0.0, 0.0])

    assert api.client.get("/documents/doc-b/chunks", headers=api.alice).status_code == 404
    assert api.client.get("/documents/doc-a/chunks?limit=0", headers=api.alice).status_code == 422
    assert api.client.get("/documents/doc-a/chunks?limit=21", headers=api.alice).status_code == 422
    empty = api.client.get("/documents/doc-a/chunks", headers=api.alice).json()
    assert (empty["total"], empty["chunks"]) == (0, [])
