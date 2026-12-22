import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.services.entity_names import question_ngrams
from app.services.entity_terms import load_entity_terms
from app.services.retrieval import document_filter, scoped_parameters, scoped_text

WALK_ROW_LIMIT = 20000
ENTITY_ID_SEPARATOR = ","

MATCH_ENTITIES_SQL = (
    "SELECT entities.id, entities.name, "
    "(SELECT count(*) FROM chunk_entities AS uses "
    "WHERE uses.entity_id = entities.id AND uses.user_id = :user_id) AS chunk_count "
    "FROM entities "
    "WHERE entities.user_id = :user_id AND entities.normalized_name IN (SELECT value FROM json_each(:grams)) "
    "ORDER BY entities.id"
)

USER_PARENT_CHUNKS_SQL = "SELECT count(*) FROM chunks WHERE user_id = :user_id AND parent_chunk_id IS NULL"

CHUNK_ENTITIES_SQL = (
    "SELECT links.chunk_id, links.entity_id FROM chunk_entities AS links "
    "WHERE links.user_id = :user_id AND links.chunk_id IN (SELECT value FROM json_each(:chunk_ids)) "
    "AND (SELECT count(*) FROM chunk_entities AS uses "
    "WHERE uses.entity_id = links.entity_id AND uses.user_id = :user_id) <= :hub_limit"
)


def walk_sql(document_ids: Sequence[str] | None) -> str:
    scope = document_filter("chunks.document_id", document_ids)
    return (
        "WITH RECURSIVE "
        "seed(entity_id, name) AS ("
        " SELECT entities.id, entities.name FROM entities"
        " WHERE entities.user_id = :user_id AND entities.id IN (SELECT value FROM json_each(:seed_ids))"
        "), "
        "walk(chunk_id, hop, entity_ids, path) AS ("
        " SELECT links.chunk_id, 0, ',' || seed.entity_id || ',', json_array(seed.name)"
        " FROM seed"
        " JOIN chunk_entities AS links ON links.entity_id = seed.entity_id AND links.user_id = :user_id"
        " JOIN chunks ON chunks.id = links.chunk_id AND chunks.user_id = :user_id"
        f" AND chunks.parent_chunk_id IS NULL{scope}"
        " UNION"
        " SELECT next_links.chunk_id, walk.hop + 1, walk.entity_ids || bridge.id || ',',"
        " json_insert(walk.path, '$[#]', bridge.name)"
        " FROM walk"
        " JOIN chunk_entities AS here ON here.chunk_id = walk.chunk_id AND here.user_id = :user_id"
        " JOIN entities AS bridge ON bridge.id = here.entity_id AND bridge.user_id = :user_id"
        " JOIN chunk_entities AS next_links ON next_links.entity_id = bridge.id"
        " AND next_links.user_id = :user_id AND next_links.chunk_id <> walk.chunk_id"
        " JOIN chunks ON chunks.id = next_links.chunk_id AND chunks.user_id = :user_id"
        f" AND chunks.parent_chunk_id IS NULL{scope}"
        " WHERE walk.hop < :max_hops"
        " AND instr(walk.entity_ids, ',' || bridge.id || ',') = 0"
        " AND (SELECT count(*) FROM chunk_entities AS uses"
        " WHERE uses.entity_id = bridge.id AND uses.user_id = :user_id) <= :hub_limit"
        " LIMIT :row_limit"
        ") "
        "SELECT chunk_id, hop, entity_ids, path FROM walk ORDER BY hop, chunk_id"
    )


@dataclass(frozen=True)
class MatchedEntity:
    entity_id: int
    name: str
    chunk_count: int
    hub: bool


@dataclass(frozen=True)
class GraphChunk:
    chunk_id: int
    hop: int
    path: tuple[str, ...]
    path_entity_ids: tuple[int, ...]


@dataclass(frozen=True)
class GraphExpansion:
    matched: list[MatchedEntity] = field(default_factory=list)
    chunks: list[GraphChunk] = field(default_factory=list)
    user_chunks: int = 0
    hub_limit: int | None = None

    @property
    def seeds(self) -> list[MatchedEntity]:
        return [entity for entity in self.matched if not entity.hub]

    @property
    def hubs(self) -> list[MatchedEntity]:
        return [entity for entity in self.matched if entity.hub]


@dataclass(frozen=True)
class GraphLimits:
    max_hops: int
    hub_share: float
    hub_min_chunks: int

    @classmethod
    def from_settings(cls, settings: Settings) -> "GraphLimits":
        return cls(settings.graph_max_hops, settings.graph_hub_share, settings.graph_hub_min_chunks)


