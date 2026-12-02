"""Server-side policy enforcement, constant-time PIN verification, and rate limiting."""

import hashlib
import hmac
import math
import secrets
import time
from collections import defaultdict, deque

from backend.app.domain.models import (
    ApprovalDecision,
    ApprovalStatus,
    DomainError,
    QuoteDraft,
    UserRole,
)
from backend.app.services.session_manager import SessionPolicyState

PBKDF2_PREFIX = "pbkdf2_sha256"
DEFAULT_PBKDF2_ITERATIONS = 120_000


def hash_owner_pin(pin: str, *, iterations: int = DEFAULT_PBKDF2_ITERATIONS) -> str:
    """Create a salted PBKDF2-HMAC-SHA256 hash string for OWNER_PIN_HASH storage."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        pin.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return f"{PBKDF2_PREFIX}${iterations}${salt}${digest}"


def verify_owner_pin(pin: str, stored_hash: str) -> bool:
    """Verify a 4-digit PIN in constant time against a salted PBKDF2-HMAC-SHA256 hash."""
    if not stored_hash or not pin:
        return False
    parts = stored_hash.strip().split("$")
    if len(parts) != 4 or parts[0] != PBKDF2_PREFIX:
        return False
    try:
        iterations = int(parts[1])
    except ValueError:
        return False
    if iterations < 10_000:
        return False
    salt, expected_digest = parts[2], parts[3]
    computed_digest = hashlib.pbkdf2_hmac(
        "sha256",
        pin.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(computed_digest, expected_digest)


class SlidingWindowRateLimiter:
    """In-memory sliding-window rate limiter for single-container MVP enforcement."""

    def __init__(self, *, max_events: int, window_seconds: int) -> None:
        self._max_events = max_events
        self._window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, bucket: deque[float], now: float) -> None:
        cutoff = now - self._window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def check_allowed(self, key: str, *, error_code: str, message: str) -> None:
        """Raise 429 DomainError with Retry-After if key exceeded max_events in window."""
        now = time.monotonic()
        bucket = self._buckets[key]
        self._prune(bucket, now)
        if len(bucket) >= self._max_events:
            retry_after = max(1, math.ceil(self._window_seconds - (now - bucket[0])))
            raise DomainError(
                status_code=429,
                error_code=error_code,
                message=message,
                retryable=True,
                headers={"Retry-After": str(retry_after)},
            )

    def record(self, key: str) -> None:
        """Record an event timestamp for the given key."""
        now = time.monotonic()
        bucket = self._buckets[key]
        self._prune(bucket, now)
        bucket.append(now)

    def reset(self, key: str) -> None:
        """Clear recorded events for key (e.g., upon successful PIN verification)."""
        self._buckets.pop(key, None)


class PolicyService:
    """Enforces 5% discount thresholds, owner PIN authorization, and commit eligibility."""

    def __init__(
        self,
        *,
        max_auto_discount_pct: float,
        owner_pin_hash: str,
        approval_timeout_seconds: int = 30,
    ) -> None:
        self._max_auto_discount_pct = max_auto_discount_pct
        self._owner_pin_hash = owner_pin_hash
        self._approval_timeout_seconds = approval_timeout_seconds
        self.pin_limiter = SlidingWindowRateLimiter(max_events=5, window_seconds=300)
        self.receipt_retry_limiter = SlidingWindowRateLimiter(max_events=3, window_seconds=60)

    @property
    def max_auto_discount_pct(self) -> float:
        return self._max_auto_discount_pct

    @property
    def approval_timeout_seconds(self) -> int:
        return self._approval_timeout_seconds

    def requires_owner_approval(self, discount_pct: float) -> bool:
        """Return True if requested discount exceeds standard auto-approval threshold."""
        return discount_pct > self._max_auto_discount_pct

    def authorize_pin_approval(self, *, role: UserRole, pin: str | None, rate_key: str) -> None:
        """Validate SHOP_OWNER role, rate limits, and constant-time PIN hash."""
        if role != UserRole.SHOP_OWNER:
            raise DomainError(
                status_code=403,
                error_code="OWNER_ROLE_REQUIRED",
                message="Only Shop Owner role context may approve out-of-policy discounts.",
            )
        if not self._owner_pin_hash.strip():
            raise DomainError(
                status_code=403,
                error_code="OWNER_PIN_NOT_CONFIGURED",
                message="Manual Owner PIN approval is not configured on this server.",
            )

        self.pin_limiter.check_allowed(
            rate_key,
            error_code="PIN_LOCKED",
            message="Too many incorrect Owner PIN attempts. Please try again later.",
        )

        if not pin or not verify_owner_pin(pin, self._owner_pin_hash):
            self.pin_limiter.record(rate_key)
            raise DomainError(
                status_code=403,
                error_code="INVALID_OWNER_PIN",
                message="Incorrect Owner PIN — discount remains pending.",
            )

        self.pin_limiter.reset(rate_key)

    def assert_order_can_finalize(
        self,
        *,
        draft: QuoteDraft,
        role: UserRole,
        expected_quote_hash: str | None = None,
    ) -> None:
        """Ensure server-side policy invariants hold before committing ledger or sending receipt."""
        if role not in (UserRole.SALESPERSON, UserRole.SHOP_OWNER):
            raise DomainError(
                status_code=403,
                error_code="ROLE_FORBIDDEN",
                message="Workshop Supervisors cannot finalize showroom orders.",
            )
        if expected_quote_hash and draft.quote_hash != expected_quote_hash:
            raise DomainError(
                status_code=409,
                error_code="QUOTE_HASH_MISMATCH",
                message="Quote parameters changed; fresh approval is required.",
            )
        if self.requires_owner_approval(draft.discount_pct):
            if draft.approval_status != ApprovalStatus.OWNER_APPROVED:
                raise DomainError(
                    status_code=403,
                    error_code="POLICY_APPROVAL_REQUIRED",
                    message=(
                        f"Discount {draft.discount_pct}% exceeds {self._max_auto_discount_pct}% "
                        "and requires Shop Owner approval before finalizing."
                    ),
                )
        elif draft.approval_status == ApprovalStatus.REJECTED:
            raise DomainError(
                status_code=409,
                error_code="QUOTE_REJECTED",
                message="Rejected quotes cannot be finalized.",
            )

    def resolve_session_draft_decision(
        self,
        *,
        session: SessionPolicyState,
        draft_id: str,
        decision: ApprovalDecision,
        pin: str | None,
        quote_hash: str | None,
        rate_key: str,
    ) -> QuoteDraft:
        """Shared authoritative draft approval/rejection path for REST and WebSocket fallbacks."""
        if session.role != UserRole.SHOP_OWNER:
            raise DomainError(
                status_code=403,
                error_code="OWNER_ROLE_REQUIRED",
                message=(
                    "Only Shop Owner role context may approve or reject "
                    "out-of-policy discounts."
                ),
            )
        if session.active_draft is None or session.active_draft.draft_id != draft_id:
            raise DomainError(
                status_code=403,
                error_code="RESOURCE_OWNERSHIP_DENIED",
                message="Draft does not belong to this active session.",
            )
        if decision == ApprovalDecision.APPROVE:
            self.authorize_pin_approval(role=session.role, pin=pin, rate_key=rate_key)
        return session.resolve_approval(
            approved=(decision == ApprovalDecision.APPROVE),
            quote_hash=quote_hash,
        )
