"""Server-side policy enforcement, constant-time PIN verification, and rate limiting."""

import hashlib
import hmac
import secrets

from backend.app.domain.models import (
    ApprovalDecision,
    ApprovalStatus,
    DomainError,
    PaymentTerms,
    QuoteDraft,
    UserRole,
)
from backend.app.domain.rate_limit import (
    ExponentialBackoffRateLimiter,
    SlidingWindowRateLimiter,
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


class PolicyService:
    """Enforces discount thresholds, owner PIN authorization, and commit eligibility."""

    def __init__(
        self,
        *,
        max_auto_discount_pct: float,
        owner_pin_hash: str,
        approval_timeout_seconds: int = 30,
        pin_limiter: ExponentialBackoffRateLimiter | SlidingWindowRateLimiter | None = None,
        receipt_retry_limiter: SlidingWindowRateLimiter | None = None,
    ) -> None:
        self._max_auto_discount_pct = max_auto_discount_pct
        self._owner_pin_hash = owner_pin_hash
        self._approval_timeout_seconds = approval_timeout_seconds
        self.pin_limiter = pin_limiter or ExponentialBackoffRateLimiter(
            max_events=5,
            window_seconds=300,
            backoff_base_seconds=30,
            backoff_multiplier=2.0,
            backoff_max_seconds=900,
            post_backoff_allowance="single",
        )
        self.receipt_retry_limiter = receipt_retry_limiter or SlidingWindowRateLimiter(
            max_events=3,
            window_seconds=60,
        )

    @property
    def max_auto_discount_pct(self) -> float:
        return self._max_auto_discount_pct

    @property
    def approval_timeout_seconds(self) -> int:
        return self._approval_timeout_seconds

    def requires_owner_approval(
        self,
        discount_pct: float,
        *,
        is_custom_pricing: bool = False,
        payment_terms: PaymentTerms = PaymentTerms.ADVANCE_ONLY,
        credit_days: int = 0,
    ) -> bool:
        """Return True if discount exceeds cap OR quote uses custom pricing or credit/udhaar."""
        return bool(
            discount_pct > self._max_auto_discount_pct
            or is_custom_pricing
            or payment_terms == PaymentTerms.CREDIT_UDHAAR
            or credit_days > 0
        )

    def authorize_pin_approval(
        self,
        *,
        role: UserRole,
        pin: str | None,
        rate_key: str,
        account_key: str | None = None,
    ) -> None:
        """Validate SHOP_OWNER role, dual IP/account backoff limits, and constant-time PIN hash."""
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

        keys = [rate_key]
        if account_key and account_key != rate_key:
            keys.append(account_key)

        lock_errors: list[DomainError] = []
        for key in keys:
            try:
                self.pin_limiter.check_allowed(
                    key,
                    error_code="PIN_LOCKED",
                    message="Too many incorrect Owner PIN attempts. Please wait and try again.",
                )
            except DomainError as exc:
                lock_errors.append(exc)
        if lock_errors:
            raise max(lock_errors, key=lambda err: int(err.headers.get("Retry-After", "0")))

        if not pin or not verify_owner_pin(pin, self._owner_pin_hash):
            for key in keys:
                self.pin_limiter.record(key)
            raise DomainError(
                status_code=403,
                error_code="INVALID_OWNER_PIN",
                message="Incorrect Owner PIN — discount remains pending.",
            )

        for key in keys:
            self.pin_limiter.reset(key)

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
        if self.requires_owner_approval(
            draft.discount_pct,
            is_custom_pricing=draft.is_custom_pricing,
            payment_terms=draft.payment_terms,
            credit_days=draft.credit_days,
        ):
            if draft.approval_status != ApprovalStatus.OWNER_APPROVED:
                triggers: list[str] = []
                if draft.discount_pct > self._max_auto_discount_pct:
                    triggers.append(
                        f"discount {draft.discount_pct}% exceeds {self._max_auto_discount_pct}%"
                    )
                if draft.is_custom_pricing:
                    triggers.append("custom pricing override")
                if draft.payment_terms == PaymentTerms.CREDIT_UDHAAR or draft.credit_days > 0:
                    label = (
                        f"credit/udhaar ({draft.credit_days} days)"
                        if draft.credit_days
                        else "credit/udhaar"
                    )
                    triggers.append(label)
                reason_text = ", ".join(triggers) or "policy restriction"
                raise DomainError(
                    status_code=403,
                    error_code="POLICY_APPROVAL_REQUIRED",
                    message=(
                        f"Order blocked ({reason_text}): Shop Owner approval is required "
                        "before finalizing."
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
        account_key: str | None = None,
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
            self.authorize_pin_approval(
                role=session.role,
                pin=pin,
                rate_key=rate_key,
                account_key=account_key,
            )
        return session.resolve_approval(
            approved=(decision == ApprovalDecision.APPROVE),
            quote_hash=quote_hash,
        )
