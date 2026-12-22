from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.agents.graph.critic_loop import deeper_agent
from app.agents.graph.nodes import passages_for_sql
from app.agents.rag import (
    GradeResult,
    RagContext,
    RagDependencies,
    gather_sources,
    rag_answer,
)
from app.agents.retrieval_decision import ranked_candidates
from app.core.config import Settings
from app.db.migrations import upgrade_database
from app.db.session import build_engine, build_session_factory
from app.services.answer_cache import AnswerCache
from app.services.citations import NumberedSource
from app.services.graph_retrieval import (
    GraphChunk,
    GraphLimits,
    GraphRetrieval,
    graph_cache_marker,
)
from app.services.retrieval import FusedHit
from tests.conftest import build_test_settings
from tests.graph_fakes import (
    USER_A,
    USER_B,
    GraphCorpus,
    Passage,
    RecordingEmitter,
    ScriptedAnswerGateway,
    ScriptedRetrieval,
    ScriptedStructured,
    fused,
)

QUESTION = "Was Ravi's project affected by any outage?"
BRIDGE_TEXT = "Project Atlas uses the Falcon database."


@dataclass
class Chain:
    ravi: Passage
    atlas: Passage
    outage: Passage


@dataclass
class GraphHarness:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    corpus: GraphCorpus
    gateway: ScriptedAnswerGateway

    def graph(self) -> GraphRetrieval:
        return GraphRetrieval(self.session_factory)

    def context(
        self,
        emitter: RecordingEmitter,
        hits: list[FusedHit],
        settings: Settings | None = None,
        with_graph: bool = True,
        structured: Any = None,
    ) -> RagContext:
        deps = RagDependencies(
            retrieval=ScriptedRetrieval(self.session_factory, hits),
            gateway=self.gateway,
            settings=settings or self.settings,
            structured=structured,
            graph=self.graph() if with_graph else None,
        )
        return RagContext(run=emitter, deps=deps, history=[], parts=[])

    def with_settings(self, **values: Any) -> Settings:
        return self.settings.model_copy(update=values)

    def chain(self, user_id: str = USER_A, document_id: str = "doc-a") -> Chain:
        corpus = self.corpus
        ravi = corpus.passage(document_id, user_id, "Ravi leads Project Atlas.")
        atlas = corpus.passage(document_id, user_id, BRIDGE_TEXT)
        outage = corpus.passage(document_id, user_id, "Falcon had an outage on 3 March.")
        corpus.mention(user_id, ravi, "Ravi", "Project Atlas")
        corpus.mention(user_id, atlas, "Project Atlas", "Falcon")
        corpus.mention(user_id, outage, "Falcon")
        return Chain(ravi, atlas, outage)


@pytest.fixture
def graph_settings(tmp_path: Path) -> Settings:
    settings = build_test_settings(tmp_path / "data", embedding_dim=4, graph_enabled=True)
    upgrade_database(settings)
    return settings


@pytest.fixture
async def harness(graph_settings: Settings) -> AsyncIterator[GraphHarness]:
    corpus = GraphCorpus(graph_settings)
    corpus.user(USER_A)
    corpus.user(USER_B)
    corpus.document("doc-a", USER_A, "atlas-notes.pdf")
    corpus.document("doc-a2", USER_A, "incidents.pdf")
    corpus.document("doc-b", USER_B, "b-private.pdf")
    engine = build_engine(graph_settings.app_db_path)
    try:
        yield GraphHarness(graph_settings, engine, build_session_factory(engine), corpus, ScriptedAnswerGateway())
    finally:
        corpus.close()
        await engine.dispose()


def graph_sources(sources: list[NumberedSource]) -> list[NumberedSource]:
    return [source for source in sources if source.origin == "graph"]


