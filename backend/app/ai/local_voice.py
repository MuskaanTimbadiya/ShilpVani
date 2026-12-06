"""Local interactive voice fallback session when Vertex AI ADC is absent in development."""

from __future__ import annotations

import asyncio
import math
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

from backend.app.config import Settings
from backend.app.domain.models import PaymentTerms
from backend.app.domain.workshop_nlp import (
    apply_grinder_85db_dsp_and_vad,
    resolve_mid_sentence_corrections,
)

DEITY_ALIASES: tuple[tuple[str, str], ...] = (
    ("radha-krishna", "Radha-Krishna"),
    ("radha krishna", "Radha-Krishna"),
    ("shiv parivar", "Shiv Parivar"),
    ("durga maa", "Durga Maa"),
    ("ambe maa", "Durga Maa"),
    ("ganesha", "Ganesha"),
    ("ganpati", "Ganesha"),
    ("hanumanji", "Hanumanji"),
    ("hanuman", "Hanumanji"),
    ("laddu gopal", "Laddu Gopal"),
    ("ram darbar", "Ram Darbar"),
    ("nandi", "Nandi"),
)
ORDER_REF_RE = re.compile(r"\b(ORD-[A-Za-z0-9-]{2,40})\b", re.IGNORECASE)
PHONE_RE = re.compile(r"(\+91\d{10})")
KARIGAR_RE = re.compile(
    r"\b(Ramu(?:\s+Karigar)?|Mahesh\s+Kumawat|Suresh\s+Jangid|Ramesh\s+Shilpkar)\b",
    re.IGNORECASE,
)


def _synthesize_voice_cue_pcm(freq_hz: float = 523.25, duration_ms: int = 140) -> bytes:
    """Synthesize brief 24 kHz 16-bit PCM tone confirming active AI voice turn."""
    sample_rate = 24000
    n_samples = (sample_rate * duration_ms) // 1000
    buf = bytearray(n_samples * 2)
    for i in range(n_samples):
        env = math.sin(math.pi * (i / max(1, n_samples)))
        val = 0.14 * env * math.sin(2.0 * math.pi * freq_hz * (i / sample_rate))
        buf[2 * i : 2 * i + 2] = int(val * 32767.0).to_bytes(2, "little", signed=True)
    return bytes(buf)


def _extract_deity(text: str) -> str:
    lower = text.lower()
    for alias, canonical in DEITY_ALIASES:
        if alias in lower:
            return canonical
    return "Radha-Krishna"


