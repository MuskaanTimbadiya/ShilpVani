"""API integration tests for inventory, orders, logs, approvals, customer edits, and retries."""

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.domain.models import (
    ApprovalStatus,
    ArtisanStageLog,
    CarvingStage,
    IntricacyTier,
    MoortiOrder,
    ReceiptStatus,
)
from backend.app.domain.policy import hash_owner_pin
from backend.app.domain.quoting import QuotingService
from backend.app.main import create_app


def _make_settings(db_path: Path, pin: str = "4829") -> Settings:
    return Settings(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        owner_pin_hash=hash_owner_pin(pin, iterations=15_000),
        twilio_account_sid="",
        twilio_auth_token="",
    )


def _start_session(client: TestClient, role: str = "SALESPERSON") -> dict[str, str]:
    resp = client.post("/api/v1/auth/session", json={"role": role, "mode": "SHOWROOM"})
    assert resp.status_code == 200
    data = resp.json()
    return {
        "session_id": str(data["session_id"]),
        "token": str(data["session_token"]),
    }


def test_inventory_and_orders_hydration_filters_and_logs(tmp_path: Path) -> None:
    """Verify GET /inventory, GET /orders, and GET /orders/{id}/logs filtering and 404s."""
    settings = _make_settings(tmp_path / "api_hydrate.db")
    with TestClient(create_app(settings)) as client:
        auth = _start_session(client, role="SALESPERSON")
        headers = {"Authorization": f"Bearer {auth['token']}"}

        inv_resp = client.get(
            "/api/v1/inventory",
            headers=headers,
            params={"status": "AVAILABLE", "marble_type": "Makrana Albeta", "min_height": 30},
        )
        assert inv_resp.status_code == 200
        inv = inv_resp.json()
        assert inv["total"] == 2
        assert all(item["height_inches"] >= 30 for item in inv["items"])

        orders_resp = client.get(
            "/api/v1/orders",
            headers=headers,
            params={"stage": "FINE_DETAILING"},
        )
        assert orders_resp.status_code == 200
        orders = orders_resp.json()
        assert orders["total"] == 1
        assert orders["items"][0]["deity_name"] == "Ganesha"

        logs_resp = client.get("/api/v1/orders/ORD-2026-103/logs", headers=headers)
        assert logs_resp.status_code == 200
        assert logs_resp.json()["total"] == 1

        missing_logs = client.get("/api/v1/orders/ORD-UNKNOWN/logs", headers=headers)
        assert missing_logs.status_code == 404
        assert missing_logs.json()["error_code"] == "ORDER_NOT_FOUND"


