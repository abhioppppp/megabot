from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.google_identity import GoogleIdentity
from app.models import User
from app.schemas.auth import UserResponse, normalize_email


class UnverifiedGoogleEmailError(Exception):
    pass


def to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        created_at=user.created_at,
    )


async def find_user_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == normalize_email(email)))


async def find_user_by_google_sub(session: AsyncSession, google_sub: str) -> User | None:
    return await session.scalar(select(User).where(User.google_sub == google_sub))


async def find_user_by_id(session: AsyncSession, user_id: str) -> User | None:
    return await session.get(User, user_id)


def fill_missing_profile(user: User, identity: GoogleIdentity) -> None:
    if user.display_name is None:
        user.display_name = identity.name
    if user.avatar_url is None:
        user.avatar_url = identity.picture


async def sign_in_with_google(session: AsyncSession, identity: GoogleIdentity) -> User:
    if not identity.email_verified or not identity.email:
        raise UnverifiedGoogleEmailError()
    user = await find_user_by_google_sub(session, identity.sub)
    if user is None:
        user = await find_user_by_email(session, identity.email)
        if user is not None:
            user.google_sub = identity.sub
    if user is None:
        user = User(email=normalize_email(identity.email), google_sub=identity.sub)
        session.add(user)
    fill_missing_profile(user, identity)
    await session.commit()
    return user
