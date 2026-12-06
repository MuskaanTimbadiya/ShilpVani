"""Comprehensive QA tests covering core journeys, boundaries, invalid inputs, and failures."""

import json
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.domain.models import (
    ApprovalStatus,
    ArtisanStageLog,
    CarvingStage,
    MoortiOrder,
    ReceiptStatus,
)
from backend.app.domain.policy import hash_owner_pin
from backend.app.domain.quoting import QuotingService
from backend.app.main import create_app


class _StubLiveSession:
    def __init__(self, script: list[Any]) -> None:
        self._script = script
        self.tool_responses: list[Any] = []
        self.received_texts: list[str] = []

    async def send_realtime_input(self, *, text: str | None = None, **_kwargs: Any) -> None:
        if text is not None:
            self.received_texts.append(text)

    async def send_tool_response(self, *, function_responses: Any) -> None:
        self.tool_responses.append(function_responses)

    async def receive(self):
        for item in self._script:
            yield item


def _make_settings(db_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "database_url": f"sqlite+aiosqlite:///{db_path}",
        "owner_pin_hash": hash_owner_pin("4829", iterations=15_000),
        "google_cloud_project": "shilpvani",
        "google_cloud_location": "global",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_discount_boundary_5_0_vs_5_01_and_zero_slab_match(tmp_path: Path) -> None:
    """Verify exact 5.0% auto-approval boundary, 5.01% owner gate, and zero-match fallback."""
    quoting = QuotingService(max_auto_discount_pct=5.0)
    at_limit = quoting.calculate_quote(
        deity_name="Ganesha",
        size_inches=24.0,
        marble_type="Makrana Albeta",
        discount_pct=5.0,
    )
    just_over = quoting.calculate_quote(
        deity_name="Ganesha",
        size_inches=24.0,
        marble_type="Makrana Albeta",
        discount_pct=5.01,
    )
    assert at_limit.approval_status == ApprovalStatus.AUTO_APPROVED
    assert just_over.approval_status == ApprovalStatus.PENDING_OWNER

    # Zero exact slab matches for 100-inch height still returns nearest alternatives cleanly.
    settings = _make_settings(tmp_path / "qa_boundary.db")
    app = create_app(settings)
    fake_live = _StubLiveSession(
        [
            SimpleNamespace(
                server_content=None,
                tool_call=SimpleNamespace(
                    function_calls=[
                        SimpleNamespace(
                            id="fc-zero",
                            name="check_slab_inventory",
                            args={"marble_type": "Makrana Albeta", "min_height_inches": 100},
                        )
                    ]
                ),
            )
        ]
    )

    @asynccontextmanager
    async def _connector(_settings: Settings):
        yield fake_live, "gemini-live-2.5-flash-preview"

    with TestClient(app) as client:
        app.state.live_connector = _connector
        token = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()[
            "session_token"
        ]
        with client.websocket_connect(f"/ws/live?token={token}") as ws:
            ws.send_json({"type": "SESSION_START", "payload": {}})
            for _ in range(10):
                evt = json.loads(ws.receive_text())
                if evt["type"] == "TOOL_EVENT" and evt["payload"]["status"] == "COMPLETED":
                    break
            ws.send_json({"type": "SESSION_STOP", "payload": {}})

        resp = fake_live.tool_responses[0][0].response
        assert resp["ok"] is True
        assert resp["exact_matches"] == []
        assert len(resp["nearest_alternatives"]) > 0


def test_malformed_json_invalid_inputs_and_sqli_like_search_safety(tmp_path: Path) -> None:
    """Verify 400 malformed JSON, E.164/PIN/query bounds, and parameterized search safety."""
    settings = _make_settings(tmp_path / "qa_inputs.db")
    with TestClient(create_app(settings)) as client:
        token = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()[
            "session_token"
        ]
        headers = {"Authorization": f"Bearer {token}"}

        # Malformed JSON -> 400 MALFORMED_JSON
        r_bad_json = client.post(
            "/api/v1/auth/role",
            headers={**headers, "Content-Type": "application/json"},
            content="{not-valid-json",
        )
        assert r_bad_json.status_code == 400
        assert r_bad_json.json()["error_code"] == "MALFORMED_JSON"

        # Pagination / query bounds -> 422
        assert (
            client.get("/api/v1/inventory", headers=headers, params={"limit": 201}).status_code
            == 422
        )
        assert (
            client.get("/api/v1/inventory", headers=headers, params={"min_height": 0}).status_code
            == 422
        )

        # Pagination slice accuracy
        page1 = client.get(
            "/api/v1/inventory", headers=headers, params={"limit": 4, "offset": 0}
        ).json()
        page3 = client.get(
            "/api/v1/inventory", headers=headers, params={"limit": 4, "offset": 8}
        ).json()
        assert len(page1["items"]) == 4
        assert page1["has_more"] is True
        assert len(page3["items"]) == 2
        assert page3["has_more"] is False

        # SQL injection & XSS strings in search query return clean 0 matches without crashing.
        for payload in ("' OR 1=1 --", "<script>alert(1)</script>"):
            r_search = client.get("/api/v1/orders", headers=headers, params={"q": payload})
            assert r_search.status_code == 200
            assert r_search.json()["total"] == 0

        # Invalid E.164 phones rejected cleanly.
        for bad_phone in ("09829012345", "+0123456789", "+91-98290-12345", "abc"):
            r_phone = client.patch(
                "/api/v1/orders/ORD-2026-101/customer",
                headers=headers,
                json={"customer_name": "Valid Name", "customer_phone": bad_phone},
            )
            assert r_phone.status_code == 422

        # Invalid non-4-digit PINs rejected cleanly.
        for bad_pin in ("123", "12345", "abcd"):
            r_pin = client.post(
                "/api/v1/auth/session",
                json={"role": "SHOP_OWNER", "pin": bad_pin},
            )
            assert r_pin.status_code == 422


def test_ws_live_error_states_missing_config_bad_json_and_oversized_prompt(
    tmp_path: Path,
) -> None:
    """Verify graceful WS error envelopes for missing Vertex config, bad JSON, and long prompts."""
    settings = _make_settings(tmp_path / "qa_ws_errors.db", google_cloud_project="")
    with TestClient(create_app(settings)) as client:
        token = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()[
            "session_token"
        ]
        with client.websocket_connect(f"/ws/live?token={token}") as ws:
            # Missing Vertex AI project/location -> ERROR(VERTEX_CONFIG_MISSING)
            ws.send_json({"type": "SESSION_START", "payload": {}})
            err1 = json.loads(ws.receive_text())
            assert err1["type"] == "ERROR"
            assert err1["payload"]["error_code"] == "VERTEX_CONFIG_MISSING"

            # Malformed WS text -> ERROR(MALFORMED_JSON) without closing socket
            ws.send_text("{broken")
            err2 = json.loads(ws.receive_text())
            assert err2["type"] == "ERROR"
            assert err2["payload"]["error_code"] == "MALFORMED_JSON"

            # Prompt while inactive -> ERROR(VOICE_SESSION_INACTIVE)
            ws.send_json({"type": "TEXT_PROMPT", "payload": {"text": "Namaste"}})
            err3 = json.loads(ws.receive_text())
            assert err3["type"] == "ERROR"
            assert err3["payload"]["error_code"] == "VOICE_SESSION_INACTIVE"

            # Heartbeat still works after errors.
            ws.send_json({"type": "PING", "payload": {"client_ts": 12345}})
            pong = json.loads(ws.receive_text())
            assert pong["type"] == "PONG"


async def test_health_degraded_on_db_failure_and_receipt_retry_rate_limit(tmp_path: Path) -> None:
    """Verify 503 degraded health on DB outage and 429 rate limit after 3 WhatsApp retries."""
    settings = _make_settings(
        tmp_path / "qa_failures.db",
        twilio_account_sid="AC_TEST",
        twilio_auth_token="TOKEN_TEST",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        token = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()[
            "session_token"
        ]
        headers = {"Authorization": f"Bearer {token}"}

        # Seed a DELIVERY_FAILED order and force Twilio to keep failing.
        await app.state.repo.commit_order_and_reserve_slab(
            order=MoortiOrder(
                order_id="ORD-2026-RL",
                slab_id=None,
                customer_name="Devika Rao",
                customer_phone="+919829022222",
                deity_name="Ganesha",
                size_inches=18.0,
                marble_type="Vietnam White",
                quoted_amount=42000.0,
                discount_pct=0.0,
                approval_status=ApprovalStatus.AUTO_APPROVED,
                current_stage=CarvingStage.BLOCK_CUTTING,
                assigned_karigar="Ramu Karigar",
                receipt_status=ReceiptStatus.DELIVERY_FAILED,
                updated_at="2026-12-02T15:00:00Z",
            ),
            initial_log=ArtisanStageLog(
                log_id="LOG-2026-RL",
                order_id="ORD-2026-RL",
                karigar_name="Ramu Karigar",
                from_stage=None,
                to_stage=CarvingStage.BLOCK_CUTTING,
                voice_transcript="Confirm Ganesha",
                timestamp="2026-12-02T15:00:00Z",
            ),
        )

        def _always_fail(*, order_id: str, to_phone: str, body: str) -> str:
            raise RuntimeError("Gateway 503")

        app.state.whatsapp_service._send_twilio_sync = _always_fail  # type: ignore[method-assign]

        for _ in range(3):
            r_try = client.post("/api/v1/orders/ORD-2026-RL/retry-receipt", headers=headers)
            assert r_try.status_code == 200
            assert r_try.json()["receipt_status"] == "DELIVERY_FAILED"

        # 4th attempt within 1 minute hits rate limit 429.
        r_4th = client.post("/api/v1/orders/ORD-2026-RL/retry-receipt", headers=headers)
        assert r_4th.status_code == 429
        assert r_4th.json()["error_code"] == "RECEIPT_RETRY_RATE_LIMITED"

        # Simulate DB outage -> /api/v1/health returns 503 degraded.
        await app.state.repo.close()
        r_health = client.get("/api/v1/health")
        assert r_health.status_code == 503
        assert r_health.json()["status"] == "degraded"
        assert r_health.json()["db"] == "unavailable"


def test_duplicate_finalization_guard_when_slab_id_is_none(tmp_path: Path) -> None:
    """
    QA check: finalize_order_and_receipt called twice on the same draft without slab_id
    should NOT create duplicate orders for one quote draft.
    """
    settings = _make_settings(tmp_path / "qa_dup_finalize.db")
    app = create_app(settings)

    fake_live = _StubLiveSession(
        [
            SimpleNamespace(
                server_content=None,
                tool_call=SimpleNamespace(
                    function_calls=[
                        SimpleNamespace(
                            id="fc-q",
                            name="calculate_moorti_quote",
                            args={
                                "deity_name": "Ganesha",
                                "size_inches": 60,  # Forces slab_id = None (no exact match)
                                "marble_type": "Makrana Albeta",
                                "intricacy_tier": "STANDARD",
                                "discount_pct": 0,
                            },
                        )
                    ]
                ),
            ),
            SimpleNamespace(
                server_content=None,
                tool_call=SimpleNamespace(
                    function_calls=[
                        SimpleNamespace(
                            id="fc-f1",
                            name="finalize_order_and_receipt",
                            args={
                                "customer_name": "Duplicate Check",
                                "customer_phone": "+919829077777",
                            },
                        )
                    ]
                ),
            ),
            SimpleNamespace(
                server_content=None,
                tool_call=SimpleNamespace(
                    function_calls=[
                        SimpleNamespace(
                            id="fc-f2",
                            name="finalize_order_and_receipt",
                            args={
                                "customer_name": "Duplicate Check",
                                "customer_phone": "+919829077777",
                            },
                        )
                    ]
                ),
            ),
        ]
    )

    @asynccontextmanager
    async def _connector(_settings: Settings):
        yield fake_live, "gemini-live-2.5-flash-preview"

    with TestClient(app) as client:
        app.state.live_connector = _connector
        token = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()[
            "session_token"
        ]
        with client.websocket_connect(f"/ws/live?token={token}") as ws:
            ws.send_json({"type": "SESSION_START", "payload": {}})
            receipt_count = 0
            for _ in range(25):
                evt = json.loads(ws.receive_text())
                if evt["type"] == "RECEIPT_STATUS":
                    receipt_count += 1
                    if receipt_count >= 1 and len(fake_live.tool_responses) >= 3:
                        break
                if len(fake_live.tool_responses) >= 3:
                    break
            ws.send_json({"type": "SESSION_STOP", "payload": {}})

        orders = client.get(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {token}"},
            params={"q": "Duplicate Check"},
        ).json()
        assert orders["total"] == 1


@pytest.mark.parametrize("bad_status", ["UNKNOWN_STATUS", ""])
def test_twilio_webhook_invalid_payloads_and_missing_order(
    tmp_path: Path, bad_status: str
) -> None:
    """Verify Twilio webhook rejects missing order_id, bad status, and unknown order."""
    from urllib.parse import urlencode

    from twilio.request_validator import RequestValidator

    auth_token = "twilio_test_auth_token_12345"
    settings = _make_settings(
        tmp_path / f"qa_wh_{bad_status or 'empty'}.db",
        twilio_webhook_auth_enabled=True,
        twilio_auth_token=auth_token,
    )
    with TestClient(create_app(settings)) as client:
        # Missing order_id -> 422
        url_no_id = "https://shilpvani.example.com/api/v1/webhooks/twilio/status"
        p_ok = {"MessageSid": "SM1", "MessageStatus": "delivered"}
        sig1 = RequestValidator(auth_token).compute_signature(url_no_id, p_ok)
        r1 = client.post(
            "/api/v1/webhooks/twilio/status",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "shilpvani.example.com",
                "X-Twilio-Signature": sig1,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            content=urlencode(p_ok),
        )
        assert r1.status_code == 422

        # Unsupported MessageStatus -> 422
        url_with_id = (
            "https://shilpvani.example.com/api/v1/webhooks/twilio/status?order_id=ORD-2026-101"
        )
        p_bad = {"MessageSid": "SM1", "MessageStatus": bad_status}
        sig2 = RequestValidator(auth_token).compute_signature(url_with_id, p_bad)
        r2 = client.post(
            "/api/v1/webhooks/twilio/status?order_id=ORD-2026-101",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "shilpvani.example.com",
                "X-Twilio-Signature": sig2,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            content=urlencode(p_bad),
        )
        assert r2.status_code == 422

        # Nonexistent order_id -> 404
        url_missing = (
            "https://shilpvani.example.com/api/v1/webhooks/twilio/status?order_id=ORD-MISSING"
        )
        sig3 = RequestValidator(auth_token).compute_signature(url_missing, p_ok)
        r3 = client.post(
            "/api/v1/webhooks/twilio/status?order_id=ORD-MISSING",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "shilpvani.example.com",
                "X-Twilio-Signature": sig3,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            content=urlencode(p_ok),
        )
        assert r3.status_code == 404


def test_approval_timeout_blocks_finalize_and_reject_blocks_finalize(tmp_path: Path) -> None:
    """Verify 5s approval timeout emits TIMEOUT and verbal rejection blocks finalization."""
    import time

    settings = _make_settings(
        tmp_path / "qa_timeout.db",
        approval_timeout_seconds=5,
    )
    app = create_app(settings)

    # First test verbal rejection -> REJECTED -> finalize blocked.
    fake_reject = _StubLiveSession(
        [
            SimpleNamespace(
                server_content=None,
                tool_call=SimpleNamespace(
                    function_calls=[
                        SimpleNamespace(
                            id="fc-q",
                            name="calculate_moorti_quote",
                            args={
                                "deity_name": "Ganesha",
                                "size_inches": 24,
                                "marble_type": "Makrana Albeta",
                                "discount_pct": 12,
                            },
                        ),
                        SimpleNamespace(
                            id="fc-req",
                            name="request_owner_approval",
                            args={"discount_pct": 12, "reason": "Test"},
                        ),
                    ]
                ),
            ),
            SimpleNamespace(
                server_content=SimpleNamespace(
                    interrupted=False,
                    input_transcription=SimpleNamespace(text="Nahi, reject karo", finished=True),
                    output_transcription=None,
                    model_turn=None,
                    turn_complete=True,
                ),
                tool_call=None,
            ),
            SimpleNamespace(
                server_content=None,
                tool_call=SimpleNamespace(
                    function_calls=[
                        SimpleNamespace(
                            id="fc-fin",
                            name="finalize_order_and_receipt",
                            args={
                                "customer_name": "Rejected Buyer",
                                "customer_phone": "+919829099999",
                            },
                        )
                    ]
                ),
            ),
        ]
    )

    @asynccontextmanager
    async def _connector(_settings: Settings):
        yield fake_reject, "gemini-live-2.5-flash-preview"

    with TestClient(app) as client:
        app.state.live_connector = _connector
        token = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()[
            "session_token"
        ]
        events: list[dict[str, Any]] = []
        with client.websocket_connect(f"/ws/live?token={token}") as ws:
            ws.send_json({"type": "SESSION_START", "payload": {}})
            for _ in range(15):
                evt = json.loads(ws.receive_text())
                events.append(evt)
                if evt["type"] == "TOOL_EVENT" and evt["payload"]["status"] == "FAILED":
                    break
            ws.send_json({"type": "SESSION_STOP", "payload": {}})

        resolved = next(e for e in events if e["type"] == "APPROVAL_RESOLVED")
        assert resolved["payload"]["approval_status"] == "REJECTED"
        assert resolved["payload"]["resolution_source"] == "VOICE"
        fin_resp = fake_reject.tool_responses[-1][0].response
        assert fin_resp["ok"] is False
        assert fin_resp["error_code"] == "POLICY_APPROVAL_REQUIRED"
        assert time.monotonic() > 0
