import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import sqlite_vec

from app.core.config import Settings
from app.db.migrations import upgrade_database
from app.db.session import build_engine, build_session_factory
from app.db.startup_checks import StartupCheckError, ensure_embedding_index
from app.llm.errors import LLMError
from app.scripts.reembed import ReembedRefused, reembed
from tests.conftest import build_test_settings
from tests.graph_fakes import USER_A, USER_B, GraphCorpus
from tests.llm_fakes import embedding_reply, error_reply, request_body
from tests.local_embedding_fakes import LOCAL_MODEL, install_fake_fastembed

OLD_MODEL = "test/embedding-model:free"
NEW_MODEL = "test/new-embedding:free"
OLD_VECTOR = [1.0, 0.0, 0.0, 0.0]
NEW_VECTOR = [0.0, 0.0, 0.0, 2.0]


class FakeEmbeddings:
    def __init__(self, vector: list[float] = NEW_VECTOR, status: int = 200) -> None:
        self.vector = vector
        self.status = status
        self.bodies: list[dict[str, object]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = request_body(request)
        self.bodies.append(body)
        if self.status != 200:
            return error_reply(self.status)
        return embedding_reply([self.vector for _ in body["input"]])

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url="https://openrouter.test/", transport=httpx.MockTransport(self.handle))


@pytest.fixture
def old_settings(tmp_path: Path) -> Settings:
    settings = build_test_settings(tmp_path / "data", embedding_dim=4, embed_batch_size=2)
    upgrade_database(settings)
    return settings


@pytest.fixture
def corpus(old_settings: Settings) -> Iterator[GraphCorpus]:
    corpus = GraphCorpus(old_settings)
    for user, document, texts in (
        (USER_A, "doc-a", ["alpha", "beta", "shared"]),
        (USER_B, "doc-b", ["shared"]),
    ):
        corpus.user(user)
        corpus.document(document, user, f"{document}.txt")
        for text in texts:
            passage = corpus.passage(document, user, text)
            corpus.connection.execute(
                "INSERT INTO chunk_vectors (chunk_id, user_id, document_id, embedding) VALUES (?, ?, ?, ?)",
                (passage.child, user, document, sqlite_vec.serialize_float32(OLD_VECTOR)),
            )
    corpus.connection.execute(
        "UPDATE chunks SET metadata = ? WHERE content = 'alpha'",
        (json.dumps({"heading_path": ["Guide", "Start"], "embedding_model": OLD_MODEL}),),
    )
    corpus.connection.execute(
        "INSERT INTO embedding_indexes (id, model, dimension, created_at) VALUES ('old', ?, 4, '2026-01-01 00:00:00.000000')",
        (OLD_MODEL,),
    )
    corpus.connection.commit()
    yield corpus
    corpus.close()


def target_settings(settings: Settings, model: str, **overrides: object) -> Settings:
    return settings.model_copy(update={"embedding_model": model, **overrides})


def stored_vectors(corpus: GraphCorpus) -> list[tuple[str, str, list[float]]]:
    rows = corpus.connection.execute(
        "SELECT user_id, document_id, vec_to_json(embedding) FROM chunk_vectors ORDER BY chunk_id"
    ).fetchall()
    return [(row[0], row[1], json.loads(row[2])) for row in rows]


def index_models(corpus: GraphCorpus) -> list[str]:
    return [row[0] for row in corpus.connection.execute("SELECT model FROM embedding_indexes ORDER BY created_at")]


def assert_unchanged(corpus: GraphCorpus) -> None:
    assert [vector for _, _, vector in stored_vectors(corpus)] == [OLD_VECTOR] * 4
    assert index_models(corpus) == [OLD_MODEL]


async def check_index(settings: Settings) -> None:
    engine = build_engine(settings.app_db_path)
    try:
        await ensure_embedding_index(build_session_factory(engine), settings)
    finally:
        await engine.dispose()


async def test_every_vector_is_replaced_and_keeps_its_owner(old_settings: Settings, corpus: GraphCorpus) -> None:
    fake = FakeEmbeddings()
    settings = target_settings(old_settings, NEW_MODEL)

    assert await reembed(settings, confirmed=True, http_client=fake.client())

    assert stored_vectors(corpus) == [
        (USER_A, "doc-a", [0.0, 0.0, 0.0, 1.0]),
        (USER_A, "doc-a", [0.0, 0.0, 0.0, 1.0]),
        (USER_A, "doc-a", [0.0, 0.0, 0.0, 1.0]),
        (USER_B, "doc-b", [0.0, 0.0, 0.0, 1.0]),
    ]
    assert index_models(corpus) == [OLD_MODEL, NEW_MODEL]
    models = corpus.connection.execute(
        "SELECT DISTINCT json_extract(metadata, '$.embedding_model') FROM chunks WHERE parent_chunk_id IS NOT NULL"
    ).fetchall()
    assert models == [(NEW_MODEL,)]


async def test_repeated_texts_are_sent_once_with_their_headings(old_settings: Settings, corpus: GraphCorpus) -> None:
    fake = FakeEmbeddings()

    await reembed(target_settings(old_settings, NEW_MODEL), confirmed=True, http_client=fake.client())

    assert [body["model"] for body in fake.bodies] == [NEW_MODEL, NEW_MODEL]
    sent = [text for body in fake.bodies for text in body["input"]]
    assert len(sent) == 3
    assert sent[0].endswith("\n\nalpha") and "Guide" in sent[0] and "Start" in sent[0]
    assert sent[1:] == ["beta", "shared"]


