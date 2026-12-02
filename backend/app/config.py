"""Typed runtime configuration loaded strictly from environment variables."""

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings validated at startup with zero hardcoded secrets."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "staging", "production"] = "development"
    port: int = Field(default=8080, ge=1, le=65535)
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Session & Authentication configuration
    session_secret: str = ""
    session_ttl_seconds: int = Field(default=28800, ge=60, le=86400)

    # Gemini Live API configuration (secret injected via env / Secret Manager)
    gemini_api_key: str = ""
    gemini_live_primary_model: str = "gemini-live-2.5-flash-preview"
    gemini_live_fallback_models: str = "gemini-2.0-flash-live"

    # Database configuration
    database_url: str = "sqlite+aiosqlite:///./data/shilpvani.db"

    # Policy & Authorization
    max_auto_discount_pct: float = Field(default=5.0, ge=0.0, le=100.0)
    approval_timeout_seconds: int = Field(default=30, ge=5, le=300)
    owner_pin_hash: str = ""

    # Twilio WhatsApp configuration (optional; dry-run sandbox if unset)
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = "whatsapp:+14155238886"
    twilio_webhook_auth_enabled: bool = False
    twilio_status_callback_base_url: str = ""

    @model_validator(mode="after")
    def _ensure_ephemeral_dev_session_secret(self) -> "Settings":
        cleaned = self.session_secret.strip()
        if not cleaned:
            if self.app_env == "production":
                raise ValueError("SESSION_SECRET must be configured in production.")
            # Generate cryptographically random per-process secret in dev/test; never hardcode.
            self.session_secret = secrets.token_hex(32)
        elif self.app_env == "production" and len(cleaned) < 16:
            raise ValueError("SESSION_SECRET must be at least 16 characters in production.")
        return self

    @field_validator("allowed_origins")
    @classmethod
    def _strip_origins(cls, value: str) -> str:
        return value.strip()

    @property
    def cors_origins_list(self) -> list[str]:
        """Return parsed non-empty CORS origins, blocking insecure origins in production."""
        origins = [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]
        if self.app_env == "production":
            return [
                origin
                for origin in origins
                if origin.startswith("https://") and origin != "*"
            ]
        return origins

    @property
    def fallback_models_list(self) -> list[str]:
        """Return ordered fallback Gemini Live model identifiers."""
        return [m.strip() for m in self.gemini_live_fallback_models.split(",") if m.strip()]

    @property
    def whatsapp_mode(self) -> Literal["LIVE", "SANDBOX"]:
        """Determine whether live Twilio credentials are configured or sandbox dry-run applies."""
        if self.twilio_account_sid.strip() and self.twilio_auth_token.strip():
            return "LIVE"
        return "SANDBOX"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()
