"""Signed HMAC-SHA256 session token issuance and constant-time verification."""

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass

from backend.app.domain.models import DomainError


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


@dataclass(frozen=True)
class VerifiedSessionClaims:
    """Validated claims extracted from a signed session token."""

    session_id: str
    issued_at: int
    expires_at: int


class SessionTokenService:
    """Issues and verifies tamper-evident HMAC-SHA256 session tokens with expiry."""

    def __init__(self, *, secret: str, ttl_seconds: int) -> None:
        if len(secret.strip()) < 16:
            raise ValueError("Session secret must be at least 16 characters.")
        self._secret = secret.encode("utf-8")
        self._ttl_seconds = ttl_seconds

    @property
    def ttl_seconds(self) -> int:
        return self._ttl_seconds

    def issue_token(self, session_id: str, *, now_epoch: int | None = None) -> tuple[str, int]:
        """Return (signed_token, expires_at_epoch) for a server-created session."""
        iat = now_epoch if now_epoch is not None else int(time.time())
        exp = iat + self._ttl_seconds
        payload = {"sid": session_id, "iat": iat, "exp": exp}
        encoded_payload = _b64url_encode(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )
        sig = hmac.new(self._secret, encoded_payload.encode("ascii"), hashlib.sha256).digest()
        return f"{encoded_payload}.{_b64url_encode(sig)}", exp

    def verify_token(
        self, token: str, *, now_epoch: int | None = None
    ) -> VerifiedSessionClaims:
        """Verify HMAC signature and expiry in constant time; raise 401 DomainError on failure."""
        if not token or "." not in token:
            raise DomainError(
                status_code=401,
                error_code="INVALID_SESSION",
                message="Malformed session token.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        parts = token.split(".")
        if len(parts) != 2:
            raise DomainError(
                status_code=401,
                error_code="INVALID_SESSION",
                message="Malformed session token.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        encoded_payload, encoded_sig = parts
        expected_sig = hmac.new(
            self._secret, encoded_payload.encode("ascii"), hashlib.sha256
        ).digest()

        try:
            provided_sig = _b64url_decode(encoded_sig)
        except Exception as exc:
            raise DomainError(
                status_code=401,
                error_code="INVALID_SESSION",
                message="Malformed session signature.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        if not hmac.compare_digest(provided_sig, expected_sig):
            raise DomainError(
                status_code=401,
                error_code="INVALID_SESSION",
                message="Invalid session signature.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        try:
            payload = json.loads(_b64url_decode(encoded_payload).decode("utf-8"))
            sid = str(payload["sid"])
            iat = int(payload["iat"])
            exp = int(payload["exp"])
        except Exception as exc:
            raise DomainError(
                status_code=401,
                error_code="INVALID_SESSION",
                message="Corrupt session payload.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        now = now_epoch if now_epoch is not None else int(time.time())
        if now >= exp:
            raise DomainError(
                status_code=401,
                error_code="SESSION_EXPIRED",
                message="Operational session has expired. Please start a new session.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return VerifiedSessionClaims(session_id=sid, issued_at=iat, expires_at=exp)
