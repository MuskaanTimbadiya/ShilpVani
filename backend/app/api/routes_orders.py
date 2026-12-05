"""Order board hydration, audit trail logs, and manual fallback action endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request

from backend.app.ai.tool_router import ToolRouter
from backend.app.api.deps import (
    client_rate_key,
    enforce_read_rate_limit,
    enforce_user_action_rate_limit,
    get_app_settings,
    get_policy_service,
    get_repo,
    get_session_manager,
    get_tool_router,
    get_whatsapp_service,
    require_authenticated_session,
)
from backend.app.config import Settings
from backend.app.domain.models import (
    ApprovalDecision,
    ApprovalRequest,
    ApprovalResponse,
    ApprovalStatus,
    CarvingStage,
    CustomerUpdateRequest,
    CustomerUpdateResponse,
    DomainError,
    OrderListResponse,
    ReceiptStatus,
    RetryReceiptResponse,
    StageLogListResponse,
    UserRole,
    utc_now_iso,
)
from backend.app.domain.policy import PolicyService
from backend.app.domain.rate_limit import RateLimitStatus
from backend.app.repositories.base import DatabaseRepository
from backend.app.services.session_manager import SessionManager, SessionPolicyState
from backend.app.services.whatsapp import WhatsAppService

router = APIRouter(prefix="/api/v1/orders", tags=["orders"])


OrderIdPath = Annotated[
    str,
    Path(min_length=6, max_length=44, pattern=r"^ORD-[A-Za-z0-9-]{2,40}$"),
]
TargetIdPath = Annotated[
    str,
    Path(min_length=6, max_length=44, pattern=r"^(?:ORD|DRF)-[A-Za-z0-9-]{2,40}$"),
]


@router.get("", response_model=OrderListResponse)
async def list_orders(
    _session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    _rate_limit: Annotated[RateLimitStatus, Depends(enforce_read_rate_limit)],
    repo: Annotated[DatabaseRepository, Depends(get_repo)],
    stage: CarvingStage | None = None,
    karigar: str | None = Query(
        default=None,
        min_length=1,
        max_length=80,
        pattern=r"^[^\x00-\x1f\x7f<>{}\[\]\\;=`]*\w[^\x00-\x1f\x7f<>{}\[\]\\;=`]*$",
    ),
    approval_status: ApprovalStatus | None = None,
    q: str | None = Query(
        default=None,
        min_length=1,
        max_length=80,
        pattern=r"^[^\x00-\x1f\x7f]*\S[^\x00-\x1f\x7f]*$",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
) -> OrderListResponse:
    """Hydrate Karigar Stage Board orders sorted by most recently updated."""
    items, total = await repo.list_orders(
        stage=stage,
        karigar=karigar,
        approval_status=approval_status,
        q=q,
        limit=limit,
        offset=offset,
    )
    return OrderListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


@router.get("/{order_id}/logs", response_model=StageLogListResponse)
async def list_order_logs(
    order_id: OrderIdPath,
    _session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    _rate_limit: Annotated[RateLimitStatus, Depends(enforce_read_rate_limit)],
    repo: Annotated[DatabaseRepository, Depends(get_repo)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
) -> StageLogListResponse:
    """Return immutable chronological carving stage logs for a specific order."""
    order = await repo.get_order(order_id)
    if order is None:
        raise DomainError(
            status_code=404,
            error_code="ORDER_NOT_FOUND",
            message=f"Order {order_id} was not found.",
        )

    items, total = await repo.list_stage_logs(order_id=order_id, limit=limit, offset=offset)
    return StageLogListResponse(
        order_id=order_id,
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


@router.post("/{target_id}/approval", response_model=ApprovalResponse)
async def submit_manual_approval(
    request: Request,
    target_id: TargetIdPath,
    body: ApprovalRequest,
    session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    _rate_limit: Annotated[RateLimitStatus, Depends(enforce_user_action_rate_limit)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    repo: Annotated[DatabaseRepository, Depends(get_repo)],
    policy: Annotated[PolicyService, Depends(get_policy_service)],
    sessions: Annotated[SessionManager, Depends(get_session_manager)],
    tool_router: Annotated[ToolRouter, Depends(get_tool_router)],
) -> ApprovalResponse:
    """Manual Shop Owner Approve/Reject fallback enforcing role, PIN, and draft ownership."""
    if session.role != UserRole.SHOP_OWNER:
        raise DomainError(
            status_code=403,
            error_code="OWNER_ROLE_REQUIRED",
            message="Only Shop Owner role context may approve or reject out-of-policy discounts.",
        )

    rate_key = f"pin:ip:{client_rate_key(request, settings)}"
    account_key = "pin:acct:SHOP_OWNER"
    now_iso = utc_now_iso()

    # 1. Enforce session ownership if target_id corresponds to an active draft.
    if session.active_draft is not None and session.active_draft.draft_id == target_id:
        updated_draft = policy.resolve_session_draft_decision(
            session=session,
            draft_id=target_id,
            decision=body.decision,
            pin=body.pin,
            quote_hash=body.quote_hash,
            rate_key=rate_key,
            account_key=account_key,
        )
        tool_router.cancel_approval_timer(session.session_id)
        return ApprovalResponse(
            target_id=target_id,
            approval_status=updated_draft.approval_status,
            resolved_at=now_iso,
            order_committed=False,
        )

    owner_session = sessions.find_session_by_draft(target_id)
    if owner_session is not None and owner_session.session_id != session.session_id:
        raise DomainError(
            status_code=403,
            error_code="RESOURCE_OWNERSHIP_DENIED",
            message="You cannot approve or reject a quote draft belonging to another session.",
        )

    if body.decision == ApprovalDecision.APPROVE:
        policy.authorize_pin_approval(
            role=session.role,
            pin=body.pin,
            rate_key=rate_key,
            account_key=account_key,
        )
    approved = body.decision == ApprovalDecision.APPROVE

    # 2. Fallback to persisted order lookup if target_id is an order_id.
    order = await repo.get_order(target_id)
    if order is None:
        raise DomainError(
            status_code=404,
            error_code="APPROVAL_TARGET_NOT_FOUND",
            message=f"No pending quote draft or order found for {target_id}.",
        )
    if order.approval_status != ApprovalStatus.PENDING_OWNER:
        raise DomainError(
            status_code=409,
            error_code="APPROVAL_NOT_PENDING",
            message=f"Order {target_id} is currently {order.approval_status.value}.",
        )

    new_status = ApprovalStatus.OWNER_APPROVED if approved else ApprovalStatus.REJECTED
    updated_order = await repo.update_order_approval(
        order_id=target_id,
        approval_status=new_status,
        updated_at=now_iso,
    )
    return ApprovalResponse(
        target_id=target_id,
        approval_status=updated_order.approval_status,
        resolved_at=now_iso,
        order_committed=True,
    )


@router.patch("/{order_id}/customer", response_model=CustomerUpdateResponse)
async def update_order_customer(
    order_id: OrderIdPath,
    body: CustomerUpdateRequest,
    session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    _rate_limit: Annotated[RateLimitStatus, Depends(enforce_user_action_rate_limit)],
    repo: Annotated[DatabaseRepository, Depends(get_repo)],
) -> CustomerUpdateResponse:
    """Correct customer name or E.164 phone number prior to receipt retry."""
    if session.role not in (UserRole.SALESPERSON, UserRole.SHOP_OWNER):
        raise DomainError(
            status_code=403,
            error_code="ROLE_FORBIDDEN",
            message="Only Showroom Salespersons or Shop Owners may edit customer contact info.",
        )

    now_iso = utc_now_iso()
    updated = await repo.update_order_customer(
        order_id=order_id,
        customer_name=body.customer_name,
        customer_phone=body.customer_phone,
        updated_at=now_iso,
    )
    return CustomerUpdateResponse(
        order_id=updated.order_id,
        customer_name=updated.customer_name,
        customer_phone=updated.customer_phone,
        updated_at=updated.updated_at,
    )


@router.post("/{order_id}/retry-receipt", response_model=RetryReceiptResponse)
async def retry_order_receipt(
    order_id: OrderIdPath,
    session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    _rate_limit: Annotated[RateLimitStatus, Depends(enforce_user_action_rate_limit)],
    repo: Annotated[DatabaseRepository, Depends(get_repo)],
    policy: Annotated[PolicyService, Depends(get_policy_service)],
    sessions: Annotated[SessionManager, Depends(get_session_manager)],
    whatsapp: Annotated[WhatsAppService, Depends(get_whatsapp_service)],
) -> RetryReceiptResponse:
    """Idempotently re-send an itemized WhatsApp receipt for a DELIVERY_FAILED order."""
    if session.role not in (UserRole.SALESPERSON, UserRole.SHOP_OWNER):
        raise DomainError(
            status_code=403,
            error_code="ROLE_FORBIDDEN",
            message="Only Showroom Salespersons or Shop Owners may dispatch WhatsApp receipts.",
        )

    retry_key = f"retry:{order_id}"
    policy.receipt_retry_limiter.check_allowed(
        retry_key,
        error_code="RECEIPT_RETRY_RATE_LIMITED",
        message="Too many WhatsApp retry attempts for this order. Please wait a minute.",
    )

    order = await repo.get_order(order_id)
    if order is None:
        raise DomainError(
            status_code=404,
            error_code="ORDER_NOT_FOUND",
            message=f"Order {order_id} was not found.",
        )

    if order.approval_status not in (
        ApprovalStatus.AUTO_APPROVED,
        ApprovalStatus.OWNER_APPROVED,
    ):
        raise DomainError(
            status_code=403,
            error_code="POLICY_APPROVAL_REQUIRED",
            message="Receipt cannot be sent until discount policy approval succeeds.",
        )

    if order.receipt_status in (ReceiptStatus.SENT, ReceiptStatus.MOCK_SENT):
        raise DomainError(
            status_code=409,
            error_code="RECEIPT_ALREADY_SENT",
            message=f"Receipt for order {order_id} has already been sent.",
        )

    acquired = await sessions.acquire_receipt_lock(order_id)
    if not acquired:
        raise DomainError(
            status_code=409,
            error_code="RECEIPT_DISPATCH_IN_PROGRESS",
            message=f"Receipt dispatch is already in progress for order {order_id}.",
        )

    try:
        policy.receipt_retry_limiter.record(retry_key)
        await repo.update_order_receipt_status(
            order_id=order_id,
            receipt_status=ReceiptStatus.DISPATCHING,
            updated_at=utc_now_iso(),
        )
        result = await whatsapp.send_order_receipt(order)
        updated = await repo.update_order_receipt_status(
            order_id=order_id,
            receipt_status=result.receipt_status,
            updated_at=utc_now_iso(),
        )
        return RetryReceiptResponse(
            order_id=updated.order_id,
            receipt_status=updated.receipt_status,
            updated_at=updated.updated_at,
            preview_text=result.preview_text,
        )
    finally:
        await sessions.release_receipt_lock(order_id)
