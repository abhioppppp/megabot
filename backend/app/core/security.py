from datetime import timedelta

import jwt

from app.core.config import Settings
from app.models.base import utc_now

JWT_ALGORITHM = "HS256"


class InvalidTokenError(Exception):
    pass


def create_access_token(user_id: str, settings: Settings) -> str:
    issued_at = utc_now()
    claims = {
        "sub": user_id,
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=JWT_ALGORITHM)


def read_user_id_from_token(token: str, settings: Settings) -> str:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat"]},
        )
    except jwt.PyJWTError as error:
        raise InvalidTokenError(str(error)) from error
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        raise InvalidTokenError("Token has no subject")
    return subject