async def test_bridge_chunk_missed_by_normal_search_reaches_the_final_context(harness: GraphHarness) -> None:
    chain = harness.chain()
    emitter = RecordingEmitter()

    state = await rag_answer(
        harness.context(emitter, [fused(chain.ravi, 1), fused(chain.outage, 2)]), QUESTION, USER_A, None
    )

    assert BRIDGE_TEXT in harness.gateway.system_prompt()
    [bridge] = graph_sources(state.sources)
    assert bridge.chunk_id == chain.atlas.parent
    assert bridge.entity_path == ("Ravi", "Project Atlas")
    assert bridge.n == len(state.sources)
    decision = emitter.trace_end("decide_retrieval")
    assert decision["decision"] == "graph"
    assert decision["reason"] == "graph_found_chunks"
    assert decision["entities"] == ["Ravi"]
    assert decision["candidates"][0]["path"] == ["Ravi", "Project Atlas"]
    assert decision["candidates"][0]["links_found_chunk"] is True
    context = emitter.trace_end("context")
    assert context["graph_sources"] == 1
    assert context["sources"][-1]["origin"] == "graph"


async def test_many_hop_zero_chunks_about_ravi_do_not_push_out_the_bridge(harness: GraphHarness) -> None:
    corpus = harness.corpus
    chain = harness.chain()
    neighbours = []
    for topic, onward in (("Priya", "Helios"), ("DevConf", "Berlin"), ("Pune", "Kestrel"), ("Mumbai", "Nova")):
        about_ravi = corpus.passage("doc-a", USER_A, f"Ravi works with {topic}.")
        corpus.mention(USER_A, about_ravi, "Ravi", topic)
        neighbour = corpus.passage("doc-a", USER_A, f"{topic} is connected to {onward}.")
        corpus.mention(USER_A, neighbour, topic, onward)
        neighbours.append((about_ravi, neighbour))
    first_ravi_chunk, first_neighbour = neighbours[0]
    hits = [fused(chain.ravi, 1), fused(chain.outage, 2), fused(first_neighbour, 3), fused(first_ravi_chunk, 4)]
    settings = harness.with_settings(rag_top_n=2, graph_normal_slots=1, graph_slots=1)
    emitter = RecordingEmitter()

    state = await gather_sources(harness.context(emitter, hits, settings), QUESTION, USER_A, None)

    assert [source.chunk_id for source in graph_sources(state.sources)] == [chain.atlas.parent]
    decision = emitter.trace_end("decide_retrieval")
    assert all(candidate["hop"] >= 1 for candidate in decision["candidates"])
    hop_zero = {about_ravi.parent for about_ravi, _neighbour in neighbours}
    assert not hop_zero & {candidate["chunk_id"] for candidate in decision["candidates"]}
    later = [(candidate["chunk_id"], candidate["fused_rank"]) for candidate in decision["candidates"][1:3]]
    assert later == [(chain.outage.parent, 2), (first_neighbour.parent, 3)]


async def test_a_linked_chunk_beyond_the_normal_slots_is_not_lost(harness: GraphHarness) -> None:
    corpus = harness.corpus
    chain = harness.chain()
    fillers = [corpus.passage("doc-a", USER_A, f"Unrelated handbook section {number}.") for number in range(5)]
    for text, names in (("Project Atlas kicked off in Pune.", ("Project Atlas", "Pune")), ("Falcon backups run nightly.", ("Falcon",))):
        corpus.mention(USER_A, corpus.passage("doc-a", USER_A, text), *names)
    hits = [fused(chain.ravi, 1), *(fused(filler, 2 + index) for index, filler in enumerate(fillers)), fused(chain.atlas, 7)]
    emitter = RecordingEmitter()

    without_graph = await gather_sources(
        harness.context(RecordingEmitter(), hits, harness.with_settings(graph_enabled=False)), QUESTION, USER_A, None
    )
    with_graph = await gather_sources(harness.context(emitter, hits), QUESTION, USER_A, None)

    assert chain.atlas.parent in {source.chunk_id for source in without_graph.sources}
    assert chain.atlas.parent in {source.chunk_id for source in with_graph.sources}
    atlas = next(candidate for candidate in emitter.trace_end("decide_retrieval")["candidates"] if candidate["chunk_id"] == chain.atlas.parent)
    assert atlas["fused_rank"] == 7
    assert atlas["chosen"] is True
    assert emitter.trace_end("decide_retrieval")["graph_slots_used"] == 3


