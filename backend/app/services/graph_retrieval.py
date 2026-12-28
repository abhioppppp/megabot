import json
from collections.abc import Sequence
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.services.entity_names import question_ngrams
from app.services.entity_terms import load_entity_terms
from app.services.graph_rank import EntityGraph
from app.services.retrieval import document_filter, scoped_parameters, scoped_text

RANKING_VERSION = "ppr-1"
LINK_LIMIT = 20000
EXACT_MATCH = "exact"
SHORT_NAME_MATCH = "short_name"

EXACT_ENTITIES_SQL = (
    "SELECT entities.id, entities.name, entities.normalized_name FROM entities "
    "WHERE entities.user_id = :user_id AND entities.normalized_name IN (SELECT value FROM json_each(:grams)) "
    "ORDER BY entities.id"
)

SHORT_NAME_ENTITIES_SQL = (
    "SELECT grams.value, min(entities.id), min(entities.name), count(*) AS fits "
    "FROM json_each(:grams) AS grams "
    "JOIN entities ON entities.user_id = :user_id AND entities.normalized_name <> grams.value "
    "AND instr(' ' || entities.normalized_name || ' ', ' ' || grams.value || ' ') > 0 "
    "GROUP BY grams.value HAVING fits = 1 ORDER BY grams.value"
)

USER_PARENT_CHUNKS_SQL = "SELECT count(*) FROM chunks WHERE user_id = :user_id AND parent_chunk_id IS NULL"

ENTITY_NAMES_SQL = (
    "SELECT entities.id, entities.name FROM entities "
    "WHERE entities.user_id = :user_id AND entities.id IN (SELECT value FROM json_each(:entity_ids))"
)

PASSAGES_PER_ENTITY_SQL = (
    "SELECT links.entity_id, count(*) FROM chunk_entities AS links "
    "JOIN chunks ON chunks.id = links.chunk_id AND chunks.user_id = :user_id AND chunks.parent_chunk_id IS NULL "
    "WHERE links.user_id = :user_id AND links.entity_id IN (SELECT value FROM json_each(:entity_ids)) "
    "GROUP BY links.entity_id"
)


def links_of_chunks_sql(document_ids: Sequence[str] | None) -> str:
    return (
        "SELECT links.chunk_id, links.entity_id FROM chunk_entities AS links "
        "JOIN chunks ON chunks.id = links.chunk_id AND chunks.user_id = :user_id AND chunks.parent_chunk_id IS NULL"
        f"{document_filter('chunks.document_id', document_ids)} "
        "JOIN entities ON entities.id = links.entity_id AND entities.user_id = :user_id "
        "WHERE links.user_id = :user_id AND links.chunk_id IN (SELECT value FROM json_each(:chunk_ids)) "
        "ORDER BY links.chunk_id, links.entity_id LIMIT :link_limit"
    )


def chunks_with_entities_sql(document_ids: Sequence[str] | None) -> str:
    return (
        "SELECT DISTINCT links.chunk_id FROM chunk_entities AS links "
        "JOIN chunks ON chunks.id = links.chunk_id AND chunks.user_id = :user_id AND chunks.parent_chunk_id IS NULL"
        f"{document_filter('chunks.document_id', document_ids)} "
        "WHERE links.user_id = :user_id AND links.entity_id IN (SELECT value FROM json_each(:entity_ids)) "
        "ORDER BY links.chunk_id LIMIT :link_limit"
    )


@dataclass(frozen=True)
class MatchedEntity:
    entity_id: int
    name: str
    matched_by: str
    question_words: str


@dataclass(frozen=True)
class EntitySubgraph:
    graph: EntityGraph
    names: dict[int, str] = field(default_factory=dict)
    passages_per_entity: dict[int, int] = field(default_factory=dict)
    user_passages: int = 0


def graph_cache_marker(settings: Settings) -> str:
    if not settings.graph_enabled:
        return ""
    try:
        terms_digest = load_entity_terms(settings.graph_entity_terms_file).digest
    except ValueError:
        terms_digest = "unreadable"
    values = [
        RANKING_VERSION,
        settings.graph_max_hops,
        settings.graph_slots,
        settings.graph_seed_passages,
        settings.graph_restart_probability,
        settings.graph_hint_threshold,
        terms_digest,
    ]
    return "graph:" + json.dumps(values)


def unmatched_grams(grams: Sequence[str], exact: Sequence[MatchedEntity]) -> list[str]:
    matched = {entity.question_words for entity in exact}
    return [gram for gram in grams if gram not in matched]


def unique_entities(matches: Sequence[MatchedEntity]) -> list[MatchedEntity]:
    seen: dict[int, MatchedEntity] = {}
    for match in matches:
        seen.setdefault(match.entity_id, match)
    return list(seen.values())


