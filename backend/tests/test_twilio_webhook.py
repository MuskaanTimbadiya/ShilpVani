"""Tests for Twilio WhatsApp status webhook verification, idempotency, and error handling."""

from pathlib import Path
from urllib.parse import urlencode

from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from backend.app.config import Settings
from backend.app.domain.models import (
    ApprovalStatus,
    ArtisanStageLog,
    CarvingStage,
    MoortiOrder,
    ReceiptStatus,
)
from backend.app.main import create_app


async def _seed_dispatching_order(app, order_id: str) -> None:
    await app.state.repo.commit_order_and_reserve_slab(
        order=MoortiOrder(
            order_id=order_id,
            slab_id="SLB-MAK-001",
            customer_name="Meera Desai",
            customer_phone="+919829011111",
            deity_name="Ganesha",
            size_inches=24.0,
            marble_type="Makrana Albeta",
            quoted_amount=80000.0,
            discount_pct=4.0,
            approval_status=ApprovalStatus.AUTO_APPROVED,
            current_stage=CarvingStage.BLOCK_CUTTING,
            assigned_karigar="Ramu Karigar",
            receipt_status=ReceiptStatus.DISPATCHING,
            updated_at="2026-12-02T14:00:00Z",
        ),
        initial_log=ArtisanStageLog(
            log_id=f"LOG-{order_id}",
            order_id=order_id,
            karigar_name="Ramu Karigar",
            from_stage=None,
            to_stage=CarvingStage.BLOCK_CUTTING,
            voice_transcript="Confirm Ganesha order",
            timestamp="2026-12-02T14:00:00Z",
        ),
    )


def test_twilio_webhook_rejects_when_disabled(tmp_path: Path) -> None:
    """Verify webhook rejects all calls with 403 when TWILIO_WEBHOOK_AUTH_ENABLED=false."""
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'wh_disabled.db'}",
        twilio_webhook_auth_enabled=False,
        twilio_auth_token="secret_token",
    )
    with TestClient(create_app(settings)) as client:
        resp = client.post(
            "/api/v1/webhooks/twilio/status?order_id=ORD-2026-101",
            data={"MessageSid": "SM123", "MessageStatus": "delivered"},
        )
        assert resp.status_code == 403
        assert resp.json()["error_code"] == "WEBHOOK_DISABLED"


async def test_twilio_webhook_signature_validation_and_idempotency(tmp_path: Path) -> None:
    """Verify X-Twilio-Signature enforcement, status updates, and monotonic idempotency."""
    auth_token = "twilio_test_auth_token_12345"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'wh_valid.db'}",
        twilio_webhook_auth_enabled=True,
        twilio_auth_token=auth_token,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        await _seed_dispatching_order(app, "ORD-2026-WH1")

        # Missing signature rejected.
        r_missing = client.post(
            "/api/v1/webhooks/twilio/status?order_id=ORD-2026-WH1",
            data={"MessageSid": "SM999", "MessageStatus": "delivered"},
        )
        assert r_missing.status_code == 403
        assert r_missing.json()["error_code"] == "INVALID_TWILIO_SIGNATURE"

        # Forged signature rejected.
        r_forged = client.post(
            "/api/v1/webhooks/twilio/status?order_id=ORD-2026-WH1",
            headers={"X-Twilio-Signature": "forged-sig"},
            data={"MessageSid": "SM999", "MessageStatus": "delivered"},
        )
        assert r_forged.status_code == 403
        assert r_forged.json()["error_code"] == "INVALID_TWILIO_SIGNATURE"

        # Valid Twilio signature updates DISPATCHING -> SENT.
        callback_url = "https://shilpvani.example.com/api/v1/webhooks/twilio/status?order_id=ORD-2026-WH1"
        payload_delivered = {"MessageSid": "SM999", "MessageStatus": "delivered"}
        valid_sig = RequestValidator(auth_token).compute_signature(callback_url, payload_delivered)

        r_ok = client.post(
            "/api/v1/webhooks/twilio/status?order_id=ORD-2026-WH1",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "shilpvani.example.com",
                "X-Twilio-Signature": valid_sig,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            content=urlencode(payload_delivered),
        )
        assert r_ok.status_code == 200
        assert r_ok.json() == {"status": "updated", "receipt_status": "SENT"}

        # Duplicate delivered callback returns unchanged.
        r_dup = client.post(
            "/api/v1/webhooks/twilio/status?order_id=ORD-2026-WH1",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "shilpvani.example.com",
                "X-Twilio-Signature": valid_sig,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            content=urlencode(payload_delivered),
        )
        assert r_dup.status_code == 200
        assert r_dup.json()["status"] == "unchanged"

        # Out-of-order 'queued' callback does not regress SENT back to DISPATCHING.
        payload_queued = {"MessageSid": "SM999", "MessageStatus": "queued"}
        queued_sig = RequestValidator(auth_token).compute_signature(callback_url, payload_queued)
        r_regress = client.post(
            "/api/v1/webhooks/twilio/status?order_id=ORD-2026-WH1",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "shilpvani.example.com",
                "X-Twilio-Signature": queued_sig,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            content=urlencode(payload_queued),
        )
        assert r_regress.status_code == 200
        assert r_regress.json() == {"status": "ignored", "receipt_status": "SENT"}