def test_candidates_rank_bridges_then_fused_rank_then_hops_then_chunk_id() -> None:
    chunks = [
        GraphChunk(40, 1, ("Ravi", "B"), (1, 2)),
        GraphChunk(30, 2, ("Ravi", "C", "D"), (1, 3, 4)),
        GraphChunk(20, 1, ("Ravi", "E"), (1, 5)),
        GraphChunk(10, 1, ("Ravi", "F"), (1, 6)),
        GraphChunk(50, 2, ("Ravi", "G", "H"), (1, 7, 8)),
    ]
    entities = {40: {2}, 30: {3, 4}, 20: {5}, 10: {6}, 50: {7, 8, 9}, 99: {9}}
    found = FusedHit(99, None, "doc", 1, None, 0.1, 0.5)
    ranked_hit = FusedHit(31, 30, "doc", 2, None, 0.1, 0.4)

    ranked = ranked_candidates(chunks, entities, [found, ranked_hit])

    assert [candidate.chunk_id for candidate in ranked] == [50, 30, 10, 20, 40]


async def test_user_a_never_reaches_user_b_chunks(harness: GraphHarness) -> None:
    corpus = harness.corpus
    chain = harness.chain()
    other = harness.chain(USER_B, "doc-b")
    secret = corpus.passage("doc-b", USER_B, "Falcon stores user B's private roadmap.")
    corpus.mention(USER_B, secret, "Falcon")
    corpus.link(USER_B, secret.parent, corpus.entity(USER_A, "Falcon"))
    corpus.link(USER_A, other.atlas.parent, corpus.entity(USER_A, "Project Atlas"))
    user_b_chunks = {
        int(row[0]) for row in corpus.connection.execute("SELECT id FROM chunks WHERE user_id = ?", (USER_B,))
    }

    expansion = await harness.graph().expand(QUESTION, USER_A, None, GraphLimits(2, 0.5, 50))
    state = await gather_sources(
        harness.context(RecordingEmitter(), [fused(chain.ravi, 1), fused(chain.outage, 2)]), QUESTION, USER_A, None
    )

    assert {chunk.chunk_id for chunk in expansion.chunks} == {chain.ravi.parent, chain.atlas.parent, chain.outage.parent}
    assert not user_b_chunks & {source.chunk_id for source in state.sources}


async def test_graph_stays_inside_the_selected_documents(harness: GraphHarness) -> None:
    corpus = harness.corpus
    ravi = corpus.passage("doc-a", USER_A, "Ravi leads Project Atlas.")
    elsewhere = corpus.passage("doc-a2", USER_A, BRIDGE_TEXT)
    corpus.mention(USER_A, ravi, "Ravi", "Project Atlas")
    corpus.mention(USER_A, elsewhere, "Project Atlas", "Falcon")

    scoped = await harness.graph().expand(QUESTION, USER_A, ["doc-a"], GraphLimits(2, 0.5, 50))
    everywhere = await harness.graph().expand(QUESTION, USER_A, None, GraphLimits(2, 0.5, 50))

    assert elsewhere.parent not in {chunk.chunk_id for chunk in scoped.chunks}
    assert elsewhere.parent in {chunk.chunk_id for chunk in everywhere.chunks}


async def test_walk_stops_at_the_hop_limit(harness: GraphHarness) -> None:
    chain = harness.chain()

    one_hop = await harness.graph().expand(QUESTION, USER_A, None, GraphLimits(1, 0.5, 50))
    two_hops = await harness.graph().expand(QUESTION, USER_A, None, GraphLimits(2, 0.5, 50))

    assert {chunk.chunk_id: chunk.hop for chunk in one_hop.chunks} == {chain.ravi.parent: 0, chain.atlas.parent: 1}
    outage = next(chunk for chunk in two_hops.chunks if chunk.chunk_id == chain.outage.parent)
    assert outage.hop == 2
    assert outage.path == ("Ravi", "Project Atlas", "Falcon")


