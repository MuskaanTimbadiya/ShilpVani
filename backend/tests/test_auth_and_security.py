"""Security tests for session tokens, expiry, revocation, RBAC, and resource ownership."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.domain.auth import SessionTokenService
from backend.app.domain.models import DomainError, IntricacyTier
from backend.app.domain.policy import hash_owner_pin
from backend.app.domain.quoting import QuotingService
from backend.app.main import create_app


def _make_settings(db_path: Path, *, pin: str = "4829", ttl: int = 3600) -> Settings:
    return Settings(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        owner_pin_hash=hash_owner_pin(pin, iterations=15_000),
        session_secret="test-secret-key-at-least-32-chars-long",
        session_ttl_seconds=ttl,
    )


def test_production_requires_explicit_session_secret(tmp_path: Path) -> None:
    """Ensure production startup fails closed if SESSION_SECRET is unset."""
    with pytest.raises(ValueError, match="SESSION_SECRET"):
        Settings(
            app_env="production",
            session_secret="",
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'prod.db'}",
        )


def test_token_tampering_and_expiry_rejected() -> None:
    """Verify HMAC signature check and TTL expiration enforcement."""
    svc = SessionTokenService(secret="unit-test-secret-32-characters-min", ttl_seconds=60)
    token, _ = svc.issue_token("SES-123", now_epoch=1_000)

    claims = svc.verify_token(token, now_epoch=1_030)
    assert claims.session_id == "SES-123"

    tampered = token[:-4] + "AAAA"
    with pytest.raises(DomainError) as sig_exc:
        svc.verify_token(tampered, now_epoch=1_030)
    assert sig_exc.value.status_code == 401
    assert sig_exc.value.error_code == "INVALID_SESSION"

    with pytest.raises(DomainError) as exp_exc:
        svc.verify_token(token, now_epoch=1_061)
    assert exp_exc.value.status_code == 401
    assert exp_exc.value.error_code == "SESSION_EXPIRED"


def test_protected_routes_reject_unauthenticated_and_revoked_sessions(tmp_path: Path) -> None:
    """Verify 401 on missing token, HttpOnly cookie flow, and logout token revocation."""
    settings = _make_settings(tmp_path / "auth_flow.db", pin="9512")
    with TestClient(create_app(settings)) as client:
        # Protected endpoints reject unauthenticated callers.
        assert client.get("/api/v1/inventory").status_code == 401
        assert client.get("/api/v1/orders").status_code == 401
        assert client.get("/api/v1/auth/session").status_code == 401
        assert (
            client.post("/api/v1/orders/ORD-2026-103/retry-receipt").status_code == 401
        )

        # Create session -> sets HttpOnly cookie and returns Bearer token.
        r_create = client.post(
            "/api/v1/auth/session",
            json={"role": "SHOP_OWNER", "mode": "SHOWROOM", "pin": "9512"},
        )
        assert r_create.status_code == 200
        data = r_create.json()
        assert data["owner_verified"] is True
        assert "shilpvani_session" in r_create.cookies
        token = data["session_token"]

        # Cookie authenticates subsequent requests cleanly.
        assert client.get("/api/v1/auth/session").status_code == 200

        # Dropping role below SHOP_OWNER clears owner_verified immediately.
        r_drop = client.post("/api/v1/auth/role", json={"role": "SALESPERSON"})
        assert r_drop.status_code == 200
        assert r_drop.json()["owner_verified"] is False

        # Logout revokes server session so even retained Bearer token is rejected.
        r_logout = client.post("/api/v1/auth/logout")
        assert r_logout.status_code == 200

        r_after = client.get(
            "/api/v1/inventory",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_after.status_code == 401
        assert r_after.json()["error_code"] == "SESSION_REVOKED"


def test_role_spoofing_supervisor_permissions_and_cross_session_ownership(
    tmp_path: Path,
) -> None:
    """Verify header spoofing fails, supervisor cannot mutate orders, and draft isolation holds."""
    settings = _make_settings(tmp_path / "ownership.db", pin="6420")
    app = create_app(settings)
    with TestClient(app) as client:
        # Session A: Salesperson owns draft DRF-A1.
        r_a = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"})
        a_data = r_a.json()
        a_headers = {"Authorization": f"Bearer {a_data['session_token']}"}
        session_a = app.state.session_manager.get_session(a_data["session_id"])
        assert session_a is not None
        draft = QuotingService().calculate_quote(
            deity_name="Ganesha",
            size_inches=24.0,
            marble_type="Makrana Albeta",
            intricacy_tier=IntricacyTier.STANDARD,
            discount_pct=10.0,
            draft_id="DRF-A1",
        )
        session_a.set_draft(draft)

        # Spoofing X-ShilpVani-Role: SHOP_OWNER on a SALESPERSON token is blocked.
        r_spoof = client.post(
            "/api/v1/orders/DRF-A1/approval",
            headers={**a_headers, "X-ShilpVani-Role": "SHOP_OWNER"},
            json={"decision": "APPROVE", "pin": "6420"},
        )
        assert r_spoof.status_code == 403
        assert r_spoof.json()["error_code"] == "ROLE_MISMATCH"

        # Session B: Supervisor cannot edit customer details or retry WhatsApp receipts.
        r_b = client.post("/api/v1/auth/session", json={"role": "SUPERVISOR"})
        b_token = r_b.json()["session_token"]
        b_headers = {"Authorization": f"Bearer {b_token}"}
        r_sup_edit = client.patch(
            "/api/v1/orders/ORD-2026-103/customer",
            headers=b_headers,
            json={"customer_name": "Test", "customer_phone": "+919829012345"},
        )
        assert r_sup_edit.status_code == 403
        assert r_sup_edit.json()["error_code"] == "ROLE_FORBIDDEN"

        # Session C: Another SHOP_OWNER with valid PIN cannot approve Session A's draft.
        r_c = client.post(
            "/api/v1/auth/session",
            json={"role": "SHOP_OWNER", "pin": "6420"},
        )
        c_headers = {"Authorization": f"Bearer {r_c.json()['session_token']}"}
        r_hijack = client.post(
            "/api/v1/orders/DRF-A1/approval",
            headers=c_headers,
            json={"decision": "APPROVE", "pin": "6420"},
        )
        assert r_hijack.status_code == 403
        assert r_hijack.json()["error_code"] == "RESOURCE_OWNERSHIP_DENIED"


def test_session_pruning_and_ws_pin_approval_quote_hash_guard(tmp_path: Path) -> None:
    """Verify expired session pruning and WS PIN_APPROVAL quote_hash mismatch protection."""
    import json

    settings = _make_settings(tmp_path / "ws_pin.db", pin="6420")
    app = create_app(settings)
    with TestClient(app) as client:
        # Expired session gets pruned when a new session is created.
        stale = app.state.session_manager.create_session(
            session_id="SES-STALE",
            expires_at_epoch=1,
        )
        assert stale.is_session_expired() is True
        fresh_resp = client.post("/api/v1/auth/session", json={"role": "SHOP_OWNER", "pin": "6420"})
        assert fresh_resp.status_code == 200
        assert app.state.session_manager.get_session("SES-STALE") is None

        fresh_data = fresh_resp.json()
        session = app.state.session_manager.get_session(fresh_data["session_id"])
        assert session is not None
        draft = QuotingService().calculate_quote(
            deity_name="Ganesha",
            size_inches=30.0,
            marble_type="Makrana Albeta",
            discount_pct=10.0,
            draft_id="DRF-WS-PIN",
        )
        session.set_draft(draft)

        with client.websocket_connect(f"/ws/live?token={fresh_data['session_token']}") as ws:
            # Stale quote_hash rejected.
            ws.send_json(
                {
                    "type": "PIN_APPROVAL",
                    "payload": {
                        "draft_id": "DRF-WS-PIN",
                        "decision": "APPROVE",
                        "pin": "6420",
                        "quote_hash": "stale-hash",
                    },
                }
            )
            err = json.loads(ws.receive_text())
            assert err["type"] == "ERROR"
            assert err["payload"]["error_code"] == "QUOTE_HASH_MISMATCH"

            # Matching quote_hash resolves cleanly.
            ws.send_json(
                {
                    "type": "PIN_APPROVAL",
                    "payload": {
                        "draft_id": "DRF-WS-PIN",
                        "decision": "APPROVE",
                        "pin": "6420",
                        "quote_hash": draft.quote_hash,
                    },
                }
            )
            resolved = json.loads(ws.receive_text())
            assert resolved["type"] == "APPROVAL_RESOLVED"
            assert resolved["payload"]["approval_status"] == "OWNER_APPROVED"
            assert resolved["payload"]["resolution_source"] == "PIN_FALLBACK"
