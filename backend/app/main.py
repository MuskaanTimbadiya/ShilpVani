"""FastAPI application entrypoint with lifespan DB wiring, middleware, and error handling."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from backend.app.ai.tool_router import ToolRouter
from backend.app.api.routes_auth import router as auth_router
from backend.app.api.routes_health import router as health_router
from backend.app.api.routes_inventory import router as inventory_router
from backend.app.api.routes_orders import router as orders_router
from backend.app.api.routes_privacy import router as privacy_router
from backend.app.api.routes_webhooks import router as webhooks_router
from backend.app.api.ws_live import router as ws_live_router
from backend.app.config import PROJECT_ROOT, Settings, get_settings
from backend.app.domain.auth import SessionTokenService
from backend.app.domain.models import REQUEST_ID_RE, DomainError, ErrorDetail, ErrorEnvelope
from backend.app.domain.policy import PolicyService
from backend.app.domain.quoting import QuotingService
from backend.app.domain.rate_limit import (
    ExponentialBackoffRateLimiter,
    SlidingWindowRateLimiter,
)
from backend.app.domain.stages import WorkshopStageService
from backend.app.repositories.sqlite_repo import SQLiteRepository
from backend.app.services.session_manager import SessionManager
from backend.app.services.whatsapp import WhatsAppService

logger = logging.getLogger(__name__)


def _apply_baseline_security_headers(
    response: Response,
    *,
    request_id: str | None = None,
    enable_hsts: bool = False,
) -> Response:
    if request_id:
        response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if enable_hsts:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


class SecurityAndRequestIDMiddleware(BaseHTTPMiddleware):
    """Attach correlation request ID and baseline HTTP security headers to every response."""

    def __init__(self, app, *, enable_hsts: bool = False) -> None:
        super().__init__(app)
        self._enable_hsts = enable_hsts

    async def dispatch(self, request: Request, call_next) -> Response:
        provided_request_id = request.headers.get("X-Request-ID")
        if provided_request_id is not None:
            if not REQUEST_ID_RE.match(provided_request_id):
                envelope = ErrorEnvelope(
                    error_code="INVALID_REQUEST_ID",
                    message="X-Request-ID header must match ^[A-Za-z0-9._-]{1,64}$.",
                    retryable=False,
                )
                error_resp = JSONResponse(status_code=400, content=envelope.model_dump())
                return _apply_baseline_security_headers(
                    error_resp, enable_hsts=self._enable_hsts
                )
            request_id = provided_request_id
        else:
            request_id = str(uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        return _apply_baseline_security_headers(
            response, request_id=request_id, enable_hsts=self._enable_hsts
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the unified FastAPI application."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        repo = SQLiteRepository(cfg.database_url)
        await repo.initialize()
        quoting_service = QuotingService(max_auto_discount_pct=cfg.max_auto_discount_pct)
        pin_limiter = ExponentialBackoffRateLimiter(
            max_events=cfg.pin_rate_limit_max_attempts,
            window_seconds=cfg.pin_rate_limit_window_seconds,
            backoff_base_seconds=cfg.pin_backoff_base_seconds,
            backoff_multiplier=cfg.pin_backoff_multiplier,
            backoff_max_seconds=cfg.pin_backoff_max_seconds,
            post_backoff_allowance="single",
            max_keys=cfg.rate_limit_max_tracked_keys,
        )
        receipt_retry_limiter = SlidingWindowRateLimiter(
            max_events=cfg.receipt_retry_rate_limit_max_requests,
            window_seconds=cfg.receipt_retry_rate_limit_window_seconds,
            max_keys=cfg.rate_limit_max_tracked_keys,
        )
        policy_service = PolicyService(
            max_auto_discount_pct=cfg.max_auto_discount_pct,
            owner_pin_hash=cfg.owner_pin_hash,
            approval_timeout_seconds=cfg.approval_timeout_seconds,
            pin_limiter=pin_limiter,
            receipt_retry_limiter=receipt_retry_limiter,
        )
        stage_service = WorkshopStageService()
        session_manager = SessionManager()
        whatsapp_service = WhatsAppService(cfg)

        app_instance.state.settings = cfg
        app_instance.state.repo = repo
        app_instance.state.quoting_service = quoting_service
        app_instance.state.policy_service = policy_service
        app_instance.state.stage_service = stage_service
        app_instance.state.session_manager = session_manager
        app_instance.state.token_service = SessionTokenService(
            secret=cfg.session_secret,
            ttl_seconds=cfg.session_ttl_seconds,
        )
        app_instance.state.whatsapp_service = whatsapp_service
        app_instance.state.tool_router = ToolRouter(
            repo=repo,
            quoting=quoting_service,
            policy=policy_service,
            stages=stage_service,
            sessions=session_manager,
            whatsapp=whatsapp_service,
        )
        app_instance.state.auth_ip_limiter = ExponentialBackoffRateLimiter(
            max_events=cfg.auth_rate_limit_ip_max_requests,
            window_seconds=cfg.auth_rate_limit_window_seconds,
            backoff_base_seconds=cfg.auth_backoff_base_seconds,
            backoff_multiplier=cfg.auth_backoff_multiplier,
            backoff_max_seconds=cfg.auth_backoff_max_seconds,
            post_backoff_allowance="full_window",
            max_keys=cfg.rate_limit_max_tracked_keys,
        )
        app_instance.state.auth_account_limiter = ExponentialBackoffRateLimiter(
            max_events=cfg.auth_rate_limit_account_max_requests,
            window_seconds=cfg.auth_rate_limit_window_seconds,
            backoff_base_seconds=cfg.auth_backoff_base_seconds,
            backoff_multiplier=cfg.auth_backoff_multiplier,
            backoff_max_seconds=cfg.auth_backoff_max_seconds,
            post_backoff_allowance="full_window",
            max_keys=cfg.rate_limit_max_tracked_keys,
        )
        app_instance.state.public_limiter = SlidingWindowRateLimiter(
            max_events=cfg.public_rate_limit_max_requests,
            window_seconds=cfg.public_rate_limit_window_seconds,
            max_keys=cfg.rate_limit_max_tracked_keys,
        )
        app_instance.state.read_limiter = SlidingWindowRateLimiter(
            max_events=cfg.user_read_rate_limit_max_requests,
            window_seconds=cfg.user_read_rate_limit_window_seconds,
            max_keys=cfg.rate_limit_max_tracked_keys,
        )
        app_instance.state.user_action_limiter = SlidingWindowRateLimiter(
            max_events=cfg.user_action_rate_limit_max_requests,
            window_seconds=cfg.user_action_rate_limit_window_seconds,
            max_keys=cfg.rate_limit_max_tracked_keys,
        )
        app_instance.state.ws_limiter = SlidingWindowRateLimiter(
            max_events=cfg.ws_session_start_rate_limit_max_requests,
            window_seconds=cfg.ws_session_start_rate_limit_window_seconds,
            max_keys=cfg.rate_limit_max_tracked_keys,
        )
        app_instance.state.ws_prompt_limiter = SlidingWindowRateLimiter(
            max_events=cfg.ws_text_prompt_rate_limit_max_requests,
            window_seconds=cfg.ws_text_prompt_rate_limit_window_seconds,
            max_keys=cfg.rate_limit_max_tracked_keys,
        )
        try:
            yield
        finally:
            await repo.close()

    app = FastAPI(
        title="ShilpVani API",
        version="0.1.0",
        docs_url="/api/docs" if cfg.app_env != "production" else None,
        openapi_url="/api/openapi.json" if cfg.app_env != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    # 1. Top-level middleware registered strictly before route mounting.
    app.add_middleware(
        SecurityAndRequestIDMiddleware,
        enable_hsts=(cfg.app_env == "production"),
    )
    cors_origins = cfg.cors_origins_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-ShilpVani-Role",
            "X-ShilpVani-Session-Id",
            "X-Request-ID",
        ],
        expose_headers=[
            "Retry-After",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
        ],
    )

    # 2. Canonical exception handlers returning structured ErrorEnvelope JSON.
    @app.exception_handler(DomainError)
    async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
        envelope = ErrorEnvelope(
            error_code=exc.error_code,
            message=exc.message,
            retryable=exc.retryable,
            request_id=getattr(request.state, "request_id", None),
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=envelope.model_dump(),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            ErrorDetail(
                field=".".join(str(part) for part in err.get("loc", [])),
                issue=str(err.get("msg", "Invalid value")).removeprefix("Value error, "),
            )
            for err in exc.errors()
        ]
        is_json_decode = any(err.get("type") == "json_invalid" for err in exc.errors())
        status_code = 400 if is_json_decode else 422
        error_code = "MALFORMED_JSON" if is_json_decode else "VALIDATION_ERROR"
        request_id = getattr(request.state, "request_id", None)
        logger.warning(
            "Request validation failed request_id=%s path=%s status=%s",
            request_id,
            request.url.path,
            status_code,
        )
        envelope = ErrorEnvelope(
            error_code=error_code,
            message="Request validation failed.",
            details=details,
            retryable=False,
            request_id=request_id,
        )
        return JSONResponse(status_code=status_code, content=envelope.model_dump())

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        if exc.status_code >= 500:
            logger.error(
                "HTTP %s error request_id=%s path=%s detail=%s",
                exc.status_code,
                request_id,
                request.url.path,
                exc.detail,
            )
            safe_message = "An internal server error occurred. Please try again."
        else:
            safe_message = str(exc.detail) if exc.detail else "Request failed."
        envelope = ErrorEnvelope(
            error_code=f"HTTP_{exc.status_code}",
            message=safe_message,
            retryable=exc.status_code >= 500,
            request_id=request_id,
        )
        return JSONResponse(status_code=exc.status_code, content=envelope.model_dump())

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        """Log full internal traceback server-side and return a safe generic 500 envelope."""
        request_id = getattr(request.state, "request_id", None) or str(uuid4())
        logger.exception(
            "Unhandled server exception request_id=%s method=%s path=%s type=%s",
            request_id,
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        envelope = ErrorEnvelope(
            error_code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred. Please try again.",
            retryable=True,
            request_id=request_id,
        )
        response = JSONResponse(status_code=500, content=envelope.model_dump())
        return _apply_baseline_security_headers(
            response,
            request_id=request_id,
            enable_hsts=(cfg.app_env == "production"),
        )

    # 3. API routes.
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(inventory_router)
    app.include_router(orders_router)
    app.include_router(privacy_router)
    app.include_router(webhooks_router)
    app.include_router(ws_live_router)

    # 4. Serve compiled React SPA bundle when present (production / unified build).
    frontend_dist = Path(PROJECT_ROOT / "frontend" / "dist")
    assets_dir = frontend_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa_fallback(full_path: str) -> Response:
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            envelope = ErrorEnvelope(
                error_code="HTTP_404",
                message="Endpoint not found.",
                retryable=False,
            )
            return JSONResponse(status_code=404, content=envelope.model_dump())

        if full_path and frontend_dist.is_dir():
            dist_root = frontend_dist.resolve()
            candidate = (dist_root / full_path).resolve()
            if candidate.is_relative_to(dist_root) and candidate.is_file():
                media_types = {
                    ".js": "application/javascript",
                    ".svg": "image/svg+xml",
                }
                return FileResponse(str(candidate), media_type=media_types.get(candidate.suffix))

        index_file = frontend_dist / "index.html"
        if index_file.is_file():
            return FileResponse(
                str(index_file),
                headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
            )
        return JSONResponse(
            status_code=200,
            content={
                "service": "ShilpVani",
                "status": "backend_running",
                "hint": "Run frontend build or Vite dev server for the UI.",
            },
        )

    return app


app = create_app()
