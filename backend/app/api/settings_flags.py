from fastapi import APIRouter

from app.api.dependencies import CurrentUser, SettingsDependency
from app.schemas.settings_flags import FeatureFlagsResponse
from app.services.feature_flags import feature_flags

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/flags", response_model=FeatureFlagsResponse)
async def read_feature_flags(_user: CurrentUser, settings: SettingsDependency) -> FeatureFlagsResponse:
    return FeatureFlagsResponse(flags=feature_flags(settings))
