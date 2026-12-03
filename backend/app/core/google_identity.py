import asyncio
from typing import Any

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from pydantic import BaseModel


class GoogleIdentity(BaseModel):
    sub: str
    email: str
    email_verified: bool
    name: str | None = None
    picture: str | None = None


class InvalidGoogleCredentialError(Exception):
    pass


def verify_google_credential_sync(credential: str, client_id: str) -> GoogleIdentity:
    try:
        claims: dict[str, Any] = id_token.verify_oauth2_token(
            credential, google_requests.Request(), client_id
        )
    except ValueError as error:
        raise InvalidGoogleCredentialError(str(error)) from error
    return GoogleIdentity(
        sub=str(claims["sub"]),
        email=str(claims.get("email", "")),
        email_verified=bool(claims.get("email_verified", False)),
        name=claims.get("name"),
        picture=claims.get("picture"),
    )


async def verify_google_credential(credential: str, client_id: str) -> GoogleIdentity:
    return await asyncio.to_thread(verify_google_credential_sync, credential, client_id)
