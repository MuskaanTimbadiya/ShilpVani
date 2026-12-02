"""Inventory hydration and filtering endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from backend.app.api.deps import (
    enforce_read_rate_limit,
    get_repo,
    require_authenticated_session,
)
from backend.app.domain.models import InventoryListResponse, SlabStatus
from backend.app.repositories.base import DatabaseRepository
from backend.app.services.session_manager import SessionPolicyState

router = APIRouter(prefix="/api/v1", tags=["inventory"])


@router.get("/inventory", response_model=InventoryListResponse)
async def list_inventory(
    _session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    _rate_limit: Annotated[None, Depends(enforce_read_rate_limit)],
    repo: Annotated[DatabaseRepository, Depends(get_repo)],
    status: SlabStatus | None = None,
    marble_type: str | None = Query(default=None, max_length=60),
    min_height: float | None = Query(default=None, gt=0),
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> InventoryListResponse:
    """Hydrate Marble Slab Inventory table with optional grade, height, and status filters."""
    items, total = await repo.list_inventory(
        status=status,
        marble_type=marble_type,
        min_height=min_height,
        q=q,
        limit=limit,
        offset=offset,
    )
    return InventoryListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )
