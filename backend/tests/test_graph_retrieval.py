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
from app.core.config import Settings
from app.db.migrations import upgrade_database
from app.db.session import build_engine, build_session_factory
from app.services.answer_cache import AnswerCache
from app.services.citations import NumberedSource
from app.services.graph_rank import (
    ENTITY,
    PASSAGE,
    EntityGraph,
    entity_paths,
    passage_scores,
    personalized_pagerank,
    rarity_weights,
    restart_vector,
)
from app.services.graph_retrieval import GraphRetrieval, graph_cache_marker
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

QUESTION = "Was anything Ravi leads hit by an outage?"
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


def normal_ids(sources: list[NumberedSource]) -> list[int]:
    return [source.chunk_id for source in sources if source.origin == "normal"]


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
    assert (decision["decision"], decision["reason"]) == ("graph", "graph_found_chunks")
    assert decision["entities"] == ["Ravi"]
    assert decision["seed_passages"] == 2
    [candidate] = decision["candidates"]
    assert (candidate["path"], candidate["path_from"], candidate["hop"]) == (["Ravi", "Project Atlas"], "question", 1)
    assert candidate["score"] > 0
    context = emitter.trace_end("context")
    assert context["graph_sources"] == 1
    assert context["sources"][-1]["origin"] == "graph"
    assert context["sources"][-1]["path"] == ["Ravi", "Project Atlas"]


async def test_many_hop_zero_chunks_about_ravi_do_not_push_out_the_bridge(harness: GraphHarness) -> None:
    corpus = harness.corpus
    chain = harness.chain()
    about_ravi = []
    for topic, onward in (("Priya", "Helios"), ("DevConf", "Berlin"), ("Pune", "Kestrel"), ("Mumbai", "Nova")):
        passage = corpus.passage("doc-a", USER_A, f"Ravi works with {topic}.")
        corpus.mention(USER_A, passage, "Ravi", topic)
        neighbour = corpus.passage("doc-a", USER_A, f"{topic} is connected to {onward}.")
        corpus.mention(USER_A, neighbour, topic, onward)
        about_ravi.append(passage.parent)
    hits = [fused(chain.ravi, 1), fused(chain.outage, 2)]
    emitter = RecordingEmitter()

    state = await gather_sources(harness.context(emitter, hits, harness.with_settings(graph_slots=1)), QUESTION, USER_A, None)

    assert [source.chunk_id for source in graph_sources(state.sources)] == [chain.atlas.parent]
    candidates = emitter.trace_end("decide_retrieval")["candidates"]
    assert candidates[0]["chunk_id"] == chain.atlas.parent
    hop_zero = [candidate for candidate in candidates if candidate["chunk_id"] in about_ravi]
    assert len(hop_zero) == 4
    assert all(candidate["hop"] == 0 and not candidate["chosen"] for candidate in hop_zero)


async def test_graph_mode_keeps_every_normal_result_and_adds_up_to_the_graph_slots(harness: GraphHarness) -> None:
    corpus = harness.corpus
    chain = harness.chain()
    fillers = [corpus.passage("doc-a", USER_A, f"Unrelated handbook section {number}.") for number in range(6)]
    for number in range(4):
        corpus.mention(USER_A, corpus.passage("doc-a", USER_A, f"Falcon maintenance note {number}."), "Falcon")
    hits = [fused(chain.ravi, 1), *(fused(filler, 2 + index) for index, filler in enumerate(fillers)), fused(chain.outage, 8)]
    emitter = RecordingEmitter()

    without_graph = await gather_sources(
        harness.context(RecordingEmitter(), hits, harness.with_settings(graph_enabled=False)), QUESTION, USER_A, None
    )
    with_graph = await gather_sources(harness.context(emitter, hits), QUESTION, USER_A, None)

    assert len(without_graph.sources) == 8
    assert normal_ids(with_graph.sources) == [source.chunk_id for source in without_graph.sources]
    assert len(graph_sources(with_graph.sources)) == 3
    decision = emitter.trace_end("decide_retrieval")
    assert (decision["normal_slots"], decision["graph_slots_used"]) == (8, 3)
    assert decision["candidate_count"] == 5


