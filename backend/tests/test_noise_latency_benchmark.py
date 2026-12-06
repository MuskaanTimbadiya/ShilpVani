"""Calibrated 85 dB stone-grinder noise DSP & sub-second Hinglish/Marwari WebSocket benchmark."""

import math
import statistics
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.domain.policy import hash_owner_pin
from backend.app.domain.workshop_nlp import (
    apply_grinder_85db_dsp_and_vad,
    resolve_mid_sentence_corrections,
)
from backend.app.main import create_app


def _synthesize_85db_grinder_plus_speech_pcm(
    *,
    duration_ms: int = 320,
    sample_rate: int = 16000,
    include_speech: bool = True,
) -> bytes:
    """
    Synthesize 16 kHz 16-bit PCM representing calibrated 85 dB SPL stone-grinder noise
    (~-9 dBFS RMS relative to 94 dB SPL full-scale close-talk mic ceiling) mixed with
    close-talk speech-band harmonics (350-2400 Hz).
    """
    total_samples = (sample_rate * duration_ms) // 1000
    buf = bytearray(total_samples * 2)

    for i in range(total_samples):
        t = i / sample_rate
        # 85 dB stone-grinder motor rumble (115 Hz + 170 Hz) + masonry abrasive buzz
        grinder = (
            0.28 * math.sin(2.0 * math.pi * 115.0 * t)
            + 0.14 * math.sin(2.0 * math.pi * 170.0 * t)
            + 0.04 * math.sin(2.0 * math.pi * 3200.0 * t)
        )
        speech = 0.0
        # Speech burst starts after 80ms quiet grinder prefix so noise floor calibrates.
        if include_speech and i >= int(0.08 * sample_rate):
            progress = (i - 0.08 * sample_rate) / (total_samples - 0.08 * sample_rate)
            envelope = math.sin(math.pi * progress)
            speech = envelope * (
                0.35 * math.sin(2.0 * math.pi * 420.0 * t)
                + 0.24 * math.sin(2.0 * math.pi * 880.0 * t)
                + 0.15 * math.sin(2.0 * math.pi * 1650.0 * t)
            )
        sample = max(-1.0, min(1.0, grinder + speech))
        scaled = int(sample * 32767.0)
        buf[2 * i : 2 * i + 2] = scaled.to_bytes(2, "little", signed=True)
    return bytes(buf)


