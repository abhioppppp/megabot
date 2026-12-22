import asyncio
import sys

from app.core.config import Settings, get_settings
from app.db.migrations import current_revision, head_revision
from app.db.session import build_engine, build_session_factory
from app.ingestion.entities import BackfillResult, queue_entity_backfill
from app.ingestion.entity_extraction import entities_version
from app.services.entity_terms import EntityTermsError, load_entity_terms


class BackfillRefused(RuntimeError):
    pass


async def queue_backfill(settings: Settings) -> BackfillResult:
    if not settings.graph_enabled:
        raise BackfillRefused("GRAPH_ENABLED is false. Set GRAPH_ENABLED=true in .env first.")
    try:
        terms = load_entity_terms(settings.graph_entity_terms_file)
    except EntityTermsError as error:
        raise BackfillRefused(str(error)) from error
    engine = build_engine(settings.app_db_path)
    try:
        if await current_revision(engine) != head_revision(settings):
            raise BackfillRefused("The database schema is not current. Run 'npm run db:upgrade' from the repo root.")
        return await queue_entity_backfill(build_session_factory(engine), entities_version(terms))
    finally:
        await engine.dispose()


def describe(result: BackfillResult) -> str:
    return (
        f"Queued {result.queued} entity jobs. {result.already_queued} documents already had one waiting, "
        f"{result.up_to_date} were up to date. The API's ingestion worker runs the queued jobs."
    )


def main() -> int:
    try:
        result = asyncio.run(queue_backfill(get_settings()))
    except BackfillRefused as refusal:
        print(f"Backfill refused: {refusal}")
        return 1
    print(describe(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
