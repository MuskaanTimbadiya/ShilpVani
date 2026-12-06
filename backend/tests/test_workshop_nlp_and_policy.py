"""Tests for Hinglish/Marwari lexicon, mid-sentence correction, and custom-price/credit gates."""

from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import aiosqlite
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.domain.models import CarvingStage, PaymentTerms
from backend.app.domain.policy import hash_owner_pin
from backend.app.domain.workshop_nlp import (
    normalize_marble_grade,
    normalize_stage,
    resolve_mid_sentence_corrections,
)
from backend.app.main import create_app


def test_hinglish_marwari_lexicon_and_mid_sentence_correction() -> None:
    """Verify Marwari size/grade/stage aliases and mid-sentence self-correction overrides."""
    assert normalize_marble_grade("Albeta") == "Makrana Albeta"
    assert normalize_marble_grade("Kumhari") == "Makrana Dungri"
    assert normalize_marble_grade("safed vietnam") == "Vietnam White"

    assert normalize_stage("ghisai") == CarvingStage.POLISHING
    assert normalize_stage("naqqashi netra khulai") == CarvingStage.FINE_DETAILING
    assert normalize_stage("katai") == CarvingStage.BLOCK_CUTTING

    parsed = resolve_mid_sentence_corrections(
        "24-inch Albeta Radha-Krishna batao, nahi dhai foot Dungri pe "
        "custom rate ₹72,000 aur udhaar 30 din"
    )
    assert parsed.marble_type == "Makrana Dungri"
    assert parsed.size_inches == 30.0
    assert parsed.custom_quoted_amount == 72000.0
    assert parsed.payment_terms == PaymentTerms.CREDIT_UDHAAR
    assert parsed.credit_days == 30
    assert parsed.corrected_from_clauses == ["24-inch Albeta Radha-Krishna batao"]