async def test_a_hop_zero_passage_missed_by_normal_search_can_be_added(harness: GraphHarness) -> None:
    chain = harness.chain()
    mentoring = harness.corpus.passage("doc-a", USER_A, "Ravi mentors new engineers on Thursdays.")
    harness.corpus.mention(USER_A, mentoring, "Ravi")
    hits = [fused(chain.ravi, 1), fused(chain.atlas, 2), fused(chain.outage, 3)]
    emitter = RecordingEmitter()

    state = await gather_sources(harness.context(emitter, hits), QUESTION, USER_A, None)

    [added] = graph_sources(state.sources)
    assert added.chunk_id == mentoring.parent
    assert added.entity_path == ("Ravi",)
    assert emitter.trace_end("decide_retrieval")["candidates"][0]["hop"] == 0


def test_personalized_pagerank_follows_rare_entities_further_than_common_ones() -> None:
    rare, common = 1, 2
    seed, via_rare, via_common = 100, 101, 102
    newsletters = {200 + number: frozenset({common}) for number in range(6)}
    graph = EntityGraph(
        {seed: frozenset({rare, common}), via_rare: frozenset({rare}), via_common: frozenset({common}), **newsletters}
    )
    weights = rarity_weights(9, {rare: 2, common: 8})
    restart = restart_vector([], [seed], weights, graph)

    scores = personalized_pagerank(graph, weights, restart, 0.3)
    passages = passage_scores(scores)

    assert weights[rare] > weights[common]
    assert passages[via_rare] > passages[via_common] > 0
    assert sum(scores.values()) == pytest.approx(1.0)
    assert restart == {(PASSAGE, seed): 1.0}


def test_restart_splits_between_question_entities_and_seed_passages() -> None:
    graph = EntityGraph({10: frozenset({1, 2}), 20: frozenset({2})})
    weights = {1: 3.0, 2: 1.0}

    restart = restart_vector([1, 2, 99], [10, 20, 77], weights, graph)

    assert restart == {
        (ENTITY, 1): pytest.approx(0.375),
        (ENTITY, 2): pytest.approx(0.125),
        (PASSAGE, 10): pytest.approx(0.25),
        (PASSAGE, 20): pytest.approx(0.25),
    }
    assert restart_vector([99], [77], weights, graph) == {}


def test_entity_paths_are_shortest_chains_from_the_sources() -> None:
    graph = EntityGraph({1: frozenset({10, 20}), 2: frozenset({20, 30}), 3: frozenset({30, 40}), 4: frozenset({10, 40})})

    paths = entity_paths(graph, [10])

    assert paths == {1: (10,), 4: (10,), 2: (10, 20), 3: (10, 40)}


async def test_a_short_name_matches_a_longer_entity_only_when_exactly_one_fits(harness: GraphHarness) -> None:
    corpus = harness.corpus
    corpus.entity(USER_A, "Ravi Menon", "person")
    corpus.entity(USER_A, "Meera Iyer", "person")
    corpus.entity(USER_A, "Meera Shah", "person")
    corpus.entity(USER_B, "Ravi Kumar", "person")
    corpus.connection.commit()
    question = "Did Ravi's team meet Meera?"

    first = await harness.graph().match_entities(question, USER_A)
    corpus.entity(USER_A, "Ravi", "person")
    corpus.connection.commit()
    second = await harness.graph().match_entities(question, USER_A)

    assert [(entity.name, entity.matched_by, entity.question_words) for entity in first] == [
        ("Ravi Menon", "short_name", "ravi")
    ]
    assert [(entity.name, entity.matched_by) for entity in second] == [("Ravi", "exact")]


async def test_short_name_matches_show_in_the_trace(harness: GraphHarness) -> None:
    corpus = harness.corpus
    lead = corpus.passage("doc-a", USER_A, "Ravi Menon leads Project Atlas.")
    corpus.mention(USER_A, lead, "Ravi Menon", "Project Atlas")
    bridge = corpus.passage("doc-a", USER_A, BRIDGE_TEXT)
    corpus.mention(USER_A, bridge, "Project Atlas", "Falcon")
    emitter = RecordingEmitter()

    state = await gather_sources(harness.context(emitter, [fused(lead, 1)]), QUESTION, USER_A, None)

    decision = emitter.trace_end("decide_retrieval")
    assert decision["entities"] == ["Ravi Menon"]
    assert decision["short_names"] == ["ravi -> Ravi Menon"]
    assert [source.entity_path for source in graph_sources(state.sources)] == [("Ravi Menon", "Project Atlas")]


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
    ravi = corpus.entity(USER_A, "Ravi")

    subgraph = await harness.graph().subgraph(USER_A, None, [ravi], [chain.ravi.parent, other.ravi.parent], 2)
    state = await gather_sources(
        harness.context(RecordingEmitter(), [fused(chain.ravi, 1), fused(chain.outage, 2)]), QUESTION, USER_A, None
    )

    assert set(subgraph.graph.passage_entities) == {chain.ravi.parent, chain.atlas.parent, chain.outage.parent}
    assert subgraph.user_passages == 3
    assert not user_b_chunks & {source.chunk_id for source in state.sources}


