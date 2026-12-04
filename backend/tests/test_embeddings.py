import math
from pathlib import Path

import pytest
import respx

from app.llm.embeddings import truncate_and_normalize
from app.llm.errors import AllModelsFailed, EmbeddingDimensionError
from tests.conftest import build_test_settings
from tests.llm_fakes import (
    EMBEDDINGS_URL,
    embedding_reply,
    error_reply,
    llm_environment,
    request_body,
)

EMBEDDING_DIM = 4


def vector_for(text: str) -> list[float]:
    seed = sum(ord(character) for character in text)
    return [float((seed * (position + 3)) % 17 + 1) for position in range(8)]


def reply_with_vectors(request: object) -> object:
    texts = request_body(request)["input"]
    return embedding_reply([vector_for(text) for text in texts])


def length(vector: list[float]) -> float:
    return math.sqrt(sum(value * value for value in vector))


def small_index_settings(tmp_path: Path, **overrides: object):
    return build_test_settings(tmp_path / "data", embedding_dim=EMBEDDING_DIM, **overrides)


def test_truncation_and_normalization_produce_unit_vectors() -> None:
    vector = truncate_and_normalize([3.0, 4.0, 12.0, 0.0, 99.0, 99.0], 3)

    assert len(vector) == 3
    assert length(vector) == pytest.approx(1.0)
    assert vector == pytest.approx([3 / 13, 4 / 13, 12 / 13])


def test_too_short_vectors_are_rejected() -> None:
    with pytest.raises(EmbeddingDimensionError):
        truncate_and_normalize([1.0, 2.0], 3)


async def test_embeddings_are_truncated_normalized_and_in_order(tmp_path: Path) -> None:
    async with llm_environment(small_index_settings(tmp_path)) as env:
        texts = ["alpha", "beta", "gamma"]
        with respx.mock:
            respx.post(EMBEDDINGS_URL).mock(
                side_effect=lambda request: embedding_reply(
                    [vector_for(text) for text in request_body(request)["input"]], shuffle=True
                )
            )

            result = await env.services.embeddings.embed_texts(texts)

        assert len(result.vectors) == 3
        for text, vector in zip(texts, result.vectors, strict=True):
            assert len(vector) == EMBEDDING_DIM
            assert length(vector) == pytest.approx(1.0, abs=1e-6)
            assert vector == pytest.approx(truncate_and_normalize(vector_for(text), EMBEDDING_DIM), abs=1e-6)


async def test_repeat_call_is_served_from_cache_with_zero_requests(tmp_path: Path) -> None:
    async with llm_environment(small_index_settings(tmp_path)) as env:
        texts = ["first passage", "second passage"]
        with respx.mock:
            route = respx.post(EMBEDDINGS_URL).mock(side_effect=reply_with_vectors)

            first = await env.services.embeddings.embed_texts(texts)
            requests_after_first = route.call_count
            quota_after_first = (await env.services.quota.status()).used
            second = await env.services.embeddings.embed_texts(texts)

        assert requests_after_first == 1
        assert route.call_count == 1
        assert (await env.services.quota.status()).used == quota_after_first == 1
        assert second.requests == 0
        assert second.cache_hits == 2
        assert second.vectors == first.vectors


async def test_only_cache_misses_are_sent(tmp_path: Path) -> None:
    async with llm_environment(small_index_settings(tmp_path)) as env:
        with respx.mock:
            route = respx.post(EMBEDDINGS_URL).mock(side_effect=reply_with_vectors)

            await env.services.embeddings.embed_texts(["known"])
            result = await env.services.embeddings.embed_texts(["known", "new one", "new one"])

        assert route.call_count == 2
        assert request_body(route.calls[1].request)["input"] == ["new one"]
        assert result.cache_hits == 1
        assert len(result.vectors) == 3
        assert result.vectors[1] == result.vectors[2]


async def test_misses_are_sent_in_batches_each_counted_by_quota(tmp_path: Path) -> None:
    async with llm_environment(small_index_settings(tmp_path, embed_batch_size=2)) as env:
        texts = [f"text {number}" for number in range(5)]
        with respx.mock:
            route = respx.post(EMBEDDINGS_URL).mock(side_effect=reply_with_vectors)

            result = await env.services.embeddings.embed_texts(texts)

        assert route.call_count == 3
        assert [len(request_body(call.request)["input"]) for call in route.calls] == [2, 2, 1]
        assert result.requests == 3
        assert (await env.services.quota.status()).used == 3


async def test_embedding_uses_the_configured_model(tmp_path: Path) -> None:
    async with llm_environment(small_index_settings(tmp_path)) as env:
        with respx.mock:
            route = respx.post(EMBEDDINGS_URL).mock(side_effect=reply_with_vectors)

            await env.services.embeddings.embed_texts(["anything"])

        assert request_body(route.calls[0].request)["model"] == env.settings.embedding_model


async def test_empty_input_makes_no_request(tmp_path: Path) -> None:
    async with llm_environment(small_index_settings(tmp_path)) as env:
        with respx.mock:
            route = respx.post(EMBEDDINGS_URL).mock(side_effect=reply_with_vectors)

            result = await env.services.embeddings.embed_texts([])

        assert result.vectors == []
        assert route.call_count == 0


async def test_content_screening_rejection_is_marked_as_rejected_input(tmp_path: Path) -> None:
    async with llm_environment(small_index_settings(tmp_path)) as env:
        with respx.mock:
            route = respx.post(EMBEDDINGS_URL).mock(
                return_value=error_reply(422, "input rejected by content safety screening")
            )

            with pytest.raises(AllModelsFailed) as raised:
                await env.services.embeddings.embed_texts(["Date of Birth: 01/01/2000"])

        assert raised.value.input_rejected
        assert route.call_count == 1
        assert env.services.breakers.for_model(env.settings.embedding_model).allows_request()


async def test_server_errors_are_not_marked_as_rejected_input(tmp_path: Path) -> None:
    async with llm_environment(small_index_settings(tmp_path, llm_attempts_per_model=1)) as env:
        with respx.mock:
            respx.post(EMBEDDINGS_URL).mock(return_value=error_reply(503))

            with pytest.raises(AllModelsFailed) as raised:
                await env.services.embeddings.embed_texts(["hello"])

        assert not raised.value.input_rejected