def test_custom_pricing_and_credit_require_spoken_owner_approval(tmp_path: Path) -> None:
    """Block unapproved custom pricing/credit; unlock cleanly on Marwari spoken approval."""
    db_path = tmp_path / "custom_credit_ws.db"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        owner_pin_hash=hash_owner_pin("4829", iterations=15_000),
        google_cloud_project="shilpvani",
        google_cloud_location="global",
    )
    app = create_app(settings)

    class _FakeLive:
        def __init__(self, events: list[Any]) -> None:
            self._events = list(events)
            self.tool_responses: list[Any] = []

        async def send_realtime_input(self, **kwargs: Any) -> None:
            _ = kwargs

        async def send_tool_response(self, *, function_responses: list[Any]) -> None:
            self.tool_responses.extend(function_responses)

        async def receive(self):
            for ev in self._events:
                yield ev
            import asyncio

            while True:
                await asyncio.sleep(0.05)

    events = [
        # Mid-sentence corrected user transcript
        SimpleNamespace(
            server_content=SimpleNamespace(
                interrupted=False,
                input_transcription=SimpleNamespace(
                    text=(
                        "24-inch Albeta batao, nahi dhai foot Dungri custom rate 72000 "
                        "aur 30 din udhaar"
                    ),
                    finished=True,
                ),
                output_transcription=None,
                model_turn=None,
                turn_complete=False,
            ),
            tool_call=None,
        ),
        # Calculate quote with custom price (discount_pct=0) + 30-day credit -> PENDING_OWNER
        SimpleNamespace(
            server_content=None,
            tool_call=SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="fc-q1",
                        name="calculate_moorti_quote",
                        args={
                            "deity_name": "Radha-Krishna",
                            "size_inches": 30,
                            "marble_type": "Dungari",
                            "discount_pct": 0,
                            "custom_quoted_amount": 72000,
                            "payment_terms": "CREDIT_UDHAAR",
                            "credit_days": 30,
                        },
                    )
                ]
            ),
        ),
        # Attempt finalize BEFORE owner approval -> must be BLOCKED
        SimpleNamespace(
            server_content=None,
            tool_call=SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="fc-fin-early",
                        name="finalize_order_and_receipt",
                        args={
                            "customer_name": "Kishan Singh",
                            "customer_phone": "+919829055551",
                        },
                    )
                ]
            ),
        ),
        # Request owner approval
        SimpleNamespace(
            server_content=None,
            tool_call=SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="fc-req",
                        name="request_owner_approval",
                        args={
                            "discount_pct": 0,
                            "is_custom_pricing": True,
                            "custom_quoted_amount": 72000,
                            "payment_terms": "CREDIT_UDHAAR",
                            "credit_days": 30,
                            "reason": "Custom rate + 30 day udhaar for repeat temple trust",
                        },
                    )
                ]
            ),
        ),
        # Shop Owner confirms aloud in Marwari/Hinglish
        SimpleNamespace(
            server_content=SimpleNamespace(
                interrupted=False,
                input_transcription=SimpleNamespace(
                    text="Haan bhalay, manzoor hai credit pass kar do",
                    finished=True,
                ),
                output_transcription=None,
                model_turn=None,
                turn_complete=True,
            ),
            tool_call=None,
        ),
        # Finalize now succeeds and stores custom pricing + credit_days in SQLite
        SimpleNamespace(
            server_content=None,
            tool_call=SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="fc-fin-ok",
                        name="finalize_order_and_receipt",
                        args={
                            "customer_name": "Kishan Singh",
                            "customer_phone": "+919829055551",
                        },
                    )
                ]
            ),
        ),
    ]
    fake_live = _FakeLive(events)

    @asynccontextmanager
    async def _fake_connector(_settings: Settings):
        yield fake_live, "gemini-live-2.5-flash"

    with TestClient(app) as client:
        app.state.live_connector = _fake_connector
        auth = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()
        token = auth["session_token"]

        collected: list[dict[str, Any]] = []
        with client.websocket_connect(f"/ws/live?token={token}") as ws:
            ws.send_json({"type": "SESSION_START", "payload": {}})
            ws.send_json(
                {
                    "type": "TEXT_PROMPT",
                    "payload": {"text": "Calculate custom rate"},
                }
            )
            for _ in range(30):
                parsed = ws.receive_json()
                collected.append(parsed)
                if parsed["type"] == "RECEIPT_STATUS":
                    break
            ws.send_json({"type": "SESSION_STOP", "payload": {}})

    # Verify mid-sentence correction detection and latency measurement
    tx_finals = [e for e in collected if e["type"] == "TRANSCRIPT_FINAL"]
    assert any(e["payload"].get("correction_detected") is True for e in tx_finals)

    # Premature finalize blocked with POLICY_APPROVAL_REQUIRED
    resp_by_id = {r.id: r.response for r in fake_live.tool_responses}
    assert resp_by_id["fc-fin-early"]["ok"] is False
    assert resp_by_id["fc-fin-early"]["error_code"] == "POLICY_APPROVAL_REQUIRED"
    assert resp_by_id["fc-fin-ok"]["ok"] is True

    # Verify APPROVAL_REQUIRED & APPROVAL_RESOLVED events carried custom/credit metadata
    gate_ev = next(e for e in collected if e["type"] == "APPROVAL_REQUIRED")
    assert gate_ev["payload"]["is_custom_pricing"] is True
    assert gate_ev["payload"]["payment_terms"] == "CREDIT_UDHAAR"
    assert gate_ev["payload"]["credit_days"] == 30
    assert "CUSTOM_PRICING" in gate_ev["payload"]["approval_reasons"]
    assert "CREDIT_UDHAAR" in gate_ev["payload"]["approval_reasons"]

    res_ev = next(e for e in collected if e["type"] == "APPROVAL_RESOLVED")
    assert res_ev["payload"]["approval_status"] == "OWNER_APPROVED"
    assert res_ev["payload"]["resolution_source"] == "VOICE"

    # Raw DB trigger blocks direct unapproved custom-pricing / credit insert
    async def _check_db_trigger() -> None:
        async with aiosqlite.connect(str(db_path)) as conn:
            with pytest.raises(aiosqlite.IntegrityError):
                await conn.execute(
                    """
                    INSERT INTO moorti_orders (
                        order_id, slab_id, customer_name, customer_phone, deity_name,
                        size_inches, marble_type, quoted_amount, discount_pct,
                        is_custom_pricing, payment_terms, credit_days, approval_reasons,
                        approval_status, current_stage, assigned_karigar,
                        receipt_status, updated_at
                    ) VALUES (
                        'ORD-TEST-BLK', NULL, 'Test Buyer', '+919829000001', 'Ganesha',
                        24, 'Makrana Albeta', 50000, 0,
                        1, 'CREDIT_UDHAAR', 30, '["CUSTOM_PRICING","CREDIT_UDHAAR"]',
                        'AUTO_APPROVED', 'BLOCK_CUTTING', 'Mahesh Kumawat',
                        'NOT_SENT', '2026-12-06T07:30:00Z'
                    );
                    """
                )

    import asyncio

    asyncio.run(_check_db_trigger())