async def test_graph_stays_inside_the_selected_documents(harness: GraphHarness) -> None:
    corpus = harness.corpus
    ravi = corpus.passage("doc-a", USER_A, "Ravi leads Project Atlas.")
    elsewhere = corpus.passage("doc-a2", USER_A, BRIDGE_TEXT)
    corpus.mention(USER_A, ravi, "Ravi", "Project Atlas")
    corpus.mention(USER_A, elsewhere, "Project Atlas", "Falcon")
    ravi_entity = corpus.entity(USER_A, "Ravi")

    scoped = await harness.graph().subgraph(USER_A, ["doc-a"], [ravi_entity], [], 2)
    everywhere = await harness.graph().subgraph(USER_A, None, [ravi_entity], [], 2)
    nothing = await harness.graph().subgraph(USER_A, [], [ravi_entity], [], 2)

    assert elsewhere.parent not in scoped.graph.passage_entities
    assert elsewhere.parent in everywhere.graph.passage_entities
    assert nothing.graph.passage_entities == {}


async def test_the_neighbourhood_stops_at_the_hop_limit(harness: GraphHarness) -> None:
    chain = harness.chain()
    ravi = harness.corpus.entity(USER_A, "Ravi")

    one_hop = await harness.graph().subgraph(USER_A, None, [ravi], [], 1)
    two_hops = await harness.graph().subgraph(USER_A, None, [ravi], [], 2)

    assert set(one_hop.graph.passage_entities) == {chain.ravi.parent, chain.atlas.parent}
    assert chain.outage.parent in two_hops.graph.passage_entities
    paths = entity_paths(two_hops.graph, [ravi])
    assert [two_hops.names[entity] for entity in paths[chain.outage.parent]] == ["Ravi", "Project Atlas", "Falcon"]


async def test_common_entities_are_followed_but_rare_links_rank_first(harness: GraphHarness) -> None:
    corpus = harness.corpus
    chain = harness.chain()
    newsletters = [corpus.passage("doc-a", USER_A, f"Orbis Labs newsletter {number}.") for number in range(7)]
    for passage in (chain.ravi, chain.atlas, chain.outage, *newsletters):
        corpus.mention(USER_A, passage, "Orbis Labs")
    emitter = RecordingEmitter()

    state = await gather_sources(
        harness.context(emitter, [fused(chain.ravi, 1), fused(chain.outage, 2)]),
        "What does Orbis Labs say about Ravi?",
        USER_A,
        None,
    )

    decision = emitter.trace_end("decide_retrieval")
    assert decision["entities"] == ["Ravi", "Orbis Labs"]
    assert "hubs" not in decision
    assert decision["candidates"][0]["chunk_id"] == chain.atlas.parent
    assert decision["candidate_count"] == 8
    assert graph_sources(state.sources)[0].chunk_id == chain.atlas.parent


async def test_without_entities_anywhere_normal_search_is_kept(harness: GraphHarness) -> None:
    plain = harness.corpus.passage("doc-a", USER_A, "Travel must be booked two weeks ahead.")
    emitter = RecordingEmitter()

    state = await gather_sources(harness.context(emitter, [fused(plain, 1)]), "What is the travel policy?", USER_A, None)

    decision = emitter.trace_end("decide_retrieval")
    assert (decision["decision"], decision["reason"]) == ("normal", "no_graph_seeds")
    assert graph_sources(state.sources) == []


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
    assert normal_ids(on.sources) == [source.chunk_id for source in off.sources]
    assert len(on.sources) == len(off.sources) + 1


async def test_no_relevant_normal_hits_keeps_the_hand_off_without_graph(harness: GraphHarness) -> None:
    harness.chain()
    emitter = RecordingEmitter()

    state = await gather_sources(harness.context(emitter, []), QUESTION, USER_A, None)

    assert state.no_sources_reason == "no relevant sources"
    assert state.sources == []
    assert "decide_retrieval" not in emitter.nodes()


