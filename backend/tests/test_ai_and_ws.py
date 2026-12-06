"""Tests for Gemini Live fallback ladder, 5 voice tools, barge-in, and /ws/live relay."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from backend.app.ai.gemini_client import (
    connect_live_session_with_fallback,
    generate_content_with_fallback,
)
from backend.app.config import Settings
from backend.app.domain.models import ApprovalStatus, CarvingStage, DomainError
from backend.app.domain.policy import hash_owner_pin
from backend.app.main import create_app


class _FakeAsyncLiveSession:
    """Minimal async Gemini Live session stub for deterministic WebSocket testing."""

    def __init__(self, script: list[Any]) -> None:
        self._script = script
        self.received_audio: list[bytes] = []
        self.received_texts: list[str] = []
        self.tool_responses: list[Any] = []
        self._done = asyncio.Event()

    async def send_realtime_input(
        self,
        *,
        audio: Any = None,
        text: str | None = None,
        **_kwargs: Any,
    ) -> None:
        if audio is not None:
            self.received_audio.append(bytes(audio.data))
        if text is not None:
            self.received_texts.append(text)

    async def send_tool_response(self, *, function_responses: Any) -> None:
        self.tool_responses.append(function_responses)

    async def receive(self):
        for item in self._script:
            await asyncio.sleep(0.01)
            yield item
        await self._done.wait()


async def test_gemini_live_fallback_ladder_handles_503_and_429() -> None:
    """Verify primary 503/429 falls back cleanly to secondary Vertex Live model."""
    attempted_models: list[str] = []
    seen_targets: list[tuple[str, str]] = []

    class _FakeClient:
        def __init__(self, project: str, location: str) -> None:
            seen_targets.append((project, location))
            self.aio = SimpleNamespace(live=SimpleNamespace(connect=self._connect))

        @asynccontextmanager
        async def _connect(self, *, model: str, config: Any):
            attempted_models.append(model)
            if model == "gemini-live-2.5-flash-native-audio":
                raise RuntimeError("503 UNAVAILABLE")
            yield "FAKE_LIVE_SESSION"

    settings = Settings(
        google_cloud_project="shilpvani",
        google_cloud_location="global",
        gemini_live_primary_model="gemini-live-2.5-flash-native-audio",
        gemini_live_fallback_models="gemini-live-2.5-flash-preview-native-audio-09-2025",
    )
    async with connect_live_session_with_fallback(
        settings,
        client_factory=lambda project, location: _FakeClient(project, location),
    ) as (session, active_model):
        assert session == "FAKE_LIVE_SESSION"
        assert active_model == "gemini-live-2.5-flash-preview-native-audio-09-2025"

    assert seen_targets == [("shilpvani", "global")]
    assert attempted_models == [
        "gemini-live-2.5-flash-native-audio",
        "gemini-live-2.5-flash-preview-native-audio-09-2025",
    ]


async def test_gemini_live_fallback_handles_ws_1008_model_not_found() -> None:
    """Verify Vertex WebSocket 1008 not-found errors fall back to gemini-live-2.5-flash."""
    attempted_models: list[str] = []

    class _1008FallbackClient:
        def __init__(self, project: str, location: str) -> None:
            self.aio = SimpleNamespace(live=SimpleNamespace(connect=self._connect))

        @asynccontextmanager
        async def _connect(self, *, model: str, config: Any):
            attempted_models.append(model)
            if model != "gemini-live-2.5-flash":
                # Simulate RFC 6455 123-byte truncated WebSocket 1008 close reason.
                raise RuntimeError(
                    "1008 None. Publisher model "
                    "`projects/shilpvani/locations/global/publishers/google/models/m` was not f"
                )
            yield "FAKE_GLOBAL_LIVE_SESSION"

    settings = Settings(
        google_cloud_project="shilpvani",
        google_cloud_location="global",
        gemini_live_primary_model="gemini-live-2.5-flash-preview",
        gemini_live_fallback_models="gemini-live-2.5-flash-native-audio",
    )
    async with connect_live_session_with_fallback(
        settings,
        client_factory=lambda project, location: _1008FallbackClient(project, location),
    ) as (session, active_model):
        assert session == "FAKE_GLOBAL_LIVE_SESSION"
        assert active_model == "gemini-live-2.5-flash"

    assert attempted_models == [
        "gemini-live-2.5-flash-preview",
        "gemini-live-2.5-flash-native-audio",
        "gemini-live-2.5-flash",
    ]


async def test_gemini_live_raises_503_when_all_models_unavailable() -> None:
    """Verify AI_ENGINE_UNAVAILABLE DomainError when every model fails with recoverable status."""

    class _Always429Client:
        def __init__(self, project: str, location: str) -> None:
            self.aio = SimpleNamespace(live=SimpleNamespace(connect=self._connect))

        @asynccontextmanager
        async def _connect(self, *, model: str, config: Any):
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
            yield  # pragma: no cover

    settings = Settings(google_cloud_project="shilpvani", google_cloud_location="global")
    with pytest.raises(DomainError) as exc_info:
        async with connect_live_session_with_fallback(
            settings,
            client_factory=lambda project, location: _Always429Client(project, location),
        ):
            pass
    assert exc_info.value.status_code == 503
    assert exc_info.value.error_code == "AI_ENGINE_UNAVAILABLE"


async def test_gemini_live_surfaces_missing_vertex_adc_credentials() -> None:
    """Verify missing Google Cloud ADC raises VERTEX_CREDENTIALS_MISSING safely."""
    from google.auth.exceptions import DefaultCredentialsError

    class _MissingAdcClient:
        def __init__(self, project: str, location: str) -> None:
            self.aio = SimpleNamespace(live=SimpleNamespace(connect=self._connect))

        @asynccontextmanager
        async def _connect(self, *, model: str, config: Any):
            raise DefaultCredentialsError("Your default credentials were not found.")
            yield  # pragma: no cover

    settings = Settings(google_cloud_project="shilpvani", google_cloud_location="global")
    with pytest.raises(DomainError) as exc_info:
        async with connect_live_session_with_fallback(
            settings,
            client_factory=lambda project, location: _MissingAdcClient(project, location),
        ):
            pass
    assert exc_info.value.status_code == 503
    assert exc_info.value.error_code == "VERTEX_CREDENTIALS_MISSING"
    assert "Application Default Credentials" in exc_info.value.message


async def test_gemini_live_surfaces_vertex_permission_denied() -> None:
    """Verify 403/PERMISSION_DENIED errors map cleanly to VERTEX_ACCESS_DENIED."""

    class _DeniedClient:
        def __init__(self, project: str, location: str) -> None:
            self.aio = SimpleNamespace(live=SimpleNamespace(connect=self._connect))

        @asynccontextmanager
        async def _connect(self, *, model: str, config: Any):
            raise RuntimeError("403 PERMISSION_DENIED on aiplatform.googleapis.com")
            yield  # pragma: no cover

    settings = Settings(google_cloud_project="shilpvani", google_cloud_location="global")
    with pytest.raises(DomainError) as exc_info:
        async with connect_live_session_with_fallback(
            settings,
            client_factory=lambda project, location: _DeniedClient(project, location),
        ):
            pass
    assert exc_info.value.status_code == 503
    assert exc_info.value.error_code == "VERTEX_ACCESS_DENIED"
    assert "Vertex AI" in exc_info.value.message


async def test_generate_content_fallback_ladder() -> None:
    """Verify standard generate_content_with_fallback steps through the 4-model ladder."""
    seen: list[str] = []

    class _FakeModels:
        async def generate_content(self, *, model: str, contents: Any, config: Any = None):
            seen.append(model)
            if model in ("gemini-3.6-flash", "gemini-3.1-flash-lite"):
                raise RuntimeError("503 UNAVAILABLE")
            return f"ok:{model}"

    client = SimpleNamespace(aio=SimpleNamespace(models=_FakeModels()))
    result = await generate_content_with_fallback(client, contents="hello")
    assert result == "ok:gemini-flash-latest"
    assert seen == ["gemini-3.6-flash", "gemini-3.1-flash-lite", "gemini-flash-latest"]


def test_ws_live_rejects_unauthenticated_connections(tmp_path: Path) -> None:
    """Verify /ws/live closes with 4401 when no session cookie or token is presented."""
    settings = Settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'ws_auth.db'}")
    with TestClient(create_app(settings)) as client:
        with pytest.raises(WebSocketDisconnect) as ws_exc:
            with client.websocket_connect("/ws/live"):
                pass
        assert ws_exc.value.code == 4401


def test_ws_live_journey_a_barge_in_owner_approval_and_finalize(tmp_path: Path) -> None:
    """Verify audio streaming, barge-in cutoff, 10% policy gate, spoken approval, and commit."""
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'ws_journey_a.db'}",
        owner_pin_hash=hash_owner_pin("4829", iterations=15_000),
        google_cloud_project="shilpvani",
        google_cloud_location="global",
    )
    app = create_app(settings)

    scripted_events = [
        # 1. Check slab inventory (NON_BLOCKING)
        SimpleNamespace(
            server_content=None,
            tool_call=SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="fc-1",
                        name="check_slab_inventory",
                        args={"marble_type": "Makrana Albeta", "min_height_inches": 24},
                    )
                ]
            ),
        ),
        # 2. Spoken AI audio frame followed by barge-in interruption
        SimpleNamespace(
            server_content=SimpleNamespace(
                interrupted=False,
                input_transcription=None,
                output_transcription=SimpleNamespace(
                    text="24-inch quote ready hai", finished=False
                ),
                model_turn=SimpleNamespace(
                    parts=[SimpleNamespace(inline_data=SimpleNamespace(data=b"\x01\x02\x03\x04"))]
                ),
                turn_complete=False,
            ),
            tool_call=None,
        ),
        SimpleNamespace(
            server_content=SimpleNamespace(
                interrupted=True,
                input_transcription=SimpleNamespace(
                    text="Nahi, 30-inch mein batao aur 10% discount", finished=True
                ),
                output_transcription=None,
                model_turn=None,
                turn_complete=True,
            ),
            tool_call=None,
        ),
        # 3. Recalculate 30-inch with 10% discount -> triggers PENDING_OWNER
        SimpleNamespace(
            server_content=None,
            tool_call=SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="fc-2",
                        name="calculate_moorti_quote",
                        args={
                            "deity_name": "Radha-Krishna",
                            "size_inches": 30,
                            "marble_type": "Makrana Albeta",
                            "intricacy_tier": "DETAILED",
                            "discount_pct": 10,
                        },
                    )
                ]
            ),
        ),
        # 4. Attempt premature finalize BEFORE owner approval -> must be BLOCKED by policy
        SimpleNamespace(
            server_content=None,
            tool_call=SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="fc-3",
                        name="finalize_order_and_receipt",
                        args={
                            "customer_name": "Suresh Mittal",
                            "customer_phone": "+919829088888",
                        },
                    )
                ]
            ),
        ),
        # 5. Request owner approval -> opens 30s gate
        SimpleNamespace(
            server_content=None,
            tool_call=SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="fc-4",
                        name="request_owner_approval",
                        args={"discount_pct": 10, "reason": "Bulk buyer"},
                    )
                ]
            ),
        ),
        # 6. Shop Owner speaks approval -> resolves gate
        SimpleNamespace(
            server_content=SimpleNamespace(
                interrupted=False,
                input_transcription=SimpleNamespace(
                    text="Haan, 10% approve kar do", finished=True
                ),
                output_transcription=None,
                model_turn=None,
                turn_complete=True,
            ),
            tool_call=None,
        ),
        # 7. Finalize after owner approval -> commits order & emits MOCK_SENT receipt
        SimpleNamespace(
            server_content=None,
            tool_call=SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="fc-5",
                        name="finalize_order_and_receipt",
                        args={
                            "customer_name": "Suresh Mittal",
                            "customer_phone": "+919829088888",
                        },
                    )
                ]
            ),
        ),
    ]
    fake_live = _FakeAsyncLiveSession(scripted_events)

    @asynccontextmanager
    async def _fake_connector(_settings: Settings):
        yield fake_live, "gemini-live-2.5-flash-preview"

    with TestClient(app) as client:
        app.state.live_connector = _fake_connector
        auth_resp = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"})
        token = auth_resp.json()["session_token"]

        collected_events: list[dict[str, Any]] = []
        collected_audio: list[bytes] = []

        with client.websocket_connect(f"/ws/live?token={token}") as ws:
            ws.send_json({"type": "SESSION_START", "payload": {}})
            ws.send_bytes(b"\x00\x01" * 160)

            for _ in range(40):
                msg = ws.receive()
                if msg.get("bytes") is not None:
                    collected_audio.append(msg["bytes"])
                elif msg.get("text") is not None:
                    import json

                    parsed = json.loads(msg["text"])
                    collected_events.append(parsed)
                    if parsed["type"] == "RECEIPT_STATUS":
                        break

            ws.send_json({"type": "SESSION_STOP", "payload": {}})

        event_types = [e["type"] for e in collected_events]
        assert "SESSION_READY" in event_types
        assert "AUDIO_INTERRUPTED" in event_types
        assert "APPROVAL_REQUIRED" in event_types
        assert "APPROVAL_RESOLVED" in event_types
        assert "QUOTE_UPDATED" in event_types
        assert "STAGE_UPDATED" in event_types
        assert "RECEIPT_STATUS" in event_types
        assert collected_audio == [b"\x01\x02\x03\x04"]
        assert len(fake_live.received_audio) == 1

        # Verify premature finalize (fc-3) was blocked by policy!
        premature = fake_live.tool_responses[2][0].response
        assert premature["ok"] is False
        assert premature["error_code"] == "POLICY_APPROVAL_REQUIRED"

        # Verify final order persisted with OWNER_APPROVED and MOCK_SENT.
        orders_resp = client.get(
            "/api/v1/orders",
            headers={"Authorization": f"Bearer {token}"},
            params={"q": "Suresh Mittal"},
        )
        assert orders_resp.status_code == 200
        saved = orders_resp.json()["items"][0]
        assert saved["discount_pct"] == 10.0
        assert saved["approval_status"] == ApprovalStatus.OWNER_APPROVED.value
        assert saved["receipt_status"] == "MOCK_SENT"


def test_ws_live_journey_b_karigar_stage_update(tmp_path: Path) -> None:
    """Verify voice update_karigar_stage transitions order sequentially and logs audit row."""
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'ws_journey_b.db'}",
        google_cloud_project="shilpvani",
        google_cloud_location="global",
    )
    app = create_app(settings)

    fake_live = _FakeAsyncLiveSession(
        [
            SimpleNamespace(
                server_content=None,
                tool_call=SimpleNamespace(
                    function_calls=[
                        SimpleNamespace(
                            id="fc-stage-1",
                            name="update_karigar_stage",
                            args={
                                "order_id": "ORD-2026-103",
                                "to_stage": "POLISHING",
                                "karigar_name": "Ramu Karigar",
                                "voice_transcript": "Ganesha order ko polishing stage pe dalo",
                            },
                        )
                    ]
                ),
            )
        ]
    )

    @asynccontextmanager
    async def _fake_connector(_settings: Settings):
        yield fake_live, "gemini-live-2.5-flash-preview"

    with TestClient(app) as client:
        app.state.live_connector = _fake_connector
        auth_resp = client.post(
            "/api/v1/auth/session",
            json={"role": "SUPERVISOR", "mode": "WORKSHOP"},
        )
        token = auth_resp.json()["session_token"]

        events: list[dict[str, Any]] = []
        with client.websocket_connect(f"/ws/live?token={token}") as ws:
            ws.send_json({"type": "SESSION_START", "payload": {}})
            for _ in range(10):
                import json

                parsed = json.loads(ws.receive_text())
                events.append(parsed)
                if parsed["type"] == "STAGE_UPDATED":
                    break
            ws.send_json({"type": "SESSION_STOP", "payload": {}})

        stage_event = next(e for e in events if e["type"] == "STAGE_UPDATED")
        assert stage_event["payload"]["order_id"] == "ORD-2026-103"
        assert stage_event["payload"]["from_stage"] == CarvingStage.FINE_DETAILING.value
        assert stage_event["payload"]["to_stage"] == CarvingStage.POLISHING.value

        logs_resp = client.get(
            "/api/v1/orders/ORD-2026-103/logs",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert logs_resp.status_code == 200
        assert logs_resp.json()["total"] == 2
        assert logs_resp.json()["items"][0]["to_stage"] == "POLISHING"