def test_manual_owner_pin_approval_for_session_draft(tmp_path: Path) -> None:
    """Verify role check, wrong PIN rejection, and valid PIN approval for active draft."""
    settings = _make_settings(tmp_path / "approval.db", pin="7391")
    app = create_app(settings)
    with TestClient(app) as client:
        auth = _start_session(client, role="SALESPERSON")
        session = app.state.session_manager.get_session(auth["session_id"])
        assert session is not None

        quoting = QuotingService(max_auto_discount_pct=5.0)
        draft = quoting.calculate_quote(
            deity_name="Radha-Krishna",
            size_inches=30.0,
            marble_type="Makrana Albeta",
            intricacy_tier=IntricacyTier.DETAILED,
            discount_pct=10.0,
            draft_id="DRF-TEST-10",
        )
        session.set_draft(draft)

        # Non-owner session role is forbidden.
        r_forbidden = client.post(
            "/api/v1/orders/DRF-TEST-10/approval",
            headers={"Authorization": f"Bearer {auth['token']}"},
            json={"decision": "APPROVE", "pin": "7391"},
        )
        assert r_forbidden.status_code == 403
        assert r_forbidden.json()["error_code"] == "OWNER_ROLE_REQUIRED"

        # Switch server-side role to SHOP_OWNER.
        r_switch = client.post(
            "/api/v1/auth/role",
            headers={"Authorization": f"Bearer {auth['token']}"},
            json={"role": "SHOP_OWNER"},
        )
        assert r_switch.status_code == 200

        # Incorrect PIN is rejected.
        r_bad_pin = client.post(
            "/api/v1/orders/DRF-TEST-10/approval",
            headers={"Authorization": f"Bearer {auth['token']}"},
            json={"decision": "APPROVE", "pin": "0000"},
        )
        assert r_bad_pin.status_code == 403
        assert r_bad_pin.json()["error_code"] == "INVALID_OWNER_PIN"

        # Correct Owner PIN approves draft.
        r_ok = client.post(
            "/api/v1/orders/DRF-TEST-10/approval",
            headers={"Authorization": f"Bearer {auth['token']}"},
            json={"decision": "APPROVE", "pin": "7391", "quote_hash": draft.quote_hash},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["approval_status"] == "OWNER_APPROVED"
        assert session.active_draft is not None
        assert session.active_draft.approval_status == ApprovalStatus.OWNER_APPROVED


async def test_customer_update_and_retry_receipt_recovery(tmp_path: Path) -> None:
    """Verify customer phone validation, DELIVERY_FAILED retry recovery, and duplicate guard."""
    settings = _make_settings(tmp_path / "retry.db")
    app = create_app(settings)
    with TestClient(app) as client:
        auth = _start_session(client, role="SALESPERSON")
        headers = {"Authorization": f"Bearer {auth['token']}"}

        repo = app.state.repo
        await repo.commit_order_and_reserve_slab(
            order=MoortiOrder(
                order_id="ORD-2026-FAIL",
                slab_id="SLB-DUN-001",
                customer_name="Kiran Patel",
                customer_phone="+919829000000",
                deity_name="Ganesha",
                size_inches=24.0,
                marble_type="Makrana Dungri",
                quoted_amount=65000.0,
                discount_pct=4.0,
                approval_status=ApprovalStatus.AUTO_APPROVED,
                current_stage=CarvingStage.BLOCK_CUTTING,
                assigned_karigar="Ramu Karigar",
                receipt_status=ReceiptStatus.DELIVERY_FAILED,
                updated_at="2026-12-02T12:30:00Z",
            ),
            initial_log=ArtisanStageLog(
                log_id="LOG-2026-FAIL",
                order_id="ORD-2026-FAIL",
                karigar_name="Ramu Karigar",
                from_stage=None,
                to_stage=CarvingStage.BLOCK_CUTTING,
                voice_transcript="Confirm Ganesha order.",
                timestamp="2026-12-02T12:30:00Z",
            ),
        )

        # Invalid E.164 phone rejected cleanly with 422.
        r_bad_phone = client.patch(
            "/api/v1/orders/ORD-2026-FAIL/customer",
            headers=headers,
            json={"customer_name": "Kiran Patel", "customer_phone": "9829000001"},
        )
        assert r_bad_phone.status_code == 422
        assert r_bad_phone.json()["error_code"] == "VALIDATION_ERROR"

        # Valid E.164 phone update succeeds.
        r_patch = client.patch(
            "/api/v1/orders/ORD-2026-FAIL/customer",
            headers=headers,
            json={"customer_name": "Kiran Patel", "customer_phone": "+919829012345"},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["customer_phone"] == "+919829012345"

        # Retry receipt succeeds in SANDBOX mode (MOCK_SENT).
        r_retry = client.post(
            "/api/v1/orders/ORD-2026-FAIL/retry-receipt",
            headers=headers,
        )
        assert r_retry.status_code == 200
        assert r_retry.json()["receipt_status"] == "MOCK_SENT"
        assert "₹65,000" in r_retry.json()["preview_text"]

        # Second retry on already-sent receipt returns 409 Conflict.
        r_dup = client.post(
            "/api/v1/orders/ORD-2026-FAIL/retry-receipt",
            headers=headers,
        )
        assert r_dup.status_code == 409
        assert r_dup.json()["error_code"] == "RECEIPT_ALREADY_SENT"
