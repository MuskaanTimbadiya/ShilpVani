"""Foundational tests for configuration, middleware ordering, and health endpoint."""

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app


def test_settings_defaults_without_secrets() -> None:
    """Ensure baseline settings initialize safely with zero hardcoded secrets."""
    settings = Settings(_env_file=None, twilio_account_sid="", twilio_auth_token="")
    assert settings.max_auto_discount_pct == 5.0
    assert settings.approval_timeout_seconds == 30
    assert settings.whatsapp_mode == "SANDBOX"
    assert settings.google_cloud_project == "shilpvani"
    assert settings.google_cloud_location == "global"
    assert settings.gemini_live_primary_model == "gemini-live-2.5-flash"


def test_health_endpoint_and_security_headers(tmp_path: Path) -> None:
    """Verify GET /api/v1/health reports live SQLite connectivity and security headers."""
    db_file = tmp_path / "health.db"
    settings = Settings(database_url=f"sqlite+aiosqlite:///{db_file}")
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["db"] == "connected"
        assert body["whatsapp_mode"] == "SANDBOX"
        assert body["max_auto_discount_pct"] == 5.0
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert "X-Request-ID" in response.headers


def test_unknown_api_route_returns_canonical_error_envelope(tmp_path: Path) -> None:
    """Verify unmatched /api/ paths return canonical ErrorEnvelope instead of SPA HTML."""
    db_file = tmp_path / "unknown.db"
    settings = Settings(database_url=f"sqlite+aiosqlite:///{db_file}")
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/does-not-exist")
        assert response.status_code == 404
        body = response.json()
        assert body["error_code"] == "HTTP_404"
        assert body["retryable"] is False
