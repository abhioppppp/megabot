import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.scoping import UnscopedModelError, scoped_select
from app.db.session import build_engine, build_session_factory
from app.models import Chunk, Document, EmbeddingIndex, User


def build_document(user: User, content_hash: str) -> Document:
    return Document(
        user_id=user.id,
        filename=f"{content_hash}.txt",
        mime_type="text/plain",
        size_bytes=1,
        content_hash=content_hash,
    )


def build_chunk(document: Document, content: str) -> Chunk:
    return Chunk(
        document_id=document.id,
        user_id=document.user_id,
        ordinal=0,
        content=content,
        content_hash=content,
    )


async def seed_two_users(session: AsyncSession) -> tuple[User, User]:
    alice = User(email="alice@example.com")
    bob = User(email="bob@example.com")
    session.add_all([alice, bob])
    await session.flush()
    alice_document = build_document(alice, "alice-hash")
    bob_document = build_document(bob, "bob-hash")
    session.add_all([alice_document, bob_document])
    await session.flush()
    session.add_all([build_chunk(alice_document, "alice text"), build_chunk(bob_document, "bob text")])
    await session.commit()
    return alice, bob


async def test_users_only_see_their_own_rows(migrated_settings: Settings) -> None:
    engine = build_engine(migrated_settings.app_db_path)
    session_factory = build_session_factory(engine)
    try:
        async with session_factory() as session:
            alice, bob = await seed_two_users(session)

            alice_documents = (await session.scalars(scoped_select(Document, alice.id))).all()
            bob_chunks = (await session.scalars(scoped_select(Chunk, bob.id))).all()

            assert [document.filename for document in alice_documents] == ["alice-hash.txt"]
            assert [chunk.content for chunk in bob_chunks] == ["bob text"]
    finally:
        await engine.dispose()


def test_scoped_select_rejects_models_without_user_id() -> None:
    with pytest.raises(UnscopedModelError):
        scoped_select(EmbeddingIndex, "some-user")


def test_scoped_select_rejects_empty_user_id() -> None:
    with pytest.raises(ValueError):
        scoped_select(Document, "")
