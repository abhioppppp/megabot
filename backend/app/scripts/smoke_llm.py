import argparse
import asyncio
import sys

from pydantic import BaseModel

from app.core.config import get_settings
from app.db.session import build_engine, build_session_factory
from app.llm.services import LLMServices, build_llm_services
from app.llm.types import LLMResult

SMOKE_TEXTS: tuple[str, ...] = (
    "SQLite stores a whole database in one file.",
    "Vector search finds passages with similar meaning.",
    "A circuit breaker stops calling a failing service for a while.",
)


class CapitalAnswer(BaseModel):
    country: str
    capital: str


def describe_call(label: str, result: LLMResult) -> str:
    tokens = f"{result.prompt_tokens}/{result.completion_tokens}"
    return (
        f"{label:<11} model={result.model}  latency={result.latency_ms}ms  "
        f"attempts={result.attempts}  tokens(in/out)={tokens}"
    )


async def print_remaining(services: LLMServices) -> None:
    status = await services.quota.status()
    print(f"Quota: {status.remaining}/{status.limit} remaining, resets {status.resets_at.isoformat()}")


async def run_smoke_test() -> None:
    settings = get_settings()
    engine = build_engine(settings.app_db_path)
    services = build_llm_services(settings, engine, build_session_factory(engine))
    try:
        await print_remaining(services)
        chat = await services.gateway.chat(
            [{"role": "user", "content": "In one short sentence, what is SQLite?"}], "answer"
        )
        print(describe_call("chat", chat))
        print(f"            reply: {chat.text.strip()[:200]}")
        structured = await services.gateway.generate_structured(
            CapitalAnswer,
            [{"role": "user", "content": "Which country is Paris the capital of?"}],
            "router",
        )
        for index, call in enumerate(structured.calls):
            print(describe_call("structured" if index == 0 else "repair", call))
        print(f"            value: {structured.value.model_dump()}")
        embedding = await services.embeddings.embed_texts(SMOKE_TEXTS)
        print(
            f"{'embeddings':<11} model={embedding.model}  latency={embedding.latency_ms}ms  "
            f"requests={embedding.requests}  cache_hits={embedding.cache_hits}  "
            f"dimensions={len(embedding.vectors[0])}"
        )
        await print_remaining(services)
    finally:
        await services.close()
        await engine.dispose()


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Send one chat, one structured call and one embedding batch to OpenRouter."
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm that this may use about 3 to 4 requests of the daily quota.",
    )
    return parser.parse_args()


def main() -> None:
    if not parse_arguments().yes:
        print("This sends real requests and uses about 3 to 4 of the daily OpenRouter quota.")
        print("Run again with --yes to continue.")
        sys.exit(1)
    asyncio.run(run_smoke_test())


if __name__ == "__main__":
    main()
