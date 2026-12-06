"""Bidirectional WebSocket audio relay (/ws/live) bridging browser and Gemini Live API."""

import asyncio
import contextlib
import json
import logging
import re
import time
import uuid
from contextlib import AbstractAsyncContextManager
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from google.genai import types
from pydantic import ValidationError

from backend.app.ai.gemini_client import connect_live_session_with_fallback
from backend.app.ai.local_voice import connect_local_workshop_voice_session
from backend.app.ai.tool_router import ToolRouter
from backend.app.api.deps import BEARER_TOKEN_RE, SESSION_COOKIE_NAME
from backend.app.config import Settings
from backend.app.domain.auth import SessionTokenService
from backend.app.domain.models import (
    ApprovalStatus,
    DomainError,
    StrictRequestModel,
    WsClientEventType,
    WsContextUpdatePayload,
    WsEnvelopeModel,
    WsPinApprovalPayload,
    WsPingPayload,
    WsSessionStartPayload,
    WsSessionStopPayload,
    WsTextPromptPayload,
    utc_now_iso,
)
from backend.app.domain.policy import PolicyService
from backend.app.domain.rate_limit import SlidingWindowRateLimiter
from backend.app.domain.workshop_nlp import (
    apply_grinder_85db_dsp_and_vad,
    resolve_mid_sentence_corrections,
)
from backend.app.services.session_manager import SessionManager, SessionPolicyState

logger = logging.getLogger(__name__)
router = APIRouter(tags=["live"])

MAX_WS_TEXT_BYTES = 16_384
MAX_WS_BINARY_BYTES = 65_536

WS_PAYLOAD_MODELS: dict[WsClientEventType, type[StrictRequestModel]] = {
    WsClientEventType.PING: WsPingPayload,
    WsClientEventType.CONTEXT_UPDATE: WsContextUpdatePayload,
    WsClientEventType.SESSION_START: WsSessionStartPayload,
    WsClientEventType.SESSION_STOP: WsSessionStopPayload,
    WsClientEventType.TEXT_PROMPT: WsTextPromptPayload,
    WsClientEventType.PIN_APPROVAL: WsPinApprovalPayload,
}

APPROVAL_PHRASE_RE = re.compile(
    r"\b(approve|approved|haan|ha|kar\s*do|kardo|manzoor|manjoor|bhalay|pakka|"
    r"theek\s*hai|credit\s*(?:de\s*do|ok|pass)|udhaar\s*(?:de\s*do|ok|pass)|"
    r"custom\s*(?:rate|price)\s*(?:ok|theek|approve)|yes|ok)\b",
    re.IGNORECASE,
)
REJECTION_PHRASE_RE = re.compile(
    r"\b(reject|rejected|nahi|nahin|konya|kona|mana|cancel|mat\s*karo|rehne\s*do|no)\b",
    re.IGNORECASE,
)


def _extract_ws_token(websocket: WebSocket) -> str | None:
    auth_header = websocket.headers.get("authorization")
    if auth_header is not None:
        if len(auth_header) > 540:
            raise DomainError(
                status_code=401,
                error_code="INVALID_AUTH_HEADER",
                message="Malformed authorization header.",
            )
        parts = auth_header.split(" ")
        if len(parts) != 2 or parts[0].lower() != "bearer" or not BEARER_TOKEN_RE.match(parts[1]):
            raise DomainError(
                status_code=401,
                error_code="INVALID_AUTH_HEADER",
                message="Authorization header must use Bearer scheme with a valid token.",
            )
        return parts[1]
    cookie_token = websocket.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token is not None:
        if not BEARER_TOKEN_RE.match(cookie_token):
            raise DomainError(
                status_code=401,
                error_code="INVALID_SESSION",
                message="Malformed session cookie.",
            )
        return cookie_token
    query_token = websocket.query_params.get("token")
    if query_token is not None:
        if not BEARER_TOKEN_RE.match(query_token):
            raise DomainError(
                status_code=401,
                error_code="INVALID_SESSION",
                message="Malformed session query token.",
            )
        return query_token
    return None


