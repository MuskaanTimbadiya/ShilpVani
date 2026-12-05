"""Resilient Gemini Live session connector and model fallback ladder."""

import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from backend.app.ai.system_prompt import build_system_instruction
from backend.app.ai.tool_declarations import get_live_tool_declarations
from backend.app.config import Settings
from backend.app.domain.models import DomainError

logger = logging.getLogger(__name__)

RECOVERABLE_STATUS_CODES = {404, 429, 500, 503}
RECOVERABLE_MARKERS = ("503", "429", "404", "500", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "NOT_FOUND")

STANDARD_FALLBACK_LADDER = (
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
    "gemini-flash-latest",
    "gemini-3.7-flash",
)
_KEY_REDACTION_RE = re.compile(r"AIza[0-9A-Za-z_-]{10,}")


def _safe_error_log_detail(exc: Exception) -> str:
    raw = str(exc)[:300]
    return _KEY_REDACTION_RE.sub("[REDACTED_KEY]", raw)


def _is_billing_or_credit_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "prepayment credits" in text or ("billing" in text and "depleted" in text)


def is_recoverable_genai_error(exc: Exception) -> bool:
    """Return True for transient/model-availability errors defined in the fallback matrix."""
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        if code in RECOVERABLE_STATUS_CODES:
            return True
    text = str(exc).upper()
    return any(marker in text for marker in RECOVERABLE_MARKERS)


def build_live_connect_config(settings: Settings) -> types.LiveConnectConfig:
    """Build LiveConnectConfig with Hinglish instructions, VAD, and the 5 workshop tools."""
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=build_system_instruction(settings.max_auto_discount_pct),
        tools=[types.Tool(function_declarations=get_live_tool_declarations())],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                disabled=False,
                prefix_padding_ms=120,
                silence_duration_ms=450,
            ),
        ),
    )


def ordered_live_models(settings: Settings) -> list[str]:
    """Return deduplicated primary + fallback Gemini Live model list."""
    candidates = [settings.gemini_live_primary_model, *settings.fallback_models_list]
    seen: set[str] = set()
    ordered: list[str] = []
    for model in candidates:
        cleaned = model.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)
    return ordered


@asynccontextmanager
async def connect_live_session_with_fallback(
    settings: Settings,
    *,
    client_factory: Callable[[str], Any] | None = None,
) -> AsyncIterator[tuple[Any, str]]:
    """
    Open a Gemini Live bidirectional session using the configured fallback model ladder.
    Never logs or leaks GEMINI_API_KEY.
    """
    api_key = settings.gemini_api_key.strip()
    if not api_key:
        raise DomainError(
            status_code=503,
            error_code="GEMINI_KEY_MISSING",
            message="Gemini Live API key is not configured on the server.",
            retryable=False,
        )

    client = client_factory(api_key) if client_factory else genai.Client(api_key=api_key)
    config = build_live_connect_config(settings)
    models = ordered_live_models(settings)
    last_error: Exception | None = None

    for model_name in models:
        try:
            async with client.aio.live.connect(model=model_name, config=config) as session:
                logger.info("Gemini Live session established using model=%s", model_name)
                yield session, model_name
                return
        except Exception as exc:
            if not is_recoverable_genai_error(exc):
                logger.error(
                    "Non-recoverable Gemini Live error on model=%s type=%s code=%s detail=%s",
                    model_name,
                    type(exc).__name__,
                    getattr(exc, "code", None),
                    _safe_error_log_detail(exc),
                )
                if _is_billing_or_credit_error(exc):
                    raise DomainError(
                        status_code=503,
                        error_code="AI_BILLING_REQUIRED",
                        message=(
                            "Gemini API credits/billing limit reached on the configured project. "
                            "Check billing in Google AI Studio and retry."
                        ),
                        retryable=False,
                    ) from exc
                raise DomainError(
                    status_code=502,
                    error_code="AI_ENGINE_ERROR",
                    message="Voice engine encountered an unexpected upstream failure.",
                    retryable=True,
                ) from exc
            last_error = exc
            logger.warning(
                "Recoverable Gemini Live failure on model=%s (%s); trying next fallback",
                model_name,
                type(exc).__name__,
            )

    raise DomainError(
        status_code=503,
        error_code="AI_ENGINE_UNAVAILABLE",
        message="All configured Gemini Live voice models are currently unavailable.",
        retryable=True,
    ) from last_error


async def generate_content_with_fallback(
    client: Any,
    *,
    contents: Any,
    config: types.GenerateContentConfig | None = None,
) -> Any:
    """Resilient standard generate_content helper following the 4-model fallback ladder."""
    last_error: Exception | None = None
    for model_name in STANDARD_FALLBACK_LADDER:
        try:
            return await client.aio.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            if not is_recoverable_genai_error(exc):
                raise
            last_error = exc
            logger.warning("Fallback ladder stepping past model=%s", model_name)
    raise DomainError(
        status_code=503,
        error_code="AI_ENGINE_UNAVAILABLE",
        message="Gemini content generation models are currently unavailable.",
        retryable=True,
    ) from last_error
