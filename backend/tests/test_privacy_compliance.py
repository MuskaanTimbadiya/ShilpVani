"""Tests for DPDP Act 2023 data deletion request route and strict validation."""

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.domain.policy import hash_owner_pin
from backend.app.main import create_app


def _make_settings(db_path: Path, pin: str = "4829") -> Settings:
    return Settings(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        owner_pin_hash=hash_owner_pin(pin, iterations=15_000),
        twilio_account_sid="",
        twilio_auth_token="",
    )


def test_submit_data_deletion_request_valid_phone_and_email(tmp_path: Path) -> None:
    """Accept valid DPDP deletion requests via phone or email with explicit consent."""
    settings = _make_settings(tmp_path / "privacy_valid.db")
    with TestClient(create_app(settings)) as client:
        resp_phone = client.post(
            "/api/v1/privacy/deletion-request",
            json={
                "requester_name": "Ananya Agarwal",
                "contact": "+919829044556",
                "order_id": "ORD-2026-102",
                "reason": "Remove WhatsApp number after showroom consultation.",
                "consent_confirmed": True,
            },
        )
        assert resp_phone.status_code == 201
        data_phone = resp_phone.json()
        assert data_phone["request_id"].startswith("DEL-")
        assert data_phone["status"] == "RECEIVED"
        assert data_phone["sla_days"] == 15
        assert data_phone["recorded_at"].endswith("Z")

        resp_email = client.post(
            "/api/v1/privacy/deletion-request",
            json={
                "requester_name": "Raghavendra Sharma",
                "contact": "raghavendra.sharma@example.in",
                "order_id": "",
                "reason": "",
                "consent_confirmed": True,
            },
        )
        assert resp_email.status_code == 201
        assert resp_email.json()["request_id"] != data_phone["request_id"]


def test_submit_data_deletion_request_rejects_missing_consent_or_xss(tmp_path: Path) -> None:
    """Reject unchecked consent, invalid contact, control chars, or HTML/XSS payloads."""
    settings = _make_settings(tmp_path / "privacy_invalid.db")
    with TestClient(create_app(settings)) as client:
        no_consent = client.post(
            "/api/v1/privacy/deletion-request",
            json={
                "requester_name": "Vikramaditya Mehta",
                "contact": "+919829077889",
                "consent_confirmed": False,
            },
        )
        assert no_consent.status_code == 422

        bad_contact = client.post(
            "/api/v1/privacy/deletion-request",
            json={
                "requester_name": "Vikramaditya Mehta",
                "contact": "not-a-phone-or-email",
                "consent_confirmed": True,
            },
        )
        assert bad_contact.status_code == 422

        xss_reason = client.post(
            "/api/v1/privacy/deletion-request",
            json={
                "requester_name": "Vikramaditya Mehta",
                "contact": "+919829077889",
                "reason": "<script>alert(1)</script>",
                "consent_confirmed": True,
            },
        )
        assert xss_reason.status_code == 422
