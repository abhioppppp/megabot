import asyncio
import time
from dataclasses import dataclass

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.llm.attempts import FallbackRunner
from app.llm.circuit_breaker import CircuitBreakerRegistry
from app.llm.decisions import DecisionClient
from app.llm.embeddings import EmbeddingClient
from app.llm.gateway import LLMGateway
from app.llm.http_client import build_openrouter_client
from app.llm.local_embeddings import LocalEmbeddingModel
from app.llm.quota import (
    QuotaController,
    UtcClock,
    build_quota_controller,
    current_utc_time,
)
from app.llm.types import MonotonicClock, SleepFunction


@dataclass(frozen=True)
class LLMServices:
    http_client: httpx.AsyncClient
    quota: QuotaController
    breakers: CircuitBreakerRegistry
    gateway: LLMGateway
    embeddings: EmbeddingClient
    query_embeddings: EmbeddingClient
    decisions: DecisionClient

    async def close(self) -> None:
        await self.http_client.aclose()


def build_llm_services(
    settings: Settings,
    engine: AsyncEngine,
    session_factory: async_sessionmaker[AsyncSession],
    http_client: httpx.AsyncClient | None = None,
    clock: MonotonicClock = time.monotonic,
    sleep: SleepFunction = asyncio.sleep,
    utc_clock: UtcClock = current_utc_time,
) -> LLMServices:
    client = http_client or build_openrouter_client(settings)
    quota = build_quota_controller(
        engine,
        daily_limit=settings.daily_limit,
        requests_per_minute=settings.requests_per_minute,
        max_wait_seconds=settings.quota_max_wait_seconds,
        clock=clock,
        sleep=sleep,
        utc_clock=utc_clock,
    )
    breakers = CircuitBreakerRegistry(
        settings.circuit_failure_threshold, settings.circuit_reset_seconds, clock
    )
    runner = FallbackRunner(
        quota,
        breakers,
        attempts_per_model=settings.llm_attempts_per_model,
        max_attempts_per_call=settings.llm_max_attempts_per_call,
        max_backoff_seconds=settings.llm_max_backoff_seconds,
        sleep=sleep,
    )
    local_model = LocalEmbeddingModel(settings) if settings.embedding_provider == "local" else None

    def embedding_client(prefix: str) -> EmbeddingClient:
        return EmbeddingClient(settings, client, runner, session_factory, local_model=local_model, prefix=prefix)

    return LLMServices(
        http_client=client,
        quota=quota,
        breakers=breakers,
        gateway=LLMGateway(settings, client, runner, breakers),
        embeddings=embedding_client(settings.embedding_document_prefix),
        query_embeddings=embedding_client(settings.embedding_query_prefix),
        decisions=DecisionClient(settings, client, quota, breakers, sleep=sleep),
    )