def hub_limit_for(user_chunks: int, limits: GraphLimits) -> int | None:
    if user_chunks < limits.hub_min_chunks:
        return None
    return math.floor(limits.hub_share * user_chunks)


def sql_hub_limit(hub_limit: int | None, user_chunks: int) -> int:
    return user_chunks + 1 if hub_limit is None else hub_limit


def parse_entity_ids(raw: str) -> tuple[int, ...]:
    return tuple(int(part) for part in raw.split(ENTITY_ID_SEPARATOR) if part)


def shortest_paths(rows: Sequence[Any]) -> list[GraphChunk]:
    best: dict[int, GraphChunk] = {}
    for row in rows:
        candidate = GraphChunk(int(row[0]), int(row[1]), tuple(json.loads(row[3])), parse_entity_ids(str(row[2])))
        current = best.get(candidate.chunk_id)
        if current is None or (candidate.hop, candidate.path) < (current.hop, current.path):
            best[candidate.chunk_id] = candidate
    return sorted(best.values(), key=lambda chunk: (chunk.hop, chunk.chunk_id))


def graph_cache_marker(settings: Settings) -> str:
    if not settings.graph_enabled:
        return ""
    try:
        terms_digest = load_entity_terms(settings.graph_entity_terms_file).digest
    except ValueError:
        terms_digest = "unreadable"
    values = [
        settings.graph_max_hops,
        settings.graph_normal_slots,
        settings.graph_slots,
        settings.graph_hub_share,
        settings.graph_hub_min_chunks,
        settings.graph_hint_threshold,
        terms_digest,
    ]
    return "graph:" + json.dumps(values)


class GraphRetrieval:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def expand(
        self, query: str, user_id: str, document_ids: Sequence[str] | None, limits: GraphLimits
    ) -> GraphExpansion:
        grams = question_ngrams(query)
        if not grams or (document_ids is not None and not document_ids):
            return GraphExpansion()
        async with self._session_factory() as session:
            user_chunks = int((await session.execute(text(USER_PARENT_CHUNKS_SQL), {"user_id": user_id})).scalar_one())
            hub_limit = hub_limit_for(user_chunks, limits)
            matched = await self._match(session, user_id, grams, hub_limit)
            seeds = [entity.entity_id for entity in matched if not entity.hub]
            chunks = await self._walk(session, user_id, document_ids, seeds, limits, sql_hub_limit(hub_limit, user_chunks))
        return GraphExpansion(matched=matched, chunks=chunks, user_chunks=user_chunks, hub_limit=hub_limit)

    async def chunk_entities(
        self, chunk_ids: Sequence[int], user_id: str, expansion: GraphExpansion
    ) -> dict[int, set[int]]:
        if not chunk_ids:
            return {}
        parameters = {
            "user_id": user_id,
            "chunk_ids": json.dumps(list(chunk_ids)),
            "hub_limit": sql_hub_limit(expansion.hub_limit, expansion.user_chunks),
        }
        found: dict[int, set[int]] = {}
        async with self._session_factory() as session:
            for chunk_id, entity_id in await session.execute(text(CHUNK_ENTITIES_SQL), parameters):
                found.setdefault(int(chunk_id), set()).add(int(entity_id))
        return found

    async def _match(
        self, session: AsyncSession, user_id: str, grams: list[str], hub_limit: int | None
    ) -> list[MatchedEntity]:
        rows = await session.execute(text(MATCH_ENTITIES_SQL), {"user_id": user_id, "grams": json.dumps(grams)})
        return [
            MatchedEntity(int(row[0]), str(row[1]), int(row[2]), hub_limit is not None and int(row[2]) > hub_limit)
            for row in rows
        ]

    async def _walk(
        self,
        session: AsyncSession,
        user_id: str,
        document_ids: Sequence[str] | None,
        seeds: list[int],
        limits: GraphLimits,
        hub_limit: int,
    ) -> list[GraphChunk]:
        if not seeds:
            return []
        parameters = scoped_parameters(
            user_id,
            document_ids,
            seed_ids=json.dumps(seeds),
            max_hops=limits.max_hops,
            hub_limit=hub_limit,
            row_limit=WALK_ROW_LIMIT,
        )
        rows = (await session.execute(scoped_text(walk_sql(document_ids), document_ids), parameters)).all()
        return shortest_paths(rows)