class GraphRetrieval:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def match_entities(self, query: str, user_id: str) -> list[MatchedEntity]:
        grams = question_ngrams(query)
        if not grams:
            return []
        async with self._session_factory() as session:
            exact = await self._exact(session, user_id, grams)
            short = await self._short_names(session, user_id, unmatched_grams(grams, exact))
        return unique_entities([*exact, *short])

    async def subgraph(
        self,
        user_id: str,
        document_ids: Sequence[str] | None,
        entity_ids: Sequence[int],
        seed_chunk_ids: Sequence[int],
        max_hops: int,
    ) -> EntitySubgraph:
        if document_ids is not None and not document_ids:
            return EntitySubgraph(EntityGraph({}))
        async with self._session_factory() as session:
            links = await self._neighbourhood(session, user_id, document_ids, entity_ids, seed_chunk_ids, max_hops)
            graph = EntityGraph({chunk: frozenset(entities) for chunk, entities in links.items()})
            every_entity = sorted({*entity_ids, *graph.entity_passages})
            names = await self._names(session, user_id, every_entity)
            counts = await self._passages_per_entity(session, user_id, every_entity)
            user_passages = int((await session.execute(text(USER_PARENT_CHUNKS_SQL), {"user_id": user_id})).scalar_one())
        return EntitySubgraph(graph=graph, names=names, passages_per_entity=counts, user_passages=user_passages)

    async def _exact(self, session: AsyncSession, user_id: str, grams: list[str]) -> list[MatchedEntity]:
        rows = await session.execute(text(EXACT_ENTITIES_SQL), {"user_id": user_id, "grams": json.dumps(grams)})
        return [MatchedEntity(int(row[0]), str(row[1]), EXACT_MATCH, str(row[2])) for row in rows]

    async def _short_names(self, session: AsyncSession, user_id: str, grams: list[str]) -> list[MatchedEntity]:
        if not grams:
            return []
        rows = await session.execute(text(SHORT_NAME_ENTITIES_SQL), {"user_id": user_id, "grams": json.dumps(grams)})
        return [MatchedEntity(int(row[1]), str(row[2]), SHORT_NAME_MATCH, str(row[0])) for row in rows]

    async def _neighbourhood(
        self,
        session: AsyncSession,
        user_id: str,
        document_ids: Sequence[str] | None,
        entity_ids: Sequence[int],
        seed_chunk_ids: Sequence[int],
        max_hops: int,
    ) -> dict[int, set[int]]:
        links: dict[int, set[int]] = {}
        await self._add_links(session, user_id, document_ids, list(seed_chunk_ids), links)
        frontier = set(entity_ids) | {entity for entities in links.values() for entity in entities}
        seen_entities = set(frontier)
        for _ in range(max_hops + 1):
            if not frontier or sum(len(entities) for entities in links.values()) >= LINK_LIMIT:
                break
            chunks = await self._chunks_with(session, user_id, document_ids, sorted(frontier))
            await self._add_links(session, user_id, document_ids, [chunk for chunk in chunks if chunk not in links], links)
            reached = {entity for entities in links.values() for entity in entities}
            frontier = reached - seen_entities
            seen_entities |= reached
        return links

    async def _chunks_with(
        self, session: AsyncSession, user_id: str, document_ids: Sequence[str] | None, entity_ids: list[int]
    ) -> list[int]:
        parameters = scoped_parameters(user_id, document_ids, entity_ids=json.dumps(entity_ids), link_limit=LINK_LIMIT)
        rows = await session.execute(scoped_text(chunks_with_entities_sql(document_ids), document_ids), parameters)
        return [int(row[0]) for row in rows]

    async def _add_links(
        self,
        session: AsyncSession,
        user_id: str,
        document_ids: Sequence[str] | None,
        chunk_ids: list[int],
        links: dict[int, set[int]],
    ) -> None:
        if not chunk_ids:
            return
        parameters = scoped_parameters(user_id, document_ids, chunk_ids=json.dumps(chunk_ids), link_limit=LINK_LIMIT)
        for chunk_id, entity_id in await session.execute(
            scoped_text(links_of_chunks_sql(document_ids), document_ids), parameters
        ):
            links.setdefault(int(chunk_id), set()).add(int(entity_id))

    async def _names(self, session: AsyncSession, user_id: str, entity_ids: list[int]) -> dict[int, str]:
        if not entity_ids:
            return {}
        rows = await session.execute(text(ENTITY_NAMES_SQL), {"user_id": user_id, "entity_ids": json.dumps(entity_ids)})
        return {int(row[0]): str(row[1]) for row in rows}

    async def _passages_per_entity(self, session: AsyncSession, user_id: str, entity_ids: list[int]) -> dict[int, int]:
        if not entity_ids:
            return {}
        rows = await session.execute(
            text(PASSAGES_PER_ENTITY_SQL), {"user_id": user_id, "entity_ids": json.dumps(entity_ids)}
        )
        return {int(row[0]): int(row[1]) for row in rows}