async def test_hub_entities_are_skipped_only_when_the_user_has_enough_chunks(harness: GraphHarness) -> None:
    corpus = harness.corpus
    chain = harness.chain()
    fillers = [corpus.passage("doc-a", USER_A, f"Orbis Labs newsletter {number}.") for number in range(7)]
    for passage in (chain.ravi, chain.atlas, chain.outage, *fillers[:3]):
        corpus.mention(USER_A, passage, "Orbis Labs")
    question = "What does Orbis Labs say about Ravi?"

    small_user = await harness.graph().expand(question, USER_A, None, GraphLimits(2, 0.5, 50))
    large_enough = await harness.graph().expand(question, USER_A, None, GraphLimits(2, 0.5, 10))

    assert [entity.name for entity in small_user.hubs] == []
    assert (large_enough.user_chunks, large_enough.hub_limit) == (10, 5)
    assert [entity.name for entity in large_enough.hubs] == ["Orbis Labs"]
    assert [entity.name for entity in large_enough.seeds] == ["Ravi"]
    paths = [chunk.path for chunk in large_enough.chunks]
    assert all("Orbis Labs" not in path for path in paths)
    assert ("Ravi", "Project Atlas") in paths


@pytest.mark.parametrize(
    ("hint", "decision", "reason"),
    [(0.1, "normal", "hint_below_threshold"), (0.6, "graph", "graph_found_chunks"), (None, "graph", "graph_found_chunks")],
)
async def test_multi_hop_hint_gates_the_graph_check(
    harness: GraphHarness, hint: float | None, decision: str, reason: str
) -> None:
    chain = harness.chain()
    emitter = RecordingEmitter()

    state = await gather_sources(
        harness.context(emitter, [fused(chain.ravi, 1), fused(chain.outage, 2)]), QUESTION, USER_A, None, hint
    )

    recorded = emitter.trace_end("decide_retrieval")
    assert (recorded["decision"], recorded["reason"], recorded["hint"]) == (decision, reason, hint)
    assert bool(graph_sources(state.sources)) == (decision == "graph")


async def test_graph_disabled_gives_the_same_results_as_before(harness: GraphHarness) -> None:
    chain = harness.chain()
    hits = [fused(chain.ravi, 1), fused(chain.outage, 2)]
    disabled = harness.with_settings(graph_enabled=False)
    before_emitter, disabled_emitter, enabled_emitter = RecordingEmitter(), RecordingEmitter(), RecordingEmitter()

    before = await rag_answer(harness.context(before_emitter, hits, disabled, with_graph=False), QUESTION, USER_A, None)
    before_prompt = harness.gateway.system_prompt()
    off = await rag_answer(harness.context(disabled_emitter, hits, disabled), QUESTION, USER_A, None)
    off_prompt = harness.gateway.system_prompt()
    on = await rag_answer(harness.context(enabled_emitter, hits), QUESTION, USER_A, None)

    assert off.sources == before.sources
    assert off.context_tokens == before.context_tokens
    assert off_prompt == before_prompt
    assert disabled_emitter.stable() == before_emitter.stable()
    assert "decide_retrieval" not in disabled_emitter.nodes()
    assert all("origin" not in source for source in disabled_emitter.trace_end("context")["sources"])
    assert len(on.sources) == len(off.sources) + 1


async def test_no_relevant_normal_hits_keeps_the_hand_off_without_graph(harness: GraphHarness) -> None:
    harness.chain()
    emitter = RecordingEmitter()

    state = await gather_sources(harness.context(emitter, []), QUESTION, USER_A, None)

    assert state.no_sources_reason == "no relevant sources"
    assert state.sources == []
    assert "decide_retrieval" not in emitter.nodes()


async def test_unused_graph_slots_go_back_to_normal_search(harness: GraphHarness) -> None:
    corpus = harness.corpus
    chain = harness.chain()
    fillers = [corpus.passage("doc-a", USER_A, f"Unrelated handbook section {number}.") for number in range(7)]
    hits = [fused(chain.ravi, 1), fused(chain.outage, 2), *(fused(filler, 3 + index) for index, filler in enumerate(fillers))]
    emitter = RecordingEmitter()

    state = await gather_sources(harness.context(emitter, hits), QUESTION, USER_A, None)

    decision = emitter.trace_end("decide_retrieval")
    assert (decision["graph_slots_used"], decision["graph_slots_returned"], decision["normal_slots"]) == (1, 2, 7)
    assert len([source for source in state.sources if source.origin == "normal"]) == 7
    assert len(graph_sources(state.sources)) == 1


