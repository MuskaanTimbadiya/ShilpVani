"""Verified inbound Twilio WhatsApp delivery status webhook endpoint."""

import logging
from typing import Annotated
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, Header, Query, Request
from twilio.request_validator import RequestValidator

from backend.app.api.deps import get_app_settings, get_repo
from backend.app.config import Settings
from backend.app.domain.models import DomainError, ReceiptStatus, utc_now_iso
from backend.app.repositories.base import DatabaseRepository

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/webhooks/twilio", tags=["webhooks"])

TWILIO_STATUS_MAP: dict[str, ReceiptStatus] = {
    "queued": ReceiptStatus.DISPATCHING,
    "sending": ReceiptStatus.DISPATCHING,
    "accepted": ReceiptStatus.DISPATCHING,
    "sent": ReceiptStatus.SENT,
    "delivered": ReceiptStatus.SENT,
    "read": ReceiptStatus.SENT,
    "failed": ReceiptStatus.DELIVERY_FAILED,
    "undelivered": ReceiptStatus.DELIVERY_FAILED,
    "canceled": ReceiptStatus.DELIVERY_FAILED,
}


def _reconstruct_canonical_url(request: Request) -> str:
    """Reconstruct public request URL accounting for Cloud Run TLS proxy headers."""
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("host")
        or request.url.netloc
    )
    path = request.url.path
    query = f"?{request.url.query}" if request.url.query else ""
    return f"{proto}://{host}{path}{query}"


@router.post("/status")
async def twilio_whatsapp_status_callback(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    repo: Annotated[DatabaseRepository, Depends(get_repo)],
    order_id: str | None = Query(default=None, max_length=60),
    x_twilio_signature: str | None = Header(default=None, alias="X-Twilio-Signature"),
) -> dict[str, str]:
    """Verify X-Twilio-Signature and idempotently update order WhatsApp receipt status."""
    if not settings.twilio_webhook_auth_enabled:
        raise DomainError(
            status_code=403,
            error_code="WEBHOOK_DISABLED",
            message="Twilio status webhook is disabled.",
        )
    auth_token = settings.twilio_auth_token.strip()
    if not auth_token:
        raise DomainError(
            status_code=403,
            error_code="WEBHOOK_NOT_CONFIGURED",
            message="Twilio webhook verification token is not configured.",
        )
    if not x_twilio_signature:
        raise DomainError(
            status_code=403,
            error_code="INVALID_TWILIO_SIGNATURE",
            message="Missing X-Twilio-Signature header.",
        )

    raw_body = (await request.body()).decode("utf-8")
    params = dict(parse_qsl(raw_body, keep_blank_values=True))
    canonical_url = _reconstruct_canonical_url(request)

    validator = RequestValidator(auth_token)
    if not validator.validate(canonical_url, params, x_twilio_signature):
        raise DomainError(
            status_code=403,
            error_code="INVALID_TWILIO_SIGNATURE",
            message="Invalid Twilio request signature.",
        )

    target_order_id = (order_id or params.get("order_id") or "").strip()
    if not target_order_id:
        raise DomainError(
            status_code=422,
            error_code="MISSING_ORDER_ID",
            message="order_id is required on Twilio status callback.",
        )

    raw_status = params.get("MessageStatus", "").strip().lower()
    mapped_status = TWILIO_STATUS_MAP.get(raw_status)
    if mapped_status is None:
        raise DomainError(
            status_code=422,
            error_code="UNSUPPORTED_MESSAGE_STATUS",
            message=f"Unsupported Twilio MessageStatus: {raw_status or 'empty'}",
        )

    order = await repo.get_order(target_order_id)
    if order is None:
        raise DomainError(
            status_code=404,
            error_code="ORDER_NOT_FOUND",
            message=f"Order {target_order_id} was not found.",
        )

    # Idempotent progression: never regress a completed SENT/MOCK_SENT order back to DISPATCHING.
    if order.receipt_status in (ReceiptStatus.SENT, ReceiptStatus.MOCK_SENT) and (
        mapped_status == ReceiptStatus.DISPATCHING
    ):
        return {"status": "ignored", "receipt_status": order.receipt_status.value}

    if order.receipt_status == mapped_status:
        return {"status": "unchanged", "receipt_status": order.receipt_status.value}

    updated = await repo.update_order_receipt_status(
        order_id=target_order_id,
        receipt_status=mapped_status,
        updated_at=utc_now_iso(),
    )
    logger.info(
        "Twilio webhook updated order=%s sid=%s receipt_status=%s",
        target_order_id,
        params.get("MessageSid", "unknown"),
        updated.receipt_status.value,
    )
    return {"status": "updated", "receipt_status": updated.receipt_status.value}