async def test_the_api_starts_only_with_the_new_model_afterwards(old_settings: Settings, corpus: GraphCorpus) -> None:
    settings = target_settings(old_settings, NEW_MODEL)
    await reembed(settings, confirmed=True, http_client=FakeEmbeddings().client())

    await check_index(settings)
    with pytest.raises(StartupCheckError):
        await check_index(old_settings)


async def test_nothing_is_sent_or_changed_without_confirmation(
    old_settings: Settings, corpus: GraphCorpus, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeEmbeddings()

    assert not await reembed(target_settings(old_settings, NEW_MODEL), confirmed=False, http_client=fake.client())

    assert fake.bodies == []
    assert "2 embedding request(s)" in capsys.readouterr().out
    assert_unchanged(corpus)


async def test_fetch_only_saves_vectors_that_the_switch_reuses(old_settings: Settings, corpus: GraphCorpus) -> None:
    settings = target_settings(old_settings, NEW_MODEL)
    await reembed(settings, confirmed=True, fetch_only=True, http_client=FakeEmbeddings().client())
    assert_unchanged(corpus)

    second = FakeEmbeddings()
    await reembed(settings, confirmed=True, http_client=second.client())

    assert second.bodies == []
    assert index_models(corpus) == [OLD_MODEL, NEW_MODEL]


@pytest.mark.parametrize("fake", [FakeEmbeddings(status=404), FakeEmbeddings(vector=[1.0, 2.0])])
async def test_a_failed_request_or_short_vector_changes_nothing(
    old_settings: Settings, corpus: GraphCorpus, fake: FakeEmbeddings
) -> None:
    with pytest.raises(LLMError):
        await reembed(target_settings(old_settings, NEW_MODEL), confirmed=True, http_client=fake.client())

    assert_unchanged(corpus)


async def test_a_failure_during_the_switch_rolls_everything_back(old_settings: Settings, corpus: GraphCorpus) -> None:
    corpus.connection.execute(
        "CREATE TRIGGER refuse_index BEFORE INSERT ON embedding_indexes BEGIN SELECT RAISE(ABORT, 'refused'); END"
    )
    corpus.connection.commit()

    with pytest.raises(Exception, match="refused"):
        await reembed(target_settings(old_settings, NEW_MODEL), confirmed=True, http_client=FakeEmbeddings().client())

    assert_unchanged(corpus)


async def test_waiting_ingestion_jobs_stop_the_switch(old_settings: Settings, corpus: GraphCorpus) -> None:
    corpus.connection.execute(
        "INSERT INTO jobs (id, document_id, status, attempts, created_at, updated_at) "
        "VALUES ('job', 'doc-a', 'queued', 0, '2026-01-01', '2026-01-01')"
    )
    corpus.connection.commit()

    with pytest.raises(ReembedRefused):
        await reembed(target_settings(old_settings, NEW_MODEL), confirmed=True, http_client=FakeEmbeddings().client())

    assert_unchanged(corpus)


async def test_paid_models_are_refused(old_settings: Settings, corpus: GraphCorpus) -> None:
    fake = FakeEmbeddings()

    with pytest.raises(ReembedRefused):
        await reembed(target_settings(old_settings, "test/new-embedding"), confirmed=True, http_client=fake.client())

    assert fake.bodies == []
    assert_unchanged(corpus)


async def test_the_current_model_is_refused(old_settings: Settings, corpus: GraphCorpus) -> None:
    with pytest.raises(ReembedRefused):
        await reembed(target_settings(old_settings, OLD_MODEL), confirmed=True, http_client=FakeEmbeddings().client())


async def test_a_local_model_with_another_size_rebuilds_the_table_without_requests(
    old_settings: Settings, corpus: GraphCorpus, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_model = install_fake_fastembed(monkeypatch)
    openrouter = FakeEmbeddings()
    settings = target_settings(
        old_settings,
        LOCAL_MODEL,
        embedding_provider="local",
        embedding_dim=3,
        embedding_document_prefix="search_document:",
        openrouter_api_key="",
    )

    assert await reembed(settings, confirmed=True, http_client=openrouter.client())

    assert openrouter.bodies == []
    assert "use no quota" in capsys.readouterr().out
    assert [len(vector) for _, _, vector in stored_vectors(corpus)] == [3] * 4
    assert all(text.startswith("search_document: ") for text in fake_model.seen)
    await check_index(settings)


async def test_a_failed_size_change_keeps_the_old_table(
    old_settings: Settings, corpus: GraphCorpus, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_fastembed(monkeypatch)
    corpus.connection.execute(
        "CREATE TRIGGER refuse_index BEFORE INSERT ON embedding_indexes BEGIN SELECT RAISE(ABORT, 'refused'); END"
    )
    corpus.connection.commit()
    settings = target_settings(old_settings, LOCAL_MODEL, embedding_provider="local", embedding_dim=3)

    with pytest.raises(Exception, match="refused"):
        await reembed(settings, confirmed=True)

    assert_unchanged(corpus)
