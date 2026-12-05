"""Shared FastAPI dependency helpers, session authentication, role-gating, and rate limiting."""

import ipaddress
import re
from typing import Annotated

from fastapi import Cookie, Depends, Header, Request, Response

from backend.app.config import Settings
from backend.app.domain.auth import SessionTokenService
from backend.app.domain.models import DomainError, UserRole
from backend.app.domain.policy import PolicyService
from backend.app.domain.rate_limit import (
    ExponentialBackoffRateLimiter,
    RateLimitStatus,
    SlidingWindowRateLimiter,
    enforce_dual_backoff_limits,
)
from backend.app.repositories.base import DatabaseRepository
from backend.app.services.session_manager import SessionManager, SessionPolicyState
from backend.app.services.whatsapp import WhatsAppService

SESSION_COOKIE_NAME = "shilpvani_session"
BEARER_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.-]{3,512}$")


def get_app_settings(request: Request) -> Settings:
    """Return active Settings bound to app state."""
    return request.app.state.settings


def get_repo(request: Request) -> DatabaseRepository:
    """Return active DatabaseRepository bound to app state."""
    return request.app.state.repo


def get_policy_service(request: Request) -> PolicyService:
    """Return active PolicyService bound to app state."""
    return request.app.state.policy_service


def get_session_manager(request: Request) -> SessionManager:
    """Return active SessionManager bound to app state."""
    return request.app.state.session_manager


def get_token_service(request: Request) -> SessionTokenService:
    """Return active SessionTokenService bound to app state."""
    return request.app.state.token_service


def get_whatsapp_service(request: Request) -> WhatsAppService:
    """Return active WhatsAppService bound to app state."""
    return request.app.state.whatsapp_service


def get_auth_ip_limiter(request: Request) -> ExponentialBackoffRateLimiter:
    """Return per-IP exponential-backoff limiter for authentication endpoints."""
    return request.app.state.auth_ip_limiter


def get_auth_account_limiter(request: Request) -> ExponentialBackoffRateLimiter:
    """Return per-account exponential-backoff limiter for authentication endpoints."""
    return request.app.state.auth_account_limiter


def get_public_limiter(request: Request) -> SlidingWindowRateLimiter:
    """Return moderate sliding-window limiter for public unauthenticated endpoints."""
    return request.app.state.public_limiter


def get_read_limiter(request: Request) -> SlidingWindowRateLimiter:
    """Return read endpoint rate limiter bound to app state."""
    return request.app.state.read_limiter


def get_user_action_limiter(request: Request) -> SlidingWindowRateLimiter:
    """Return looser sliding-window limiter for authenticated mutation endpoints."""
    return request.app.state.user_action_limiter


def get_tool_router(request: Request):
    """Return active ToolRouter bound to app state."""
    return request.app.state.tool_router


def client_rate_key(request: Request, settings: Settings | None = None) -> str:
    """Derive normalized client IP key without trusting spoofable headers unless enabled."""
    if settings is not None and settings.rate_limit_trust_proxy_headers:
        forwarded_for = request.headers.get("x-forwarded-for", "")
        for part in reversed([item.strip() for item in forwarded_for.split(",") if item.strip()]):
            try:
                return str(ipaddress.ip_address(part))
            except ValueError:
                continue

    host = request.client.host if request.client else "unknown"
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return host or "unknown"


def _apply_rate_limit_headers(response: Response, status: RateLimitStatus) -> None:
    for header_name, header_value in status.to_headers().items():
        response.headers[header_name] = header_value