def test_live_voice_speech_config_and_local_voice_response_fallback(tmp_path: Path) -> None:
    """Verify Puck speech_config and dev local voice fallback returning audio + Hinglish reply."""
    from backend.app.ai.gemini_client import build_live_connect_config
    from backend.app.domain.models import DomainError

    cfg = build_live_connect_config(Settings(gemini_voice_name="Puck"))
    assert cfg.speech_config is not None
    assert cfg.speech_config.voice_config is not None
    assert cfg.speech_config.voice_config.prebuilt_voice_config is not None
    assert cfg.speech_config.voice_config.prebuilt_voice_config.voice_name == "Puck"

    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'local_voice.db'}",
        owner_pin_hash=hash_owner_pin("4829", iterations=15_000),
        google_cloud_project="shilpvani",
        enable_local_voice_fallback=True,
    )
    app = create_app(settings)

    @asynccontextmanager
    async def _no_adc_connector(_settings: Settings):
        raise DomainError(
            status_code=503,
            error_code="VERTEX_CREDENTIALS_MISSING",
            message="ADC missing",
        )
        yield  # pragma: no cover

    with TestClient(app) as client:
        app.state.live_connector = _no_adc_connector
        tok = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()[
            "session_token"
        ]
        saw_pcm_audio = False
        saw_assistant_reply = False
        saw_approval_gate = False
        saw_voice_unlock = False

        with client.websocket_connect(f"/ws/live?token={tok}") as ws:
            ws.send_json({"type": "SESSION_START", "payload": {}})
            # Send Hinglish/Marwari quote + custom rate + udhaar command
            ws.send_json(
                {
                    "type": "TEXT_PROMPT",
                    "payload": {
                        "text": (
                            "24-inch Albeta, nahi dhai foot Dungri Radha-Krishna "
                            "custom rate ₹72,000 aur 30 din udhaar batao"
                        )
                    },
                }
            )
            for _ in range(30):
                msg = ws.receive()
                if msg.get("bytes"):
                    saw_pcm_audio = True
                elif msg.get("text"):
                    import json

                    ev = json.loads(msg["text"])
                    if ev["type"] == "APPROVAL_REQUIRED":
                        saw_approval_gate = True
                    if (
                        ev["type"] == "TRANSCRIPT_FINAL"
                        and ev["payload"].get("speaker") == "ASSISTANT"
                        and "72,000" in ev["payload"].get("text", "")
                    ):
                        saw_assistant_reply = True
                        break

            # Now confirm via spoken owner approval and confirm unlock
            ws.send_json({"type": "TEXT_PROMPT", "payload": {"text": "Haan, manzoor hai"}})
            for _ in range(20):
                msg = ws.receive()
                if msg.get("text"):
                    import json

                    ev = json.loads(msg["text"])
                    if (
                        ev["type"] == "APPROVAL_RESOLVED"
                        and ev["payload"].get("approval_status") == "OWNER_APPROVED"
                    ):
                        saw_voice_unlock = True
                        break

            ws.send_json({"type": "SESSION_STOP", "payload": {}})

        assert saw_pcm_audio is True
        assert saw_approval_gate is True
        assert saw_assistant_reply is True
        assert saw_voice_unlock is True
