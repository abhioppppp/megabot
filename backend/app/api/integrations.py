from fastapi import APIRouter

from app.api.dependencies import CurrentUser, ToolServicesDependency
from app.schemas.integrations import IntegrationsResponse

router = APIRouter(tags=["integrations"])


@router.get("/integrations", response_model=IntegrationsResponse)
async def read_integrations(_user: CurrentUser, services: ToolServicesDependency) -> IntegrationsResponse:
    return IntegrationsResponse(tools=services.registry.names(), integrations=list(services.integrations))