def _authenticate_websocket(
    websocket: WebSocket,
    *,
    sessions: SessionManager,
    token_service: SessionTokenService,
) -> SessionPolicyState:
    raw_token = _extract_ws_token(websocket)
    if not raw_token:
        raise DomainError(
            status_code=401,
            error_code="UNAUTHENTICATED",
            message="Active operational session is required for /ws/live.",
        )
    claims = token_service.verify_token(raw_token)
    state = sessions.get_session(claims.session_id)
    if state is None:
        raise DomainError(
            status_code=401,
            error_code="SESSION_REVOKED",
            message="Session has been logged out.",
        )
    if state.is_session_expired():
        sessions.remove_session(claims.session_id)
        raise DomainError(
            status_code=401,
            error_code="SESSION_EXPIRED",
            message="Operational session has expired.",
        )
    return state


async def _maybe_resolve_spoken_approval(
    *,
    transcript_text: str,
    session: SessionPolicyState,
    tool_router: ToolRouter,
    emit: Any,
) -> None:
    """Resolve active PENDING_OWNER approval if spoken confirmation/rejection is heard in window."""
    if (
        session.pending_approval_draft_id is None
        or session.active_draft is None
        or session.active_draft.approval_status != ApprovalStatus.PENDING_OWNER
        or session.is_approval_expired()
    ):
        return

    active_clause = resolve_mid_sentence_corrections(transcript_text).active_clause
    target_text = (
        active_clause
        if REJECTION_PHRASE_RE.search(active_clause) or APPROVAL_PHRASE_RE.search(active_clause)
        else transcript_text
    )

    approved: bool | None = None
    if REJECTION_PHRASE_RE.search(target_text):
        approved = False
    elif APPROVAL_PHRASE_RE.search(target_text):
        approved = True

    if approved is None:
        return

    draft_id = session.pending_approval_draft_id
    updated = session.resolve_approval(
        approved=approved,
        quote_hash=session.pending_approval_quote_hash,
    )
    tool_router.cancel_approval_timer(session.session_id)
    await emit(
        "APPROVAL_RESOLVED",
        {
            "draft_id": draft_id,
            "approval_status": updated.approval_status.value,
            "resolution_source": "VOICE",
        },
    )


