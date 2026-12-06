"""Resilient Gemini Live session connector and model fallback ladder."""

import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from google import genai
from google.auth import exceptions as google_auth_exceptions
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
VERTEX_LIVE_FALLBACK_MODELS = (
    "gemini-live-2.5-flash",
    "gemini-live-2.5-flash-native-audio",
    "gemini-live-2.5-flash-preview-native-audio-09-2025",
    "gemini-2.0-flash-live-preview-04-09",
)
_KEY_REDACTION_RE = re.compile(r"(?:AIza[0-9A-Za-z_-]{10,}|ya29\.[0-9A-Za-z._-]+)")


def _safe_error_log_detail(exc: Exception) -> str:
    raw = str(exc)[:300]
    return _KEY_REDACTION_RE.sub("[REDACTED_CREDENTIAL]", raw)


def _is_credentials_error(exc: Exception) -> bool:
    if isinstance(
        exc,
        (google_auth_exceptions.DefaultCredentialsError, google_auth_exceptions.RefreshError),
    ):
        return True
    text = str(exc).lower()
    return "default credentials were not found" in text or "application default credentials" in text


def _is_permission_or_billing_error(exc: Exception) -> bool:
    if isinstance(exc, genai_errors.APIError) and getattr(exc, "code", None) == 403:
        return True
    text = str(exc).lower()
    return (
        "permission_denied" in text
        or "prepayment credits" in text
        or ("billing" in text and "depleted" in text)
        or "aiplatform.googleapis.com" in text
    )


def is_recoverable_genai_error(exc: Exception) -> bool:
    """Return True for transient/model-availability errors defined in the fallback matrix."""
    if _is_permission_or_billing_error(exc):
        return False
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        if code in RECOVERABLE_STATUS_CODES:
            return True
    text = str(exc).upper()
    if any(marker in text for marker in RECOVERABLE_MARKERS):
        return True
    # Vertex Live WebSocket uses code 1008 and truncates close reasons at 123 bytes ("was not f").
    return "1008" in text and (
        "WAS NOT" in text or "NOT FOUND" in text or "PUBLISHER MODEL" in text
    )


def build_live_connect_config(settings: Settings) -> types.LiveConnectConfig:
    """Build LiveConnectConfig with Hinglish instructions, speech voice, VAD, and tools."""
    voice_name = settings.gemini_voice_name.strip() or "Puck"
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=build_system_instruction(settings.max_auto_discount_pct),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
            )
        ),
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
    candidates = [
        settings.gemini_live_primary_model,
        *settings.fallback_models_list,
        *VERTEX_LIVE_FALLBACK_MODELS,
    ]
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
    client_factory: Callable[[str, str], Any] | None = None,
) -> AsyncIterator[tuple[Any, str]]:
    """
    Open a Vertex AI Gemini Live bidirectional session using the configured fallback ladder.
    Authenticates via Application Default Credentials (never logs tokens or credentials).
    """
    project = settings.google_cloud_project.strip()
    location = settings.google_cloud_location.strip()
    if not project or not location:
        raise DomainError(
            status_code=503,
            error_code="VERTEX_CONFIG_MISSING",
            message="Vertex AI project and location are not configured on the server.",
            retryable=False,
        )

    client = (
        client_factory(project, location)
        if client_factory
        else genai.Client(
            vertexai=True,
            project=project,
            location=location,
        )
    )
    config = build_live_connect_config(settings)
    models = ordered_live_models(settings)
    last_error: Exception | None = None

    for model_name in models:
        try:
            async with client.aio.live.connect(model=model_name, config=config) as session:
                logger.info(
                    "Vertex AI Gemini Live session established project=%s location=%s model=%s",
                    project,
                    location,
                    model_name,
                )
                yield session, model_name
                return
        except Exception as exc:
            if _is_credentials_error(exc):
                logger.error(
                    "Vertex AI credentials unavailable project=%s location=%s "
                    "model=%s type=%s detail=%s",
                    project,
                    location,
                    model_name,
                    type(exc).__name__,
                    _safe_error_log_detail(exc),
                )
                raise DomainError(
                    status_code=503,
                    error_code="VERTEX_CREDENTIALS_MISSING",
                    message=(
                        "Google Cloud Application Default Credentials are not configured "
                        "on the server."
                    ),
                    retryable=False,
                ) from exc
            if not is_recoverable_genai_error(exc):
                logger.error(
                    "Non-recoverable Vertex AI Live error project=%s location=%s "
                    "model=%s type=%s code=%s detail=%s",
                    project,
                    location,
                    model_name,
                    type(exc).__name__,
                    getattr(exc, "code", None),
                    _safe_error_log_detail(exc),
                )
                if _is_permission_or_billing_error(exc):
                    raise DomainError(
                        status_code=503,
                        error_code="VERTEX_ACCESS_DENIED",
                        message=(
                            "Vertex AI access or billing check failed on the configured "
                            "Google Cloud project. Verify API enablement, IAM, and billing."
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
                "Recoverable Vertex AI Live failure project=%s location=%s "
                "model=%s (%s); trying next fallback",
                project,
                location,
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