async def test_graph_sources_only_use_tokens_the_normal_results_leave(harness: GraphHarness) -> None:
    corpus = harness.corpus
    chain = harness.chain()
    long_section = corpus.passage("doc-a", USER_A, "Policy section. " + "Detail " * 80)
    full = [fused(long_section, 1), fused(chain.ravi, 2)]
    roomy = [fused(chain.ravi, 1), fused(long_section, 2)]
    budget = harness.with_settings(rag_context_tokens=120)
    budget_off = harness.with_settings(rag_context_tokens=120, graph_enabled=False)

    crowded = await gather_sources(harness.context(RecordingEmitter(), full, budget), QUESTION, USER_A, None)
    crowded_off = await gather_sources(harness.context(RecordingEmitter(), full, budget_off), QUESTION, USER_A, None)
    spare = await gather_sources(harness.context(RecordingEmitter(), roomy, budget), QUESTION, USER_A, None)

    assert graph_sources(crowded.sources) == []
    assert crowded.sources == crowded_off.sources
    bridge = next(source for source in graph_sources(spare.sources) if source.chunk_id == chain.atlas.parent)
    assert bridge.content == BRIDGE_TEXT
    assert normal_ids(spare.sources) == [chain.ravi.parent]
    assert spare.context_tokens <= 120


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
    assert normal_ids(state.sources) == [chain.ravi.parent]
    assert chain.atlas.parent in [source.chunk_id for source in graph_sources(state.sources)]


def numbered(n: int, content: str, origin: str = "normal") -> NumberedSource:
    return NumberedSource(n, n, "doc", f"file-{n}.pdf", None, [], content, content[:20], 0.5, origin, ())


def test_hybrid_sql_passages_put_normal_passages_first() -> None:
    normal = [numbered(n, "Normal passage text. " * 60) for n in range(1, 5)]
    graph = numbered(5, BRIDGE_TEXT, "graph")

    with_graph = passages_for_sql([*normal, graph], 3000)
    without_graph = passages_for_sql(normal, 3000)
    single = passages_for_sql(normal[:1], 10_000)

    assert with_graph is not None and without_graph is not None and single is not None
    assert with_graph.startswith(without_graph)
    assert BRIDGE_TEXT in with_graph and BRIDGE_TEXT not in without_graph
    assert passages_for_sql([normal[0], graph], len(single)) == single


async def test_critic_deeper_retrieval_scales_the_graph_slots(harness: GraphHarness) -> None:
    agent = harness.context(RecordingEmitter(), [])

    deeper = deeper_agent(agent, 2)

    assert (deeper.deps.settings.graph_slots, deeper.deps.settings.rag_top_n) == (6, 16)
    assert deeper.deps.graph is agent.deps.graph


async def test_answer_cache_scope_includes_graph_settings(harness: GraphHarness) -> None:
    cache = AnswerCache(harness.session_factory)
    disabled = harness.with_settings(graph_enabled=False)

    before = await cache.scope_for(USER_A, "auto", QUESTION, None)
    off = await cache.scope_for(USER_A, "auto", QUESTION, None, graph_cache_marker(disabled))
    on = await cache.scope_for(USER_A, "auto", QUESTION, None, graph_cache_marker(harness.settings))
    fewer_slots = await cache.scope_for(
        USER_A, "auto", QUESTION, None, graph_cache_marker(harness.with_settings(graph_slots=2))
    )
    other_restart = await cache.scope_for(
        USER_A, "auto", QUESTION, None, graph_cache_marker(harness.with_settings(graph_restart_probability=0.5))
    )

    assert graph_cache_marker(disabled) == ""
    assert off.key == before.key
    assert len({before.key, on.key, fewer_slots.key, other_restart.key}) == 4


def test_graph_cache_marker_follows_the_terms_file(tmp_path: Path, harness: GraphHarness) -> None:
    terms = tmp_path / "terms.jsonl"
    terms.write_text('{"label": "PERSON", "pattern": "Ravi"}\n', encoding="utf-8")
    first = graph_cache_marker(harness.with_settings(graph_entity_terms_file=terms))
    terms.write_text('{"label": "PERSON", "pattern": "Meera"}\n', encoding="utf-8")

    assert graph_cache_marker(harness.with_settings(graph_entity_terms_file=terms)) != first