def enforce_auth_ip_rate_limit(
    request: Request,
    response: Response,
    auth_ip_limiter: Annotated[ExponentialBackoffRateLimiter, Depends(get_auth_ip_limiter)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RateLimitStatus:
    """Enforce stricter per-IP exponential-backoff limit on unauthenticated auth endpoints."""
    key = f"auth:ip:{client_rate_key(request, settings)}"
    status = auth_ip_limiter.consume(
        key,
        error_code="AUTH_RATE_LIMITED",
        message="Too many authentication attempts from this address. Please wait before retrying.",
    )
    _apply_rate_limit_headers(response, status)
    return status


def enforce_public_rate_limit(
    request: Request,
    response: Response,
    public_limiter: Annotated[SlidingWindowRateLimiter, Depends(get_public_limiter)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RateLimitStatus:
    """Enforce moderate per-IP sliding-window rate limit across public endpoints."""
    key = f"public:ip:{client_rate_key(request, settings)}"
    status = public_limiter.consume(
        key,
        error_code="RATE_LIMITED",
        message="Too many public API requests. Please slow down.",
    )
    _apply_rate_limit_headers(response, status)
    return status


def _extract_bearer_token(authorization: str | None) -> str | None:
    if authorization is None:
        return None
    if not authorization or len(authorization) > 540:
        raise DomainError(
            status_code=401,
            error_code="INVALID_AUTH_HEADER",
            message="Authorization header must use Bearer scheme with a valid token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    parts = authorization.split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer" or not BEARER_TOKEN_RE.match(parts[1]):
        raise DomainError(
            status_code=401,
            error_code="INVALID_AUTH_HEADER",
            message="Authorization header must use Bearer scheme with a valid token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return parts[1]


def require_authenticated_session(
    sessions: Annotated[SessionManager, Depends(get_session_manager)],
    token_service: Annotated[SessionTokenService, Depends(get_token_service)],
    authorization: str | None = Header(default=None, alias="Authorization"),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    x_shilpvani_role: str | None = Header(default=None, alias="X-ShilpVani-Role"),
) -> SessionPolicyState:
    """Validate HMAC session token, check expiry/revocation, and prevent role header spoofing."""
    bearer_token = _extract_bearer_token(authorization)
    if session_cookie is not None and not BEARER_TOKEN_RE.match(session_cookie):
        raise DomainError(
            status_code=401,
            error_code="INVALID_SESSION",
            message="Malformed session cookie.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    raw_token = bearer_token or session_cookie
    if not raw_token:
        raise DomainError(
            status_code=401,
            error_code="UNAUTHENTICATED",
            message="Active operational session is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    claims = token_service.verify_token(raw_token)
    state = sessions.get_session(claims.session_id)
    if state is None:
        raise DomainError(
            status_code=401,
            error_code="SESSION_REVOKED",
            message="Session has been logged out or does not exist.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if state.is_session_expired():
        sessions.remove_session(claims.session_id)
        raise DomainError(
            status_code=401,
            error_code="SESSION_EXPIRED",
            message="Operational session has expired. Please start a new session.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Prevent privilege escalation via mismatched client role header.
    if x_shilpvani_role is not None:
        if len(x_shilpvani_role) > 32:
            raise DomainError(
                status_code=403,
                error_code="INVALID_ROLE",
                message="Unrecognized operational role.",
            )
        try:
            claimed_role = UserRole(x_shilpvani_role)
        except ValueError as exc:
            raise DomainError(
                status_code=403,
                error_code="INVALID_ROLE",
                message="Unrecognized operational role.",
            ) from exc
        if claimed_role != state.role:
            raise DomainError(
                status_code=403,
                error_code="ROLE_MISMATCH",
                message="Requested role header does not match authenticated session role.",
            )

    return state


def enforce_authenticated_auth_rate_limit(
    request: Request,
    response: Response,
    session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    auth_ip_limiter: Annotated[ExponentialBackoffRateLimiter, Depends(get_auth_ip_limiter)],
    auth_account_limiter: Annotated[
        ExponentialBackoffRateLimiter, Depends(get_auth_account_limiter)
    ],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RateLimitStatus:
    """Enforce stricter per-IP + per-account backoff limits on authenticated auth endpoints."""
    status = enforce_dual_backoff_limits(
        ip_limiter=auth_ip_limiter,
        ip_key=f"auth:ip:{client_rate_key(request, settings)}",
        account_limiter=auth_account_limiter,
        account_key=f"auth:acct:session:{session.session_id}",
        error_code="AUTH_RATE_LIMITED",
        message="Too many authentication actions. Please wait before retrying.",
    )
    _apply_rate_limit_headers(response, status)
    return status


def enforce_read_rate_limit(
    request: Request,
    response: Response,
    session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    read_limiter: Annotated[SlidingWindowRateLimiter, Depends(get_read_limiter)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RateLimitStatus:
    """Enforce looser sliding-window rate limit across authenticated read endpoints."""
    key = f"read:acct:{session.session_id or client_rate_key(request, settings)}"
    status = read_limiter.consume(
        key,
        error_code="RATE_LIMITED",
        message="Too many read requests. Please slow down.",
    )
    _apply_rate_limit_headers(response, status)
    return status


def enforce_user_action_rate_limit(
    request: Request,
    response: Response,
    session: Annotated[SessionPolicyState, Depends(require_authenticated_session)],
    user_action_limiter: Annotated[SlidingWindowRateLimiter, Depends(get_user_action_limiter)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RateLimitStatus:
    """Enforce looser sliding-window rate limit across authenticated user mutation actions."""
    key = f"action:acct:{session.session_id or client_rate_key(request, settings)}"
    status = user_action_limiter.consume(
        key,
        error_code="RATE_LIMITED",
        message="Too many operational actions. Please slow down.",
    )
    _apply_rate_limit_headers(response, status)
    return status
