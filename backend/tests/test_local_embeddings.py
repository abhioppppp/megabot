from pathlib import Path

import pytest
import respx

from app.core.config import Settings
from app.db.startup_checks import StartupCheckError, ensure_embedding_model
from app.llm.errors import LLMConfigurationError
from tests.conftest import build_test_settings
from tests.llm_fakes import EMBEDDINGS_URL, llm_environment
from tests.local_embedding_fakes import LOCAL_MODEL, install_fake_fastembed


def local_settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "embedding_provider": "local",
        "embedding_model": LOCAL_MODEL,
        "embedding_dim": 4,
        "embedding_document_prefix": "search_document:",
        "embedding_query_prefix": "search_query:",
        "openrouter_api_key": "",
        **overrides,
    }
    return build_test_settings(tmp_path / "data", **values)


async def test_local_embeddings_send_nothing_and_use_no_quota(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_fake_fastembed(monkeypatch)
    async with llm_environment(local_settings(tmp_path)) as env:
        with respx.mock(assert_all_called=False) as router:
            route = router.post(EMBEDDINGS_URL)
            result = await env.services.embeddings.embed_texts(["alpha", "beta"])

        assert route.call_count == 0
        assert (await env.services.quota.status()).used == 0
        assert result.requests == 0
        assert [len(vector) for vector in result.vectors] == [4, 4]


async def test_documents_and_questions_get_their_own_prefix_and_cache_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = install_fake_fastembed(monkeypatch)
    async with llm_environment(local_settings(tmp_path)) as env:
        await env.services.embeddings.embed_texts(["same text"])
        first = await env.services.query_embeddings.embed_texts(["same text"])
        second = await env.services.query_embeddings.embed_texts(["same text"])

    assert fake.seen == ["search_document: same text", "search_query: same text"]
    assert (first.cache_hits, second.cache_hits) == (0, 1)


async def test_the_model_is_loaded_once_and_from_disk_when_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = install_fake_fastembed(monkeypatch)
    async with llm_environment(local_settings(tmp_path)) as env:
        await env.services.embeddings.embed_texts(["one"])
        await env.services.query_embeddings.embed_texts(["two"])

    assert fake.loads == [True]


async def test_a_missing_model_that_cannot_be_downloaded_is_explained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = install_fake_fastembed(monkeypatch)
    fake.downloaded = False
    fake.online = False
    async with llm_environment(local_settings(tmp_path)) as env:
        with pytest.raises(LLMConfigurationError, match="could not be downloaded"):
            await env.services.embeddings.embed_texts(["one"])


@pytest.mark.parametrize("overrides", [{"embedding_model": "test/unknown"}, {"embedding_dim": 5}])
def test_startup_refuses_an_unknown_local_model_or_a_size_it_cannot_make(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, overrides: dict[str, object]
) -> None:
    install_fake_fastembed(monkeypatch)
    ensure_embedding_model(local_settings(tmp_path))

    with pytest.raises(StartupCheckError):
        ensure_embedding_model(local_settings(tmp_path, **overrides))
