"""Privacy & DPDP Act 2023 compliance endpoints (data deletion requests)."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, status

from backend.app.api.deps import enforce_public_rate_limit, get_repo
from backend.app.domain.models import (
    DataDeletionRequest,
    DataDeletionResponse,
    DataDeletionStatus,
    sanitize_payload,
)
from backend.app.repositories.base import DatabaseRepository

router = APIRouter(prefix="/api/v1/privacy", tags=["privacy"])


@router.post(
    "/deletion-request",
    response_model=DataDeletionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_public_rate_limit)],
)
async def submit_data_deletion_request(
    payload: DataDeletionRequest,
    repo: Annotated[DatabaseRepository, Depends(get_repo)],
) -> DataDeletionResponse:
    """Record a verifiable personal data erasure request under India's DPDP Act, 2023."""
    clean = sanitize_payload(payload.model_dump())
    request_id = f"DEL-{uuid4().hex[:8].upper()}"
    recorded_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")

    await repo.record_data_deletion_request(
        request_id=request_id,
        requester_name=clean["requester_name"],
        contact=clean["contact"],
        order_id=clean.get("order_id"),
        reason=clean.get("reason"),
        consent_confirmed=bool(clean["consent_confirmed"]),
        recorded_at=recorded_at,
    )

    return DataDeletionResponse(
        request_id=request_id,
        status=DataDeletionStatus.RECEIVED,
        sla_days=15,
        recorded_at=recorded_at,
        message=(
            "Your data deletion request has been logged for verification and will be "
            "processed within 15 days under India's DPDP Act, 2023."
        ),
    )