class LocalWorkshopVoiceSession:
    """
    Development fallback session driving real backend tools and spoken Hinglish/Marwari
    replies when cloud Vertex AI ADC credentials are not configured locally.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._inbox: asyncio.Queue[Any] = asyncio.Queue()
        self._tool_waiters: dict[str, asyncio.Future[Any]] = {}
        self._voice_speech_frames = 0
        self._emitted_greeting = False

    async def send_client_content(self, *, turns: Any = None, turn_complete: bool = True) -> None:
        _ = turn_complete
        text = ""
        if turns is not None:
            parts = getattr(turns, "parts", None) or []
            text = " ".join(str(getattr(p, "text", "")) for p in parts if getattr(p, "text", None))
        if text.strip():
            await self._process_user_utterance(text.strip())

    async def send_realtime_input(
        self,
        *,
        audio: Any = None,
        text: str | None = None,
        **kwargs: Any,
    ) -> None:
        _ = kwargs
        if text and text.strip():
            await self._process_user_utterance(text.strip())
            return

        if audio is not None and getattr(audio, "data", None):
            _, metrics = apply_grinder_85db_dsp_and_vad(bytes(audio.data))
            if metrics.get("speech_active"):
                self._voice_speech_frames += 1
                if self._voice_speech_frames == 25:
                    # Demo fallback response when mic speech sustains cleanly without ADC
                    await self._process_user_utterance(
                        "24-inch Makrana Albeta Radha-Krishna ka rate batao"
                    )
            else:
                self._voice_speech_frames = 0

    async def send_tool_response(self, *, function_responses: list[Any]) -> None:
        for resp in function_responses:
            call_id = str(getattr(resp, "id", ""))
            fut = self._tool_waiters.pop(call_id, None)
            if fut and not fut.done():
                fut.set_result(getattr(resp, "response", {}))

    async def _invoke_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        call_id = f"local-{uuid.uuid4().hex[:8]}"
        fut: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._tool_waiters[call_id] = fut
        await self._inbox.put(
            SimpleNamespace(
                server_content=None,
                tool_call=SimpleNamespace(
                    function_calls=[SimpleNamespace(id=call_id, name=name, args=args)]
                ),
            )
        )
        return dict(await asyncio.wait_for(fut, timeout=10.0))

    async def _emit_assistant_reply(self, text: str) -> None:
        cue_pcm = _synthesize_voice_cue_pcm()
        await self._inbox.put(
            SimpleNamespace(
                server_content=SimpleNamespace(
                    interrupted=False,
                    input_transcription=None,
                    output_transcription=SimpleNamespace(text=text, finished=True),
                    model_turn=SimpleNamespace(
                        parts=[SimpleNamespace(inline_data=SimpleNamespace(data=cue_pcm))]
                    ),
                    turn_complete=True,
                ),
                tool_call=None,
            )
        )

    async def _process_user_utterance(self, raw_text: str) -> None:
        # Yield USER transcript first so ws_live runs mid-sentence correction & approval hooks.
        await self._inbox.put(
            SimpleNamespace(
                server_content=SimpleNamespace(
                    interrupted=False,
                    input_transcription=SimpleNamespace(text=raw_text, finished=True),
                    output_transcription=None,
                    model_turn=None,
                    turn_complete=False,
                ),
                tool_call=None,
            )
        )

        lower = raw_text.lower()
        # Handle direct spoken approval / rejection short-circuit cleanly
        if any(
            k in lower
            for k in (
                "approve",
                "manzoor",
                "manjoor",
                "bhalay",
                "haan",
                "kar do",
                "theek hai",
            )
        ) and not any(k in lower for k in ("rate", "slab", "kitne", "stage", "udhaar")):
            await self._emit_assistant_reply(
                "Ji bilkul, Shop Owner approval record ho gaya hai. "
                "Aage order finalize kar sakte hain."
            )
            return

        if any(k in lower for k in ("reject", "mana", "konya", "cancel", "rehne do")) and not any(
            k in lower for k in ("rate", "slab", "stage")
        ):
            await self._emit_assistant_reply("Theek hai, request cancel kar di gayi hai.")
            return

        parsed = resolve_mid_sentence_corrections(raw_text)
        active_lower = parsed.active_clause.lower()

        # Check workshop stage transition intent
        if parsed.stage is not None or any(
            kw in lower for kw in ("karigar", "stage", "assign", "ghisai", "polishing", "nakkashi")
        ):
            stage = parsed.stage.value if parsed.stage else "POLISHING"
            order_match = ORDER_REF_RE.search(raw_text)
            order_ref = order_match.group(1).upper() if order_match else _extract_deity(raw_text)
            karigar_match = KARIGAR_RE.search(raw_text)
            karigar = karigar_match.group(1).title() if karigar_match else "Ramu Karigar"

            res = await self._invoke_tool(
                "update_karigar_stage",
                {
                    "order_id": order_ref,
                    "to_stage": stage,
                    "karigar_name": karigar,
                    "voice_transcript": raw_text[:280],
                },
            )
            if res.get("ok"):
                await self._emit_assistant_reply(
                    f"Haan ji, order {res.get('order_id')} ko {stage} stage pe "
                    f"{karigar} ko assign kar diya gaya hai."
                )
            else:
                await self._emit_assistant_reply(
                    str(res.get("message") or "Stage update nahi ho paya.")
                )
            return

        # Check slab availability query intent
        if "slab" in active_lower or "available" in active_lower or "kitne" in active_lower:
            marble = parsed.marble_type or "Makrana Dungri"
            height = parsed.size_inches or 30.0
            res = await self._invoke_tool(
                "check_slab_inventory",
                {"marble_type": marble, "min_height_inches": height},
            )
            exact = res.get("exact_matches", [])
            alts = res.get("nearest_alternatives", [])
            if exact:
                reply = (
                    f"{marble} mein {height:.0f}-inch ke {len(exact)} slabs available hain "
                    f"(jaise {exact[0].get('slab_id')})."
                )
            elif alts:
                alt = alts[0]
                reply = (
                    f"Exact {height:.0f}-inch {marble} abhi stock mein nahi hai, "
                    f"par sabse nazdeek {alt.get('height_inches'):.0f}-inch "
                    f"slab {alt.get('slab_id')} available hai."
                )
            else:
                reply = f"Abhi {marble} ka koi matching slab available nahi hai."
            await self._emit_assistant_reply(reply)
            return

        # Quote / Custom rate / Credit workflow
        deity = _extract_deity(parsed.active_clause or raw_text)
        marble = parsed.marble_type or "Makrana Albeta"
        size = parsed.size_inches or 24.0
        discount = parsed.discount_pct or 0.0
        terms = (
            parsed.payment_terms.value
            if parsed.payment_terms
            else PaymentTerms.ADVANCE_ONLY.value
        )

        await self._invoke_tool(
            "check_slab_inventory",
            {"marble_type": marble, "min_height_inches": size},
        )
        quote_args: dict[str, Any] = {
            "deity_name": deity,
            "size_inches": size,
            "marble_type": marble,
            "discount_pct": discount,
            "payment_terms": terms,
            "credit_days": parsed.credit_days,
        }
        if parsed.custom_quoted_amount is not None:
            quote_args["custom_quoted_amount"] = parsed.custom_quoted_amount

        q_res = await self._invoke_tool("calculate_moorti_quote", quote_args)
        if not q_res.get("ok"):
            await self._emit_assistant_reply(
                str(q_res.get("message") or "Quote calculate karne mein samasya aayi.")
            )
            return

        amount = int(round(float(q_res.get("quoted_amount", 0))))
        if q_res.get("requires_owner_approval"):
            reasons = q_res.get("approval_reasons", [])
            await self._invoke_tool(
                "request_owner_approval",
                {
                    "draft_id": q_res.get("draft_id"),
                    "discount_pct": float(q_res.get("discount_pct", 0.0)),
                    "is_custom_pricing": bool(q_res.get("is_custom_pricing")),
                    "custom_quoted_amount": parsed.custom_quoted_amount,
                    "payment_terms": terms,
                    "credit_days": parsed.credit_days,
                    "reason": ", ".join(reasons) or "Out-of-policy custom request",
                },
            )
            note = (
                f"{size:.0f}-inch {marble} {deity} ka quote ₹{amount:,} taiyar hai. "
                "Custom price ya udhaar ke liye Shop Owner ki aawaz mein "
                "'Haan, manzoor hai' ya PIN approval zaroori hai."
            )
            await self._emit_assistant_reply(note)
        else:
            corr_prefix = (
                "Samajh gaya, updated choice ke hisaab se "
                if parsed.corrected_from_clauses
                else ""
            )
            await self._emit_assistant_reply(
                f"{corr_prefix}{size:.0f}-inch {marble} {deity} ka estimate "
                f"₹{amount:,} hai. Kya main booking aur WhatsApp parchi finalize karun?"
            )

    async def receive(self) -> AsyncIterator[Any]:
        if not self._emitted_greeting:
            self._emitted_greeting = True
            cue_bytes = _synthesize_voice_cue_pcm()
            yield SimpleNamespace(
                server_content=SimpleNamespace(
                    interrupted=False,
                    input_transcription=None,
                    output_transcription=SimpleNamespace(
                        text=(
                            "Namaste! ShilpVani tayyar hai — moorti rate, "
                            "custom quote ya karigar stage bolein."
                        ),
                        finished=True,
                    ),
                    model_turn=SimpleNamespace(
                        parts=[SimpleNamespace(inline_data=SimpleNamespace(data=cue_bytes))]
                    ),
                    turn_complete=True,
                ),
                tool_call=None,
            )
        while True:
            item = await self._inbox.get()
            yield item


@asynccontextmanager
async def connect_local_workshop_voice_session(
    settings: Settings,
) -> AsyncIterator[tuple[LocalWorkshopVoiceSession, str]]:
    """Open local interactive voice session when cloud ADC credentials are unavailable in dev."""
    session = LocalWorkshopVoiceSession(settings)
    yield session, "local-workshop-voice"
