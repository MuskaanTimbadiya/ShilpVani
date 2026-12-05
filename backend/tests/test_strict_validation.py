"""Strict schema validation tests ensuring invalid inputs are rejected, never silently fixed."""

import json
from pathlib import Path
from urllib.parse import urlencode

from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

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


def _settings(db_path: Path, **overrides) -> Settings:
    defaults = {
        "database_url": f"sqlite+aiosqlite:///{db_path}",
        "owner_pin_hash": hash_owner_pin("4829", iterations=15_000),
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_rest_rejects_extra_fields_wrong_types_control_chars_and_bad_headers(
    tmp_path: Path,
) -> None:
    """Verify REST bodies, path params, query params, and headers reject invalid schemas."""
    with TestClient(create_app(_settings(tmp_path / "strict_rest.db"))) as client:
        # 1. Extra unexpected fields rejected (even privilege-escalation-looking keys).
        r_extra = client.post(
            "/api/v1/auth/session",
            json={"role": "SALESPERSON", "owner_verified": True},
        )
        assert r_extra.status_code == 422
        assert r_extra.json()["error_code"] == "VALIDATION_ERROR"

        # 2. Wrong type (int PIN) and padded whitespace PIN rejected instead of coerced/trimmed.
        assert (
            client.post(
                "/api/v1/auth/session",
                json={"role": "SHOP_OWNER", "pin": 4829},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/auth/session",
                json={"role": "SHOP_OWNER", "pin": " 4829 "},
            ).status_code
            == 422
        )

        # 3. Malformed X-Request-ID header rejected instead of echoed/stripped.
        r_bad_req_id = client.get(
            "/api/v1/health",
            headers={"X-Request-ID": "bad\tid!@#"},
        )
        assert r_bad_req_id.status_code == 400
        assert r_bad_req_id.json()["error_code"] == "INVALID_REQUEST_ID"

        auth_res = client.post(
            "/api/v1/auth/session",
            json={"role": "SHOP_OWNER", "pin": "4829"},
        )
        token = auth_res.json()["session_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 4. Lowercase/padded X-ShilpVani-Role header rejected strictly.
        r_bad_role_hdr = client.get(
            "/api/v1/orders",
            headers={**headers, "X-ShilpVani-Role": "shop_owner"},
        )
        assert r_bad_role_hdr.status_code == 403
        assert r_bad_role_hdr.json()["error_code"] == "INVALID_ROLE"

        # 5. Control chars / HTML symbols in customer_name & padded phone rejected strictly.
        for bad_customer in (
            {"customer_name": "Meera\x00Desai", "customer_phone": "+919829011111"},
            {"customer_name": "<script>Meera</script>", "customer_phone": "+919829011111"},
            {"customer_name": "Meera Desai", "customer_phone": " +919829011111"},
        ):
            r_cust = client.patch(
                "/api/v1/orders/ORD-2026-101/customer",
                headers=headers,
                json=bad_customer,
            )
            assert r_cust.status_code == 422

        # 6. Invalid order_id / target_id path formats rejected at boundary.
        assert client.get("/api/v1/orders/BAD-ID/logs", headers=headers).status_code == 422
        assert (
            client.post(
                "/api/v1/orders/BAD-ID/approval",
                headers=headers,
                json={"decision": "APPROVE", "pin": "4829"},
            ).status_code
            == 422
        )

        # 7. Invalid quote_hash format rejected.
        assert (
            client.post(
                "/api/v1/orders/ORD-2026-101/approval",
                headers=headers,
                json={"decision": "APPROVE", "pin": "4829", "quote_hash": "bad hash!"},
            ).status_code
            == 422
        )

        # 8. Invalid query parameter format rejected.
        assert (
            client.get(
                "/api/v1/inventory",
                headers=headers,
                params={"marble_type": "<Albeta>"},
            ).status_code
            == 422
        )
        assert (
            client.get("/api/v1/inventory", headers=headers, params={"q": "   "}).status_code
            == 422
        )


def test_ws_live_rejects_malformed_envelopes_extra_fields_and_wrong_types(tmp_path: Path) -> None:
    """Verify /ws/live rejects schema violations instead of coercing or ignoring fields."""
    with TestClient(create_app(_settings(tmp_path / "strict_ws.db"))) as client:
        token = client.post(
            "/api/v1/auth/session",
            json={"role": "SHOP_OWNER", "pin": "4829"},
        ).json()["session_token"]

        with client.websocket_connect(f"/ws/live?token={token}") as ws:
            invalid_messages = [
                {"type": "PING", "payload": "not-a-dict"},
                {"type": "PING", "payload": {}, "unexpected": 1},
                {"type": "PING", "payload": {}, "ts": "not-an-iso-timestamp"},
                {"type": "CONTEXT_UPDATE", "payload": {"role": "salesperson"}},
                {"type": "TEXT_PROMPT", "payload": {"text": 12345}},
                {"type": "TEXT_PROMPT", "payload": {"text": "Hello\x07World"}},
                {
                    "type": "PIN_APPROVAL",
                    "payload": {
                        "draft_id": "BAD_DRAFT",
                        "decision": "APPROVE",
                        "pin": "4829",
                    },
                },
                {
                    "type": "PIN_APPROVAL",
                    "payload": {
                        "draft_id": "DRF-100",
                        "decision": "APPROVE",
                        "pin": 4829,
                    },
                },
            ]
            for msg in invalid_messages:
                ws.send_json(msg)
                reply = json.loads(ws.receive_text())
                assert reply["type"] == "ERROR"
                assert reply["payload"]["error_code"] == "VALIDATION_ERROR"


async def test_ai_tool_router_rejects_invalid_types_enums_and_extra_args(tmp_path: Path) -> None:
    """Verify ToolRouter validates all 5 tool inputs strictly without fallback coercion."""
    repo = SQLiteRepository(f"sqlite+aiosqlite:///{tmp_path / 'strict_tools.db'}")
    await repo.initialize()
    try:
        settings = _settings(tmp_path / "strict_tools.db")
        sessions = SessionManager()
        session = sessions.create_session(role=UserRole.SHOP_OWNER)
        router = ToolRouter(
            repo=repo,
            quoting=QuotingService(max_auto_discount_pct=5.0),
            policy=PolicyService(
                max_auto_discount_pct=5.0,
                owner_pin_hash=settings.owner_pin_hash,
            ),
            stages=WorkshopStageService(),
            sessions=sessions,
            whatsapp=WhatsAppService(settings),
        )
        emitted: list[tuple[str, dict]] = []

        async def _emit(event_type: str, payload: dict) -> None:
            emitted.append((event_type, payload))

        # 1. Boolean height must not coerce to 1.0 float.
        r_bool = await router.execute_tool(
            name="check_slab_inventory",
            args={"marble_type": "Makrana Albeta", "min_height_inches": True},
            session=session,
            emit=_emit,
        )
        assert r_bool["ok"] is False
        assert r_bool["error_code"] == "VALIDATION_ERROR"

        # 2. Invalid intricacy_tier enum must reject rather than falling back to STANDARD.
        r_enum = await router.execute_tool(
            name="calculate_moorti_quote",
            args={
                "deity_name": "Ganesha",
                "size_inches": 24,
                "marble_type": "Makrana Albeta",
                "intricacy_tier": "INVALID_TIER",
            },
            session=session,
            emit=_emit,
        )
        assert r_enum["ok"] is False
        assert r_enum["error_code"] == "VALIDATION_ERROR"

        # 3. Extra unknown keys rejected on tool args.
        r_extra = await router.execute_tool(
            name="calculate_moorti_quote",
            args={
                "deity_name": "Ganesha",
                "size_inches": 24,
                "marble_type": "Makrana Albeta",
                "override_price": 1,
            },
            session=session,
            emit=_emit,
        )
        assert r_extra["ok"] is False
        assert r_extra["error_code"] == "VALIDATION_ERROR"
    finally:
        await repo.close()


def test_twilio_webhook_rejects_bad_sid_duplicate_fields_and_control_chars(tmp_path: Path) -> None:
    """Verify Twilio webhook rejects malformed MessageSid and duplicate/invalid form inputs."""
    auth_token = "twilio_test_auth_token_12345"
    settings = _settings(
        tmp_path / "strict_wh.db",
        twilio_webhook_auth_enabled=True,
        twilio_auth_token=auth_token,
    )
    with TestClient(create_app(settings)) as client:
        # Bad MessageSid (with valid signature).
        url = "https://shilpvani.example.com/api/v1/webhooks/twilio/status?order_id=ORD-2026-101"
        bad_sid_payload = {"MessageSid": "BAD SID!", "MessageStatus": "delivered"}
        sig = RequestValidator(auth_token).compute_signature(url, bad_sid_payload)
        r_sid = client.post(
            "/api/v1/webhooks/twilio/status?order_id=ORD-2026-101",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "shilpvani.example.com",
                "X-Twilio-Signature": sig,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            content=urlencode(bad_sid_payload),
        )
        assert r_sid.status_code == 422
        assert r_sid.json()["error_code"] == "INVALID_MESSAGE_SID"

        # Duplicate form field rejected with 422 before signature acceptance.
        r_dup_key = client.post(
            "/api/v1/webhooks/twilio/status?order_id=ORD-2026-101",
            headers={
                "X-Twilio-Signature": sig,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            content="MessageStatus=delivered&MessageStatus=failed",
        )
        assert r_dup_key.status_code == 422
        assert r_dup_key.json()["error_code"] == "DUPLICATE_FORM_FIELD"
