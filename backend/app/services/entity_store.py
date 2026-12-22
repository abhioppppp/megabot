from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import delete, exists, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, ChunkEntity, Document, Entity

BATCH_ROWS = 500


class NamedEntity(Protocol):
    @property
    def normalized_name(self) -> str: ...

    @property
    def name(self) -> str: ...

    @property
    def type(self) -> str: ...


@dataclass(frozen=True)
class EntityRefresh:
    parents: int
    entities: int
    links: int
    orphans_removed: int

    def as_detail(self) -> dict[str, int]:
        return {
            "parents": self.parents,
            "entities": self.entities,
            "links": self.links,
            "orphan_entities_removed": self.orphans_removed,
        }


def batches[ItemType](items: Sequence[ItemType], size: int = BATCH_ROWS) -> Iterator[Sequence[ItemType]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def affected(result: Any) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


async def parent_texts(session: AsyncSession, document_id: str, user_id: str) -> list[tuple[int, str]]:
    rows = await session.execute(
        select(Chunk.id, Chunk.content)
        .where(Chunk.document_id == document_id, Chunk.user_id == user_id, Chunk.parent_chunk_id.is_(None))
        .order_by(Chunk.id)
    )
    return [(int(chunk_id), str(content)) for chunk_id, content in rows]


async def remove_orphan_entities(session: AsyncSession, user_id: str) -> int:
    linked = exists().where(ChunkEntity.entity_id == Entity.id)
    result = await session.execute(delete(Entity).where(Entity.user_id == user_id, ~linked))
    return affected(result)


async def remove_document_links(session: AsyncSession, document_id: str, user_id: str) -> None:
    document_chunks = select(Chunk.id).where(Chunk.document_id == document_id, Chunk.user_id == user_id)
    await session.execute(
        delete(ChunkEntity).where(ChunkEntity.user_id == user_id, ChunkEntity.chunk_id.in_(document_chunks))
    )


async def upsert_entities(session: AsyncSession, user_id: str, entities: Sequence[NamedEntity]) -> dict[str, int]:
    unique = list({entity.normalized_name: entity for entity in entities}.values())
    for entity_batch in batches(unique):
        rows = [
            {"user_id": user_id, "name": entity.name, "normalized_name": entity.normalized_name, "type": entity.type}
            for entity in entity_batch
        ]
        await session.execute(insert(Entity).values(rows).on_conflict_do_nothing())
    names = [entity.normalized_name for entity in unique]
    found: dict[str, int] = {}
    for name_batch in batches(names):
        rows_found = await session.execute(
            select(Entity.normalized_name, Entity.id).where(
                Entity.user_id == user_id, Entity.normalized_name.in_(name_batch)
            )
        )
        found.update({str(name): int(entity_id) for name, entity_id in rows_found})
    return found


async def insert_links(session: AsyncSession, user_id: str, links: Sequence[tuple[int, int]]) -> None:
    for batch in batches(links):
        rows = [{"user_id": user_id, "chunk_id": chunk_id, "entity_id": entity_id} for chunk_id, entity_id in batch]
        await session.execute(insert(ChunkEntity).values(rows).on_conflict_do_nothing())


async def save_document_entities(
    session: AsyncSession,
    document_id: str,
    user_id: str,
    found: Sequence[tuple[int, Sequence[NamedEntity]]],
    version: str,
) -> EntityRefresh:
    await remove_document_links(session, document_id, user_id)
    entity_ids = await upsert_entities(session, user_id, [entity for _chunk, entities in found for entity in entities])
    links = list(
        dict.fromkeys(
            (chunk_id, entity_ids[entity.normalized_name]) for chunk_id, entities in found for entity in entities
        )
    )
    await insert_links(session, user_id, links)
    orphans = await remove_orphan_entities(session, user_id)
    await session.execute(
        update(Document).where(Document.id == document_id, Document.user_id == user_id).values(entities_version=version)
    )
    return EntityRefresh(parents=len(found), entities=len(entity_ids), links=len(links), orphans_removed=orphans)
