from fastapi import APIRouter, Request

from app.db.health import check_database, check_fts5, check_vector_extension
from app.schemas.health import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def read_health(request: Request) -> HealthResponse:
    engine = request.app.state.engine
    return HealthResponse(
        api="ok",
        db=await check_database(engine),
        vector=await check_vector_extension(engine),
        fts5=await check_fts5(engine),
    )
