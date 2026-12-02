"""Health check endpoint verifying live database connectivity and configuration."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from backend.app.api.deps import get_app_settings, get_repo
from backend.app.config import Settings
from backend.app.domain.models import HealthResponse, WhatsAppMode
from backend.app.repositories.base import DatabaseRepository

router = APIRouter(prefix="/api/v1", tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def get_health(
    settings: Annotated[Settings, Depends(get_app_settings)],
    repo: Annotated[DatabaseRepository, Depends(get_repo)],
) -> HealthResponse | JSONResponse:
    """Return service liveness, DB readiness, WhatsApp mode, and policy threshold."""
    db_ok = await repo.ping()
    payload = HealthResponse(
        status="ok" if db_ok else "degraded",
        db="connected" if db_ok else "unavailable",
        whatsapp_mode=WhatsAppMode(settings.whatsapp_mode),
        max_auto_discount_pct=settings.max_auto_discount_pct,
        app_env=settings.app_env,
    )
    if not db_ok:
        return JSONResponse(status_code=503, content=payload.model_dump())
    return payload
