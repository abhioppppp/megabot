import asyncio
import sys

from sqlalchemy import select

from app.core.config import Settings
from app.core.security import create_access_token
from app.db.migrations import upgrade_database
from app.db.session import build_engine, build_session_factory
from app.models import User
from app.schemas.auth import TokenResponse
from app.services.auth import to_user_response

E2E_EMAIL = "e2e@example.com"
E2E_DISPLAY_NAME = "E2E Tester"


class E2EModeRequired(RuntimeError):
    pass


async def ensure_e2e_user(settings: Settings) -> TokenResponse:
    engine = build_engine(settings.app_db_path)
    try:
        async with build_session_factory(engine)() as session:
            user = await session.scalar(select(User).where(User.email == E2E_EMAIL))
            if user is None:
                user = User(email=E2E_EMAIL, display_name=E2E_DISPLAY_NAME)
                session.add(user)
                await session.commit()
            return TokenResponse(
                access_token=create_access_token(user.id, settings),
                user=to_user_response(user),
            )
    finally:
        await engine.dispose()


def issue_e2e_token(settings: Settings) -> TokenResponse:
    if not settings.e2e_fake_llm:
        raise E2EModeRequired(
            "Set E2E_FAKE_LLM=true and a separate DATA_DIR before issuing a test token"
        )
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    upgrade_database(settings)
    return asyncio.run(ensure_e2e_user(settings))


def main() -> None:
    try:
        session = issue_e2e_token(Settings())
    except E2EModeRequired as error:
        sys.stderr.write(f"{error}\n")
        raise SystemExit(2) from error
    sys.stdout.write(session.model_dump_json())


if __name__ == "__main__":
    main()