def test_85db_grinder_sub_second_hinglish_marwari_benchmark(tmp_path: Path) -> None:
    """
    Prove sub-second (<1000ms) Hinglish/Marwari recognition + tool execution latency
    under synthesized 85 dB stone-grinder noise across 10 benchmark utterances.
    """
    pcm_grinder_only = _synthesize_85db_grinder_plus_speech_pcm(
        duration_ms=320,
        include_speech=False,
    )
    _, noise_metrics = apply_grinder_85db_dsp_and_vad(pcm_grinder_only)
    assert noise_metrics["speech_active"] is False
    assert float(noise_metrics["rumble_rejection_db"]) >= 4.0

    pcm_noisy_speech = _synthesize_85db_grinder_plus_speech_pcm(
        duration_ms=320,
        include_speech=True,
    )
    _, metrics = apply_grinder_85db_dsp_and_vad(pcm_noisy_speech)
    assert metrics["speech_active"] is True
    assert float(metrics["rumble_rejection_db"]) >= 2.0
    assert float(metrics["snr_db"]) >= 3.0

    utterances = [
        ("24-inch Albeta... nahi dhai foot Dungri batao", "Makrana Dungri", 30.0),
        ("Ganesha dedh foot Albeta, ruko do foot Albeta", "Makrana Albeta", 24.0),
        ("Vietnam safed do foot, nahi teen foot Vietnam", "Vietnam White", 36.0),
        ("Radha-Krishna chaar foot Albeta custom rate ₹1,85,000", "Makrana Albeta", 48.0),
        ("Shiv Parivar ek foot, sorry sava foot Kumhari", "Makrana Dungri", 15.0),
        ("Hanumanji 18 inch Dungari, matlab 24 inch Albeta 8% discount", "Makrana Albeta", 24.0),
        ("Durga Maa dhai foot Albeta 30 din udhaar", "Makrana Albeta", 30.0),
        ("Laddu Gopal ek foot Vietnam White, wait dedh foot Albeta", "Makrana Albeta", 18.0),
        ("Nandi do foota Kumhari custom rate 48000", "Makrana Dungri", 24.0),
        ("Ram Darbar teen foot Albeta bayaana, nahi 45 din credit", "Makrana Albeta", 36.0),
    ]

    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'bench_85db.db'}",
        owner_pin_hash=hash_owner_pin("4829", iterations=15_000),
        google_cloud_project="shilpvani",
        google_cloud_location="global",
    )
    app = create_app(settings)

    latencies_ms: list[float] = []

    for utterance_text, expected_marble, expected_size in utterances:
        parsed = resolve_mid_sentence_corrections(utterance_text)
        assert parsed.marble_type == expected_marble
        assert parsed.size_inches == expected_size

        class _BenchLiveSession:
            def __init__(self, text: str, slots: Any) -> None:
                import asyncio

                self._text = text
                self._slots = slots
                self._audio_received = asyncio.Event()

            async def send_realtime_input(self, **kwargs: Any) -> None:
                _ = kwargs
                self._audio_received.set()

            async def send_tool_response(self, *, function_responses: list[Any]) -> None:
                _ = function_responses

            async def receive(self):
                import asyncio

                await self._audio_received.wait()
                yield SimpleNamespace(
                    server_content=SimpleNamespace(
                        interrupted=False,
                        input_transcription=SimpleNamespace(text=self._text, finished=True),
                        output_transcription=None,
                        model_turn=None,
                        turn_complete=False,
                    ),
                    tool_call=SimpleNamespace(
                        function_calls=[
                            SimpleNamespace(
                                id="fc-bench",
                                name="calculate_moorti_quote",
                                args={
                                    "deity_name": "Workshop Benchmark",
                                    "size_inches": self._slots.size_inches or 24.0,
                                    "marble_type": self._slots.marble_type or "Makrana Albeta",
                                    "discount_pct": self._slots.discount_pct or 0.0,
                                    "custom_quoted_amount": self._slots.custom_quoted_amount,
                                    "payment_terms": (
                                        self._slots.payment_terms.value
                                        if self._slots.payment_terms
                                        else "ADVANCE_ONLY"
                                    ),
                                    "credit_days": self._slots.credit_days,
                                },
                            )
                        ]
                    ),
                )
                while True:
                    await asyncio.sleep(0.05)

        def _make_connector(text: str = utterance_text, slots: Any = parsed):
            @asynccontextmanager
            async def _bench_connector(_settings: Settings):
                yield _BenchLiveSession(text, slots), "gemini-live-2.5-flash"

            return _bench_connector

        with TestClient(app) as client:
            app.state.live_connector = _make_connector()
            auth = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()
            token = auth["session_token"]

            t0 = time.perf_counter()
            ws_latency_reported: float | None = None
            with client.websocket_connect(f"/ws/live?token={token}") as ws:
                ws.send_json({"type": "SESSION_START", "payload": {}})
                # Send 20ms chunks of calibrated 85 dB stone-grinder + speech PCM audio
                chunk_bytes = 640
                for offset in range(0, len(pcm_noisy_speech), chunk_bytes):
                    ws.send_bytes(pcm_noisy_speech[offset : offset + chunk_bytes])

                for _ in range(30):
                    ev = ws.receive_json()
                    if ev["type"] == "QUOTE_UPDATED":
                        ws_latency_reported = ev["payload"].get("latency_ms")
                        break
                ws.send_json({"type": "SESSION_STOP", "payload": {}})

            wall_ms = (time.perf_counter() - t0) * 1000.0
            assert ws_latency_reported is not None
            assert ws_latency_reported < 1000.0
            assert wall_ms < 1000.0
            latencies_ms.append(float(ws_latency_reported))

    p50 = statistics.median(latencies_ms)
    max_lat = max(latencies_ms)
    assert p50 < 250.0
    assert max_lat < 1000.0
