"""Tests for production configuration hardening, CORS filtering, HSTS, and Secure cookies."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.domain.policy import hash_owner_pin
from backend.app.main import create_app


def test_production_rejects_short_session_secret(tmp_path: Path) -> None:
    """Ensure APP_ENV=production fails fast on short SESSION_SECRET."""
    with pytest.raises(ValueError, match="at least 16 characters"):
        Settings(
            app_env="production",
            session_secret="too-short",
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'prod_short.db'}",
        )


def test_production_strips_localhost_cors_and_enforces_https_origins(tmp_path: Path) -> None:
    """Ensure production CORS ignores dev localhost/wildcard origins and keeps HTTPS only."""
    settings = Settings(
        app_env="production",
        session_secret="prod-secret-key-at-least-32-chars",
        allowed_origins="http://localhost:5173, *, https://shilpvani.example.com",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'prod_cors.db'}",
    )
    assert settings.cors_origins_list == ["https://shilpvani.example.com"]


def test_production_hsts_disabled_docs_and_secure_cookie(tmp_path: Path) -> None:
    """Verify production app disables /api/docs, sends HSTS, and sets Secure session cookies."""
    settings = Settings(
        app_env="production",
        session_secret="prod-secret-key-at-least-32-chars",
        owner_pin_hash=hash_owner_pin("4829", iterations=15_000),
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'prod_app.db'}",
    )
    with TestClient(create_app(settings)) as client:
        r_health = client.get("/api/v1/health")
        assert r_health.status_code == 200
        assert r_health.json()["app_env"] == "production"
        assert (
            r_health.headers["Strict-Transport-Security"]
            == "max-age=31536000; includeSubDomains"
        )

        # Swagger & OpenAPI schema disabled in production.
        assert client.get("/api/docs").status_code == 404
        assert client.get("/api/openapi.json").status_code == 404
        assert client.get("/openapi.json").headers.get("content-type", "") != "application/json"

        # Session cookie must include HttpOnly and Secure attributes in production.
        r_auth = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"})
        assert r_auth.status_code == 200
        set_cookie = r_auth.headers.get("set-cookie", "")
        assert "HttpOnly" in set_cookie
        assert "Secure" in set_cookie

        # AudioWorklet script and SVG favicon must serve cleanly with proper MIME types.
        r_worklet = client.get("/audio-worklet-processor.js")
        if r_worklet.status_code == 200:
            assert "ShilpVaniPcmCaptureProcessor" in r_worklet.text
            assert "javascript" in r_worklet.headers.get("content-type", "")

        r_favicon = client.get("/favicon.svg")
        if r_favicon.status_code == 200:
            assert "<svg" in r_favicon.text
            assert "image/svg+xml" in r_favicon.headers.get("content-type", "")
