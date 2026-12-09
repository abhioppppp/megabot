from fastapi import APIRouter

from app.api.dependencies import CurrentUser, LLMServicesDependency, SettingsDependency
from app.schemas.settings_flags import FeatureFlagsResponse
from app.schemas.settings_models import ModelsResponse
from app.services.feature_flags import feature_flags
from app.services.model_status import models_overview

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/flags", response_model=FeatureFlagsResponse)
async def read_feature_flags(_user: CurrentUser, settings: SettingsDependency) -> FeatureFlagsResponse:
    return FeatureFlagsResponse(flags=feature_flags(settings))


@router.get("/models", response_model=ModelsResponse)
async def read_models(
    _user: CurrentUser, settings: SettingsDependency, llm: LLMServicesDependency
) -> ModelsResponse:
    return models_overview(settings, llm.breakers)