async def test_graph_sources_survive_a_tight_token_budget(harness: GraphHarness) -> None:
    corpus = harness.corpus
    chain = harness.chain()
    long_sections = [corpus.passage("doc-a", USER_A, f"Policy section {number}. " + "Detail " * 80) for number in range(4)]
    hits = [fused(chain.ravi, 1), *(fused(section, 2 + index) for index, section in enumerate(long_sections))]
    settings = harness.with_settings(rag_context_tokens=120)

    state = await gather_sources(harness.context(RecordingEmitter(), hits, settings), QUESTION, USER_A, None)

    bridge = next(source for source in graph_sources(state.sources) if source.chunk_id == chain.atlas.parent)
    assert bridge.content == BRIDGE_TEXT
    assert state.context_tokens <= 120


async def test_grading_never_drops_graph_sources(harness: GraphHarness) -> None:
    chain = harness.chain()
    filler = harness.corpus.passage("doc-a", USER_A, "Unrelated travel policy.")
    hits = [fused(chain.ravi, 1), fused(filler, 2)]
    settings = harness.with_settings(grade_chunks=True)

    def keep_first(schema: type[BaseModel]) -> BaseModel:
        return GradeResult(relevant=[1])

    structured = ScriptedStructured(keep_first)
    state = await gather_sources(
        harness.context(RecordingEmitter(), hits, settings, structured=structured), QUESTION, USER_A, None
    )

    assert structured.calls == ["GradeResult"]
    assert [source.chunk_id for source in state.sources if source.origin == "normal"] == [chain.ravi.parent]
    assert chain.atlas.parent in [source.chunk_id for source in graph_sources(state.sources)]


def numbered(n: int, content: str, origin: str = "normal") -> NumberedSource:
    return NumberedSource(n, n, "doc", f"file-{n}.pdf", None, [], content, content[:20], 0.5, origin, ())


def test_hybrid_sql_passages_keep_graph_sources() -> None:
    normal = [numbered(n, "Normal passage text. " * 60) for n in range(1, 5)]
    graph = numbered(5, BRIDGE_TEXT, "graph")

    with_graph = passages_for_sql([*normal, graph], 3000)
    without_graph = passages_for_sql(normal, 3000)

    assert with_graph is not None and BRIDGE_TEXT in with_graph
    assert len(with_graph) <= 3000 + 10
    assert without_graph is not None and BRIDGE_TEXT not in without_graph


async def test_critic_deeper_retrieval_scales_the_slots(harness: GraphHarness) -> None:
    agent = harness.context(RecordingEmitter(), [])

    deeper = deeper_agent(agent, 2)

    assert (deeper.deps.settings.graph_normal_slots, deeper.deps.settings.graph_slots) == (10, 6)
    assert deeper.deps.graph is agent.deps.graph


async def test_answer_cache_scope_includes_graph_settings(harness: GraphHarness) -> None:
    cache = AnswerCache(harness.session_factory)
    disabled = harness.with_settings(graph_enabled=False)

    before = await cache.scope_for(USER_A, "auto", QUESTION, None)
    off = await cache.scope_for(USER_A, "auto", QUESTION, None, graph_cache_marker(disabled))
    on = await cache.scope_for(USER_A, "auto", QUESTION, None, graph_cache_marker(harness.settings))
    retuned = await cache.scope_for(
        USER_A, "auto", QUESTION, None, graph_cache_marker(harness.with_settings(graph_slots=2))
    )

    assert graph_cache_marker(disabled) == ""
    assert off.key == before.key
    assert len({before.key, on.key, retuned.key}) == 3


def test_graph_cache_marker_follows_the_terms_file(tmp_path: Path, harness: GraphHarness) -> None:
    terms = tmp_path / "terms.jsonl"
    terms.write_text('{"label": "PERSON", "pattern": "Ravi"}\n', encoding="utf-8")
    first = graph_cache_marker(harness.with_settings(graph_entity_terms_file=terms))
    terms.write_text('{"label": "PERSON", "pattern": "Meera"}\n', encoding="utf-8")

    assert graph_cache_marker(harness.with_settings(graph_entity_terms_file=terms)) != first
