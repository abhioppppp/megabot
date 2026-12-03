from fastapi import APIRouter

from app.api.dependencies import CurrentUser, LLMServicesDependency
from app.schemas.quota import QuotaResponse

router = APIRouter(tags=["quota"])


@router.get("/quota", response_model=QuotaResponse)
async def read_quota(_user: CurrentUser, services: LLMServicesDependency) -> QuotaResponse:
    status = await services.quota.status()
    return QuotaResponse(
        used=status.used,
        limit=status.limit,
        remaining=status.remaining,
        resets_at=status.resets_at,
    )
