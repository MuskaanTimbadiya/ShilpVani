"""Operational session initialization, role context switching, and logout routes."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from backend.app.api.deps import (
    SESSION_COOKIE_NAME,
    client_rate_key,
    enforce_auth_ip_rate_limit,
    enforce_authenticated_auth_rate_limit,
    get_app_settings,
    get_auth_account_limiter,
    get_policy_service,
    get_session_manager,
    get_token_service,
    require_authenticated_session,
)
from backend.app.config import Settings
from backend.app.domain.auth import SessionTokenService
from backend.app.domain.models import (
    SessionCreateRequest,
    SessionInfoResponse,
    SessionRoleUpdateRequest,
    UserRole,
)
from backend.app.domain.policy import PolicyService
from backend.app.domain.rate_limit import (
    ExponentialBackoffRateLimiter,
    RateLimitStatus,
    merge_rate_limit_statuses,
)
from backend.app.services.session_manager import SessionManager, SessionPolicyState

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _epoch_to_iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _set_session_cookie(
    response: Response,
    *,
    token: str,
    ttl_seconds: int,
    settings: Settings,
) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=(settings.app_env == "production"),
        max_age=ttl_seconds,
        path="/",
    )


@router.post("/session", response_model=SessionInfoResponse)
async def create_operational_session(
    request: Request,
    response: Response,
    body: SessionCreateRequest,
    ip_status: Annotated[RateLimitStatus, Depends(enforce_auth_ip_rate_limit)],
    auth_account_limiter: Annotated[
        ExponentialBackoffRateLimiter, Depends(get_auth_account_limiter)
    ],
    settings: Annotated[Settings, Depends(get_app_settings)],
    sessions: Annotated[SessionManager, Depends(get_session_manager)],
    token_service: Annotated[SessionTokenService, Depends(get_token_service)],
    policy: Annotated[PolicyService, Depends(get_policy_service)],
) -> SessionInfoResponse:
    """Create a server-tracked operational session and issue an HttpOnly signed cookie + token."""
    account_status = auth_account_limiter.consume(
        f"auth:acct:role:{body.role.value}",
        error_code="AUTH_RATE_LIMITED",
        message="Too many authentication attempts for this role. Please wait before retrying.",
    )
    combined = merge_rate_limit_statuses([ip_status, account_status])
    for header_name, header_value in combined.to_headers().items():
        response.headers[header_name] = header_value

    owner_verified = False
    if body.role == UserRole.SHOP_OWNER and body.pin is not None:
        client_ip = client_rate_key(request, settings)
        policy.authorize_pin_approval(
            role=body.role,
            pin=body.pin,
            rate_key=f"pin:ip:{client_ip}",
            account_key="pin:acct:SHOP_OWNER",
        )
        owner_verified = True

    state = sessions.create_session(
        role=body.role,
        mode=body.mode,
        owner_pin_verified=owner_verified,
    )
    token, expires_epoch = token_service.issue_token(state.session_id)
    state.expires_at_epoch = expires_epoch

    _set_session_cookie(
        response,
        token=token,
        ttl_seconds=token_service.ttl_seconds,
        settings=settings,
    )

    return SessionInfoResponse(
        session_id=state.session_id,
        role=state.role,
        mode=state.mode,
        expires_at=_epoch_to_iso(expires_epoch),
        owner_verified=state.owner_pin_verified,
        session_token=token,
    )


@router.get("/session", response_model=SessionInfoResponse)
async def get_current_session(
    session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    _rate_limit: Annotated[RateLimitStatus, Depends(enforce_authenticated_auth_rate_limit)],
) -> SessionInfoResponse:
    """Inspect the authenticated operational session without returning secrets."""
    return SessionInfoResponse(
        session_id=session.session_id,
        role=session.role,
        mode=session.mode,
        expires_at=_epoch_to_iso(session.expires_at_epoch),
        owner_verified=session.owner_pin_verified,
    )


@router.post("/role", response_model=SessionInfoResponse)
async def switch_session_role(
    request: Request,
    body: SessionRoleUpdateRequest,
    session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    _rate_limit: Annotated[RateLimitStatus, Depends(enforce_authenticated_auth_rate_limit)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    policy: Annotated[PolicyService, Depends(get_policy_service)],
) -> SessionInfoResponse:
    """Update active role/mode server-side; revokes owner verification if dropping owner role."""
    owner_verified: bool | None = None
    if body.role == UserRole.SHOP_OWNER and body.pin is not None:
        client_ip = client_rate_key(request, settings)
        policy.authorize_pin_approval(
            role=body.role,
            pin=body.pin,
            rate_key=f"pin:ip:{client_ip}",
            account_key="pin:acct:SHOP_OWNER",
        )
        owner_verified = True

    session.update_context(role=body.role, mode=body.mode, owner_pin_verified=owner_verified)
    return SessionInfoResponse(
        session_id=session.session_id,
        role=session.role,
        mode=session.mode,
        expires_at=_epoch_to_iso(session.expires_at_epoch),
        owner_verified=session.owner_pin_verified,
    )


@router.post("/logout")
async def logout_operational_session(
    response: Response,
    session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    _rate_limit: Annotated[RateLimitStatus, Depends(enforce_authenticated_auth_rate_limit)],
    sessions: Annotated[SessionManager, Depends(get_session_manager)],
) -> dict[str, str]:
    """Revoke active server session and clear HttpOnly session cookie."""
    sessions.remove_session(session.session_id)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "logged_out"}
