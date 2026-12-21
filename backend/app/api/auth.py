from fastapi import APIRouter

from app.api.dependencies import (
    CurrentUser,
    LoginRateLimit,
    SessionDependency,
    SettingsDependency,
    unauthorized,
)
from app.core import google_identity
from app.core.config import Settings
from app.core.security import create_access_token
from app.models import User
from app.schemas.auth import GoogleLoginRequest, TokenResponse, UserResponse
from app.services.auth import (
    UnverifiedGoogleEmailError,
    sign_in_with_google,
    to_user_response,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def issue_token(user: User, settings: Settings) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user.id, settings),
        user=to_user_response(user),
    )


@router.post("/google", response_model=TokenResponse, dependencies=[LoginRateLimit])
async def login_with_google(
    body: GoogleLoginRequest, session: SessionDependency, settings: SettingsDependency
) -> TokenResponse:
    try:
        identity = await google_identity.verify_google_credential(
            body.credential, settings.google_client_id
        )
    except google_identity.InvalidGoogleCredentialError as error:
        raise unauthorized("Invalid Google credential") from error
    try:
        user = await sign_in_with_google(session, identity)
    except UnverifiedGoogleEmailError as error:
        raise unauthorized("Google account email is not verified") from error
    return issue_token(user, settings)


@router.get("/me", response_model=UserResponse)
async def read_current_user(user: CurrentUser) -> UserResponse:
    return to_user_response(user)