@router.websocket("/ws/live")
async def live_voice_relay(websocket: WebSocket) -> None:
    """Multiplexed WebSocket relay for 16kHz/24kHz PCM audio and JSON state sync events."""
    sessions: SessionManager = websocket.app.state.session_manager
    token_service: SessionTokenService = websocket.app.state.token_service
    settings: Settings = websocket.app.state.settings
    policy: PolicyService = websocket.app.state.policy_service
    tool_router: ToolRouter = websocket.app.state.tool_router
    ws_limiter: SlidingWindowRateLimiter = websocket.app.state.ws_limiter
    ws_prompt_limiter: SlidingWindowRateLimiter = websocket.app.state.ws_prompt_limiter
    client_host = websocket.client.host if websocket.client else "unknown"
    live_connector = getattr(
        websocket.app.state,
        "live_connector",
        connect_live_session_with_fallback,
    )

    try:
        session = _authenticate_websocket(
            websocket,
            sessions=sessions,
            token_service=token_service,
        )
    except DomainError as exc:
        logger.warning("Rejected unauthenticated WebSocket auth_code=%s", exc.error_code)
        await websocket.close(code=4401, reason="UNAUTHENTICATED")
        return

    await websocket.accept()

    send_lock = asyncio.Lock()

    async def emit(event_type: str, payload: dict[str, Any]) -> None:
        envelope = {"type": event_type, "payload": payload, "ts": utc_now_iso()}
        async with send_lock:
            with contextlib.suppress(Exception):
                await websocket.send_text(json.dumps(envelope))

    live_ctx: AbstractAsyncContextManager[tuple[Any, str]] | None = None
    live_session: Any = None
    downlink_task: asyncio.Task[None] | None = None
    last_turn_start_perf: float | None = None
    audio_chunk_counter = 0

    async def emit_with_latency(event_type: str, payload: dict[str, Any]) -> None:
        enriched = dict(payload)
        if (
            last_turn_start_perf is not None
            and "latency_ms" not in enriched
            and event_type
            in {"TRANSCRIPT_FINAL", "QUOTE_UPDATED", "APPROVAL_REQUIRED", "APPROVAL_RESOLVED"}
        ):
            enriched["latency_ms"] = round((time.perf_counter() - last_turn_start_perf) * 1000.0, 1)
        await emit(event_type, enriched)

    async def stop_live_session() -> None:
        nonlocal live_ctx, live_session, downlink_task
        tool_router.cancel_approval_timer(session.session_id)
        if downlink_task is not None and not downlink_task.done():
            downlink_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await downlink_task
        downlink_task = None
        if live_ctx is not None:
            with contextlib.suppress(Exception):
                await live_ctx.__aexit__(None, None, None)
        live_ctx = None
        live_session = None

    async def run_downlink_pump(active_live: Any) -> None:
        nonlocal last_turn_start_perf
        current_turn_id = f"TRN-{uuid.uuid4().hex[:8]}"
        turn_interrupted = False
        user_tx_buf = ""
        assistant_tx_buf = ""

        try:
            while True:
                received_any = False
                async for message in active_live.receive():
                    received_any = True
                    server_content = getattr(message, "server_content", None)
                    if server_content is not None:
                        if getattr(server_content, "interrupted", False):
                            turn_interrupted = True
                            await emit(
                                "AUDIO_INTERRUPTED",
                                {"reason": "BARGE_IN", "turn_id": current_turn_id},
                            )

                        in_tx = getattr(server_content, "input_transcription", None)
                        if in_tx and getattr(in_tx, "text", None):
                            chunk = str(in_tx.text)
                            if user_tx_buf and chunk.startswith(user_tx_buf):
                                user_tx_buf = chunk
                            else:
                                user_tx_buf += chunk
                            is_final = bool(getattr(in_tx, "finished", False))
                            parsed_corr = (
                                resolve_mid_sentence_corrections(user_tx_buf)
                                if is_final
                                else None
                            )
                            payload_tx: dict[str, Any] = {
                                "speaker": "USER",
                                "text": user_tx_buf,
                                "turn_id": current_turn_id,
                                "interrupted": False,
                            }
                            if parsed_corr and parsed_corr.corrected_from_clauses:
                                payload_tx["correction_detected"] = True
                                payload_tx["active_clause"] = parsed_corr.active_clause
                            await emit_with_latency(
                                "TRANSCRIPT_FINAL" if is_final else "TRANSCRIPT_PARTIAL",
                                payload_tx,
                            )
                            await _maybe_resolve_spoken_approval(
                                transcript_text=user_tx_buf,
                                session=session,
                                tool_router=tool_router,
                                emit=emit_with_latency,
                            )
                            if is_final:
                                user_tx_buf = ""

                        out_tx = getattr(server_content, "output_transcription", None)
                        if out_tx and getattr(out_tx, "text", None):
                            chunk = str(out_tx.text)
                            if assistant_tx_buf and chunk.startswith(assistant_tx_buf):
                                assistant_tx_buf = chunk
                            else:
                                assistant_tx_buf += chunk
                            is_final = bool(getattr(out_tx, "finished", False))
                            await emit_with_latency(
                                "TRANSCRIPT_FINAL" if is_final else "TRANSCRIPT_PARTIAL",
                                {
                                    "speaker": "ASSISTANT",
                                    "text": assistant_tx_buf,
                                    "turn_id": current_turn_id,
                                    "interrupted": turn_interrupted,
                                },
                            )
                            if is_final:
                                assistant_tx_buf = ""

                        model_turn = getattr(server_content, "model_turn", None)
                        if model_turn and not turn_interrupted:
                            for part in getattr(model_turn, "parts", []) or []:
                                inline = getattr(part, "inline_data", None)
                                if inline and getattr(inline, "data", None):
                                    async with send_lock:
                                        await websocket.send_bytes(bytes(inline.data))
                                elif getattr(part, "text", None):
                                    chunk = str(part.text)
                                    if assistant_tx_buf and chunk.startswith(assistant_tx_buf):
                                        assistant_tx_buf = chunk
                                    else:
                                        assistant_tx_buf += chunk
                                    await emit_with_latency(
                                        "TRANSCRIPT_PARTIAL",
                                        {
                                            "speaker": "ASSISTANT",
                                            "text": assistant_tx_buf,
                                            "turn_id": current_turn_id,
                                            "interrupted": False,
                                        },
                                    )

                        if getattr(server_content, "turn_complete", False):
                            if assistant_tx_buf:
                                await emit_with_latency(
                                    "TRANSCRIPT_FINAL",
                                    {
                                        "speaker": "ASSISTANT",
                                        "text": assistant_tx_buf,
                                        "turn_id": current_turn_id,
                                        "interrupted": turn_interrupted,
                                    },
                                )
                            current_turn_id = f"TRN-{uuid.uuid4().hex[:8]}"
                            turn_interrupted = False
                            user_tx_buf = ""
                            assistant_tx_buf = ""
                            last_turn_start_perf = None

                    tool_call = getattr(message, "tool_call", None)
                    if tool_call and getattr(tool_call, "function_calls", None):
                        responses: list[types.FunctionResponse] = []
                        for fn_call in tool_call.function_calls:
                            fn_name = str(getattr(fn_call, "name", ""))
                            fn_args = dict(getattr(fn_call, "args", {}) or {})
                            fn_id = getattr(fn_call, "id", None)
                            result = await tool_router.execute_tool(
                                name=fn_name,
                                args=fn_args,
                                session=session,
                                emit=emit_with_latency,
                            )
                            is_non_blocking = fn_name in (
                                "check_slab_inventory",
                                "calculate_moorti_quote",
                            )
                            fr_kwargs: dict[str, Any] = {
                                "id": fn_id,
                                "name": fn_name,
                                "response": result,
                            }
                            if is_non_blocking and hasattr(
                                types, "FunctionResponseScheduling"
                            ):
                                fr_kwargs["scheduling"] = (
                                    types.FunctionResponseScheduling.INTERRUPT
                                )
                            responses.append(types.FunctionResponse(**fr_kwargs))
                        await active_live.send_tool_response(function_responses=responses)
                if not received_any:
                    break
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Gemini Live downlink ended session=%s", session.session_id)
            await emit(
                "ERROR",
                {
                    "error_code": "VOICE_STREAM_DISCONNECTED",
                    "message": "Voice link disconnected. Attempting recovery...",
                    "retryable": True,
                },
            )

    try:
        while True:
            frame = await websocket.receive()
            if frame.get("type") == "websocket.disconnect":
                break

            if "bytes" in frame and frame["bytes"] is not None:
                audio_bytes = frame["bytes"]
                if len(audio_bytes) > MAX_WS_BINARY_BYTES:
                    await emit(
                        "ERROR",
                        {
                            "error_code": "PAYLOAD_TOO_LARGE",
                            "message": "Binary audio frame exceeds maximum chunk size.",
                            "retryable": False,
                        },
                    )
                    continue
                if live_session is not None:
                    filtered_audio, acoustic_metrics = apply_grinder_85db_dsp_and_vad(audio_bytes)
                    audio_chunk_counter += 1
                    if acoustic_metrics["speech_active"] and last_turn_start_perf is None:
                        last_turn_start_perf = time.perf_counter()
                    if audio_chunk_counter % 15 == 0:
                        await emit("ACOUSTIC_TELEMETRY", acoustic_metrics)
                    try:
                        await live_session.send_realtime_input(
                            audio=types.Blob(
                                data=filtered_audio,
                                mime_type="audio/pcm;rate=16000",
                            )
                        )
                    except Exception:
                        logger.exception(
                            "Gemini Live audio uplink failed session=%s",
                            session.session_id,
                        )
                        await stop_live_session()
                        await emit(
                            "ERROR",
                            {
                                "error_code": "VOICE_STREAM_DISCONNECTED",
                                "message": "Voice link closed unexpectedly.",
                                "retryable": True,
                            },
                        )
                continue

            raw_text = frame.get("text")
            if raw_text is None:
                continue
            if len(raw_text.encode("utf-8")) > MAX_WS_TEXT_BYTES:
                await emit(
                    "ERROR",
                    {
                        "error_code": "PAYLOAD_TOO_LARGE",
                        "message": "WebSocket text envelope exceeds maximum size.",
                        "retryable": False,
                    },
                )
                continue

            try:
                msg = json.loads(raw_text)
                if not isinstance(msg, dict):
                    raise ValueError("WebSocket message must be a JSON object.")
            except ValueError:
                await emit(
                    "ERROR",
                    {
                        "error_code": "MALFORMED_JSON",
                        "message": "Invalid WebSocket JSON envelope.",
                        "retryable": False,
                    },
                )
                continue

            raw_type = msg.get("type")
            if isinstance(raw_type, str) and raw_type not in WsClientEventType.__members__:
                await emit(
                    "ERROR",
                    {
                        "error_code": "UNKNOWN_WS_EVENT",
                        "message": f"Unsupported message type: {raw_type}",
                        "retryable": False,
                    },
                )
                continue

            try:
                envelope = WsEnvelopeModel.model_validate(msg)
                payload_model_cls = WS_PAYLOAD_MODELS[envelope.type]
                validated_payload = payload_model_cls.model_validate(envelope.payload)
            except ValidationError as exc:
                first_err = exc.errors()[0]
                field = ".".join(str(part) for part in first_err.get("loc", [])) or "payload"
                logger.warning(
                    "Invalid WebSocket message schema session=%s field=%s",
                    session.session_id,
                    field,
                )
                await emit(
                    "ERROR",
                    {
                        "error_code": "VALIDATION_ERROR",
                        "message": f"Invalid WebSocket field: {field}",
                        "retryable": False,
                    },
                )
                continue

            if isinstance(validated_payload, WsPingPayload):
                await emit("PONG", {"client_ts": validated_payload.client_ts})
                continue

            if isinstance(validated_payload, WsContextUpdatePayload):
                session.update_context(
                    role=validated_payload.role,
                    mode=validated_payload.mode,
                )
                continue

            if isinstance(validated_payload, WsSessionStartPayload):
                if validated_payload.role is not None or validated_payload.mode is not None:
                    session.update_context(
                        role=validated_payload.role,
                        mode=validated_payload.mode,
                    )
                ip_rate_key = f"ws:ip:{client_host}"
                acct_rate_key = f"ws:acct:{session.session_id}"
                try:
                    ws_limiter.check_allowed(
                        ip_rate_key,
                        error_code="WS_RATE_LIMITED",
                        message="Too many voice session starts. Please wait a moment.",
                    )
                    ws_limiter.check_allowed(
                        acct_rate_key,
                        error_code="WS_RATE_LIMITED",
                        message="Too many voice session starts. Please wait a moment.",
                    )
                except DomainError as exc:
                    await emit(
                        "ERROR",
                        {
                            "error_code": exc.error_code,
                            "message": exc.message,
                            "retryable": True,
                        },
                    )
                    continue
                ws_limiter.record(ip_rate_key)
                ws_limiter.record(acct_rate_key)

                await stop_live_session()
                try:
                    live_ctx = live_connector(settings)
                    live_session, active_model = await live_ctx.__aenter__()
                except DomainError as exc:
                    if (
                        exc.error_code
                        in (
                            "VERTEX_CREDENTIALS_MISSING",
                            "AI_ENGINE_UNAVAILABLE",
                            "VERTEX_ACCESS_DENIED",
                        )
                        and settings.enable_local_voice_fallback
                        and settings.app_env != "production"
                    ):
                        logger.warning(
                            "Vertex AI Live unavailable locally (%s); "
                            "engaging local workshop voice fallback",
                            exc.error_code,
                        )
                        live_ctx = connect_local_workshop_voice_session(settings)
                        live_session, active_model = await live_ctx.__aenter__()
                    else:
                        live_ctx = None
                        live_session = None
                        await emit(
                            "ERROR",
                            {
                                "error_code": exc.error_code,
                                "message": exc.message,
                                "retryable": exc.retryable,
                            },
                        )
                        continue

                downlink_task = asyncio.create_task(run_downlink_pump(live_session))
                await emit(
                    "SESSION_READY",
                    {
                        "session_id": session.session_id,
                        "model_active": active_model,
                        "whatsapp_mode": settings.whatsapp_mode,
                    },
                )
                continue

            if isinstance(validated_payload, WsSessionStopPayload):
                await stop_live_session()
                continue

            if isinstance(validated_payload, WsTextPromptPayload):
                prompt_rate_key = f"ws:prompt:{session.session_id}"
                try:
                    ws_prompt_limiter.consume(
                        prompt_rate_key,
                        error_code="WS_RATE_LIMITED",
                        message="Too many voice prompts submitted. Please slow down.",
                    )
                except DomainError as exc:
                    await emit(
                        "ERROR",
                        {
                            "error_code": exc.error_code,
                            "message": exc.message,
                            "retryable": True,
                        },
                    )
                    continue
                if live_session is None:
                    await emit(
                        "ERROR",
                        {
                            "error_code": "VOICE_SESSION_INACTIVE",
                            "message": "Start a live voice session before sending prompts.",
                            "retryable": False,
                        },
                    )
                    continue
                try:
                    last_turn_start_perf = time.perf_counter()
                    if hasattr(live_session, "send_client_content"):
                        await live_session.send_client_content(
                            turns=types.Content(
                                role="user",
                                parts=[types.Part(text=validated_payload.text)],
                            ),
                            turn_complete=True,
                        )
                    else:
                        await live_session.send_realtime_input(text=validated_payload.text)
                except Exception:
                    logger.exception(
                        "Gemini Live text prompt failed session=%s",
                        session.session_id,
                    )
                    await stop_live_session()
                    await emit(
                        "ERROR",
                        {
                            "error_code": "VOICE_STREAM_DISCONNECTED",
                            "message": "Voice link closed unexpectedly.",
                            "retryable": True,
                        },
                    )
                continue

            if isinstance(validated_payload, WsPinApprovalPayload):
                try:
                    updated_draft = policy.resolve_session_draft_decision(
                        session=session,
                        draft_id=validated_payload.draft_id,
                        decision=validated_payload.decision,
                        pin=validated_payload.pin,
                        quote_hash=validated_payload.quote_hash,
                        rate_key=f"pin:ip:{client_host}",
                        account_key="pin:acct:SHOP_OWNER",
                    )
                    tool_router.cancel_approval_timer(session.session_id)
                    await emit(
                        "APPROVAL_RESOLVED",
                        {
                            "draft_id": updated_draft.draft_id,
                            "approval_status": updated_draft.approval_status.value,
                            "resolution_source": "PIN_FALLBACK",
                        },
                    )
                except DomainError as exc:
                    await emit(
                        "ERROR",
                        {
                            "error_code": exc.error_code,
                            "message": exc.message,
                            "retryable": exc.retryable,
                        },
                    )
                continue
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Unhandled WebSocket loop exception session=%s", session.session_id)
        await emit(
            "ERROR",
            {
                "error_code": "INTERNAL_WS_ERROR",
                "message": "An unexpected connection error occurred. Please reconnect.",
                "retryable": True,
            },
        )
    finally:
        await stop_live_session()
