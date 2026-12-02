"""Shared FastAPI dependency helpers, session authentication, and role-gating."""

from typing import Annotated

from fastapi import Cookie, Depends, Header, Request

from backend.app.config import Settings
from backend.app.domain.auth import SessionTokenService
from backend.app.domain.models import DomainError, UserRole
from backend.app.domain.policy import PolicyService, SlidingWindowRateLimiter
from backend.app.repositories.base import DatabaseRepository
from backend.app.services.session_manager import SessionManager, SessionPolicyState
from backend.app.services.whatsapp import WhatsAppService

SESSION_COOKIE_NAME = "shilpvani_session"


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


def get_read_limiter(request: Request) -> SlidingWindowRateLimiter:
    """Return read endpoint rate limiter bound to app state."""
    return request.app.state.read_limiter


def get_tool_router(request: Request):
    """Return active ToolRouter bound to app state."""
    return request.app.state.tool_router


def enforce_read_rate_limit(
    request: Request,
    read_limiter: Annotated[SlidingWindowRateLimiter, Depends(get_read_limiter)],
) -> None:
    """Enforce shared sliding-window rate limit across read endpoints."""
    key = f"read:{client_rate_key(request)}"
    read_limiter.check_allowed(
        key,
        error_code="RATE_LIMITED",
        message="Too many read requests. Please slow down.",
    )
    read_limiter.record(key)


def _extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise DomainError(
            status_code=401,
            error_code="INVALID_AUTH_HEADER",
            message="Authorization header must use Bearer scheme.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return parts[1].strip()


def require_authenticated_session(
    sessions: Annotated[SessionManager, Depends(get_session_manager)],
    token_service: Annotated[SessionTokenService, Depends(get_token_service)],
    authorization: str | None = Header(default=None, alias="Authorization"),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    x_shilpvani_role: str | None = Header(default=None, alias="X-ShilpVani-Role"),
) -> SessionPolicyState:
    """Validate HMAC session token, check expiry/revocation, and prevent role header spoofing."""
    raw_token = _extract_bearer_token(authorization) or session_cookie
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
        try:
            claimed_role = UserRole(x_shilpvani_role.strip().upper())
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


def client_rate_key(request: Request) -> str:
    """Derive per-client key for rate limiting."""
    host = request.client.host if request.client else "unknown"
    return host
