"""Bidirectional WebSocket audio relay (/ws/live) bridging browser and Gemini Live API."""

import asyncio
import contextlib
import json
import logging
import re
import uuid
from contextlib import AbstractAsyncContextManager
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from google.genai import types

from backend.app.ai.gemini_client import connect_live_session_with_fallback
from backend.app.ai.tool_router import ToolRouter
from backend.app.api.deps import SESSION_COOKIE_NAME
from backend.app.config import Settings
from backend.app.domain.auth import SessionTokenService
from backend.app.domain.models import (
    ApprovalDecision,
    ApprovalStatus,
    ConsoleMode,
    DomainError,
    UserRole,
    clean_plain_text,
    utc_now_iso,
)
from backend.app.domain.policy import PolicyService, SlidingWindowRateLimiter
from backend.app.services.session_manager import SessionManager, SessionPolicyState

logger = logging.getLogger(__name__)
router = APIRouter(tags=["live"])

APPROVAL_PHRASE_RE = re.compile(
    r"\b(approve|approved|haan|ha|kar\s*do|kardo|manzoor|theek\s*hai|yes|ok)\b",
    re.IGNORECASE,
)
REJECTION_PHRASE_RE = re.compile(
    r"\b(reject|rejected|nahi|mana|cancel|mat\s*karo|no)\b",
    re.IGNORECASE,
)


def _extract_ws_token(websocket: WebSocket) -> str | None:
    auth_header = websocket.headers.get("authorization")
    if auth_header:
        parts = auth_header.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
    cookie_token = websocket.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    query_token = websocket.query_params.get("token")
    if query_token:
        return query_token.strip()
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

    approved: bool | None = None
    if REJECTION_PHRASE_RE.search(transcript_text):
        approved = False
    elif APPROVAL_PHRASE_RE.search(transcript_text):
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
    except DomainError:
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
        current_turn_id = f"TRN-{uuid.uuid4().hex[:8]}"
        turn_interrupted = False

        try:
            async for message in active_live.receive():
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
                        text_val = str(in_tx.text)
                        is_final = bool(getattr(in_tx, "finished", False))
                        await emit(
                            "TRANSCRIPT_FINAL" if is_final else "TRANSCRIPT_PARTIAL",
                            {
                                "speaker": "USER",
                                "text": text_val,
                                "turn_id": current_turn_id,
                                "interrupted": False,
                            },
                        )
                        await _maybe_resolve_spoken_approval(
                            transcript_text=text_val,
                            session=session,
                            tool_router=tool_router,
                            emit=emit,
                        )

                    out_tx = getattr(server_content, "output_transcription", None)
                    if out_tx and getattr(out_tx, "text", None):
                        is_final = bool(getattr(out_tx, "finished", False))
                        await emit(
                            "TRANSCRIPT_FINAL" if is_final else "TRANSCRIPT_PARTIAL",
                            {
                                "speaker": "ASSISTANT",
                                "text": str(out_tx.text),
                                "turn_id": current_turn_id,
                                "interrupted": turn_interrupted,
                            },
                        )

                    model_turn = getattr(server_content, "model_turn", None)
                    if model_turn and not turn_interrupted:
                        for part in getattr(model_turn, "parts", []) or []:
                            inline = getattr(part, "inline_data", None)
                            if inline and getattr(inline, "data", None):
                                async with send_lock:
                                    await websocket.send_bytes(bytes(inline.data))
                            elif getattr(part, "text", None):
                                await emit(
                                    "TRANSCRIPT_PARTIAL",
                                    {
                                        "speaker": "ASSISTANT",
                                        "text": str(part.text),
                                        "turn_id": current_turn_id,
                                        "interrupted": False,
                                    },
                                )

                    if getattr(server_content, "turn_complete", False):
                        current_turn_id = f"TRN-{uuid.uuid4().hex[:8]}"
                        turn_interrupted = False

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
                            emit=emit,
                        )
                        responses.append(
                            types.FunctionResponse(
                                id=fn_id,
                                name=fn_name,
                                response=result,
                            )
                        )
                    await active_live.send_tool_response(function_responses=responses)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Gemini Live downlink ended session=%s err=%s", session.session_id, exc)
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
                if live_session is not None:
                    try:
                        await live_session.send_realtime_input(
                            audio=types.Blob(
                                data=frame["bytes"],
                                mime_type="audio/pcm;rate=16000",
                            )
                        )
                    except Exception:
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

            msg_type = str(msg.get("type", "")).upper()
            payload = msg.get("payload") if isinstance(msg.get("payload"), dict) else {}

            if msg_type == "PING":
                await emit("PONG", {"client_ts": payload.get("client_ts")})
                continue

            if msg_type == "CONTEXT_UPDATE":
                raw_mode = payload.get("mode")
                raw_role = payload.get("role")
                try:
                    new_mode = ConsoleMode(str(raw_mode).upper()) if raw_mode else None
                    new_role = UserRole(str(raw_role).upper()) if raw_role else None
                except ValueError:
                    await emit(
                        "ERROR",
                        {
                            "error_code": "INVALID_CONTEXT",
                            "message": "Invalid console mode or role.",
                            "retryable": False,
                        },
                    )
                    continue
                session.update_context(role=new_role, mode=new_mode)
                continue

            if msg_type == "SESSION_START":
                client_host = websocket.client.host if websocket.client else "unknown"
                rate_key = f"ws:{client_host}"
                try:
                    ws_limiter.check_allowed(
                        rate_key,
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
                ws_limiter.record(rate_key)

                await stop_live_session()
                try:
                    live_ctx = live_connector(settings)
                    live_session, active_model = await live_ctx.__aenter__()
                except DomainError as exc:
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

            if msg_type == "SESSION_STOP":
                await stop_live_session()
                continue

            if msg_type == "TEXT_PROMPT":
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
                    prompt_text = clean_plain_text(str(payload.get("text", "")), "text", 500)
                except ValueError as exc:
                    await emit(
                        "ERROR",
                        {
                            "error_code": "VALIDATION_ERROR",
                            "message": str(exc),
                            "retryable": False,
                        },
                    )
                    continue
                try:
                    await live_session.send_realtime_input(text=prompt_text)
                except Exception:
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

            if msg_type == "PIN_APPROVAL":
                raw_decision = str(payload.get("decision", "")).upper()
                pin = str(payload.get("pin", "")) if payload.get("pin") is not None else None
                draft_id = str(payload.get("draft_id", ""))
                quote_hash = (
                    str(payload.get("quote_hash"))
                    if payload.get("quote_hash") is not None
                    else None
                )
                try:
                    try:
                        decision = ApprovalDecision(raw_decision)
                    except ValueError as exc:
                        raise DomainError(
                            status_code=422,
                            error_code="INVALID_DECISION",
                            message="Decision must be APPROVE or REJECT.",
                        ) from exc
                    updated_draft = policy.resolve_session_draft_decision(
                        session=session,
                        draft_id=draft_id,
                        decision=decision,
                        pin=pin,
                        quote_hash=quote_hash,
                        rate_key=f"pin:{session.session_id}",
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

            await emit(
                "ERROR",
                {
                    "error_code": "UNKNOWN_WS_EVENT",
                    "message": f"Unsupported message type: {msg_type}",
                    "retryable": False,
                },
            )
    except WebSocketDisconnect:
        pass
    finally:
        await stop_live_session()
