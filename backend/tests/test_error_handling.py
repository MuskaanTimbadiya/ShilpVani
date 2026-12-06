"""Tests ensuring raw exceptions, paths, and SQL errors never leak to clients."""

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.ai.tool_router import ToolRouter
from backend.app.config import Settings
from backend.app.domain.models import UserRole
from backend.app.domain.policy import PolicyService, hash_owner_pin
from backend.app.domain.quoting import QuotingService
from backend.app.domain.stages import WorkshopStageService
from backend.app.main import create_app
from backend.app.repositories.sqlite_repo import SQLiteRepository
from backend.app.services.session_manager import SessionManager
from backend.app.services.whatsapp import WhatsAppService


def _settings(db_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        owner_pin_hash=hash_owner_pin("4829", iterations=15_000),
        google_cloud_project="shilpvani",
        google_cloud_location="global",
    )


def test_unhandled_db_exception_returns_generic_500_and_logs_server_details(
    tmp_path: Path,
    caplog,
) -> None:
    """Verify unhandled REST exceptions return generic ErrorEnvelope and log stack server-side."""
    app = create_app(_settings(tmp_path / "err_rest.db"))

    @app.get("/api/v1/_test-http-500")
    async def _raise_http_500() -> None:
        raise HTTPException(
            status_code=503,
            detail="sqlite3.OperationalError at /app/data/shilpvani.db",
        )

    # Place test route ahead of the SPA catch-all route in FastAPI's route list.
    app.router.routes.insert(0, app.router.routes.pop())

    with caplog.at_level(logging.WARNING), TestClient(
        app, raise_server_exceptions=False
    ) as client:
        token = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()[
            "session_token"
        ]

        async def _broken_list_inventory(**_kwargs: Any):
            raise RuntimeError("sqlite3.OperationalError: no such table at /app/data/shilpvani.db")

        app.state.repo.list_inventory = _broken_list_inventory  # type: ignore[method-assign]

        r_500 = client.get(
            "/api/v1/inventory",
            headers={"Authorization": f"Bearer {token}", "X-Request-ID": "req-err-500"},
        )
        assert r_500.status_code == 500
        body = r_500.json()
        assert body["error_code"] == "INTERNAL_SERVER_ERROR"
        assert body["message"] == "An unexpected internal error occurred. Please try again."
        assert body["retryable"] is True
        assert body["request_id"] == "req-err-500"
        serialized = json.dumps(body)
        assert "sqlite3" not in serialized
        assert "OperationalError" not in serialized
        assert "/app/data" not in serialized
        assert "Traceback" not in serialized

        r_http = client.get("/api/v1/_test-http-500")
        assert r_http.status_code == 503
        http_body = r_http.json()
        assert http_body["message"] == "An internal server error occurred. Please try again."
        assert "sqlite3" not in http_body["message"]
        assert "/app/data" not in http_body["message"]

    assert any("Unhandled server exception" in rec.message for rec in caplog.records)
    assert any("/app/data/shilpvani.db" in rec.message or rec.exc_info for rec in caplog.records)


async def test_tool_router_masks_unexpected_errors_while_logging_details(
    tmp_path: Path,
    caplog,
) -> None:
    """Verify ToolRouter returns a generic error message while logging full stack server-side."""
    repo = SQLiteRepository(f"sqlite+aiosqlite:///{tmp_path / 'err_tool.db'}")
    await repo.initialize()
    try:
        async def _broken_find(**_kwargs: Any):
            raise RuntimeError("SELECT * FROM marble_inventory failed at /Users/dev/shilpvani.db")

        repo.find_matching_slabs = _broken_find  # type: ignore[method-assign]
        settings = _settings(tmp_path / "err_tool.db")
        sessions = SessionManager()
        session = sessions.create_session(role=UserRole.SALESPERSON)
        router = ToolRouter(
            repo=repo,
            quoting=QuotingService(),
            policy=PolicyService(
                max_auto_discount_pct=5.0,
                owner_pin_hash=settings.owner_pin_hash,
            ),
            stages=WorkshopStageService(),
            sessions=sessions,
            whatsapp=WhatsAppService(settings),
        )
        events: list[tuple[str, dict[str, Any]]] = []

        async def _emit(event_type: str, payload: dict[str, Any]) -> None:
            events.append((event_type, payload))

        with caplog.at_level(logging.ERROR):
            res = await router.execute_tool(
                name="check_slab_inventory",
                args={"marble_type": "Makrana Albeta", "min_height_inches": 24},
                session=session,
                emit=_emit,
            )

        assert res["ok"] is False
        assert res["error_code"] == "TOOL_EXECUTION_ERROR"
        assert res["message"] == "An internal tool error occurred. Please try again."
        assert "SELECT" not in res["message"]
        assert "/Users/" not in res["message"]
        assert any(
            "Unexpected error executing tool=check_slab_inventory" in r.message
            for r in caplog.records
        )
        assert any(r.exc_info is not None for r in caplog.records)
    finally:
        await repo.close()


def test_ws_live_masks_upstream_exception_and_logs_traceback(tmp_path: Path, caplog) -> None:
    """Verify WebSocket errors hide internal details from clients while logging server-side."""

    class _ExplodingLiveSession:
        async def send_realtime_input(self, **_kwargs: Any) -> None:
            raise RuntimeError("Internal upstream path /var/secrets/gemini.key failed")

        async def receive(self):
            if False:
                yield None
            raise RuntimeError("Downlink crash at /internal/live_stream.py:99")

    app = create_app(_settings(tmp_path / "err_ws.db"))

    @asynccontextmanager
    async def _connector(_settings: Settings):
        yield _ExplodingLiveSession(), "gemini-live-2.5-flash-preview"

    app.state.live_connector = _connector
    with caplog.at_level(logging.ERROR), TestClient(app) as client:
        token = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()[
            "session_token"
        ]
        with client.websocket_connect(f"/ws/live?token={token}") as ws:
            ws.send_json({"type": "SESSION_START", "payload": {}})
            ready = json.loads(ws.receive_text())
            assert ready["type"] == "SESSION_READY"
            err = json.loads(ws.receive_text())
            assert err["type"] == "ERROR"
            assert "/internal/" not in err["payload"]["message"]
            assert "Downlink crash" not in err["payload"]["message"]

    assert any("Gemini Live downlink ended" in rec.message for rec in caplog.records)
    assert any(rec.exc_info is not None for rec in caplog.records)
