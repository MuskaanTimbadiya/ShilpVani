"""Core shared Pydantic models, canonical domain enums, and payload hygiene helpers."""

import re
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator

E164_PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")
FOUR_DIGIT_PIN_RE = re.compile(r"^\d{4}$")


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted in canonical ISO-8601 Z notation."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_optional_four_digit_pin(value: str | None) -> str | None:
    """Validate optional 4-digit numeric Owner PIN consistently across schemas."""
    if value is None:
        return None
    cleaned = value.strip()
    if not FOUR_DIGIT_PIN_RE.match(cleaned):
        raise ValueError("PIN must be exactly 4 numeric digits.")
    return cleaned


def sanitize_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Strip None values recursively so undefined/null attributes never pollute persistence."""
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        if value is None:
            continue
        if isinstance(value, dict):
            cleaned[key] = sanitize_payload(value)
        else:
            cleaned[key] = value
    return cleaned


def clean_plain_text(value: str, field_name: str, max_len: int = 100) -> str:
    """Normalize whitespace, strip ASCII control characters, and enforce non-empty bounds."""
    stripped = re.sub(r"[\x00-\x1f\x7f]", "", value).strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be empty.")
    if len(stripped) > max_len:
        raise ValueError(f"{field_name} must not exceed {max_len} characters.")
    return stripped


class UserRole(StrEnum):
    """Operational role context matching PRD Section 6."""

    SALESPERSON = "SALESPERSON"
    SUPERVISOR = "SUPERVISOR"
    SHOP_OWNER = "SHOP_OWNER"


class ConsoleMode(StrEnum):
    """Console emphasis mode matching PRD Section 5."""

    SHOWROOM = "SHOWROOM"
    WORKSHOP = "WORKSHOP"


class WhatsAppMode(StrEnum):
    """WhatsApp integration operational mode."""

    LIVE = "LIVE"
    SANDBOX = "SANDBOX"


class SlabStatus(StrEnum):
    """Inventory lifecycle state matching DATABASE.md Section 2.1."""

    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    CONSUMED = "CONSUMED"


class ApprovalStatus(StrEnum):
    """Discount policy approval state matching PRD Section 7.2."""

    AUTO_APPROVED = "AUTO_APPROVED"
    PENDING_OWNER = "PENDING_OWNER"
    OWNER_APPROVED = "OWNER_APPROVED"
    REJECTED = "REJECTED"


class CarvingStage(StrEnum):
    """Five canonical workshop carving stages matching PRD Section 3.4."""

    BLOCK_CUTTING = "BLOCK_CUTTING"
    ROUGH_CARVING = "ROUGH_CARVING"
    FINE_DETAILING = "FINE_DETAILING"
    POLISHING = "POLISHING"
    DISPATCH_READY = "DISPATCH_READY"


class ReceiptStatus(StrEnum):
    """WhatsApp receipt delivery state matching API.md and DATABASE.md."""

    NOT_SENT = "NOT_SENT"
    DISPATCHING = "DISPATCHING"
    SENT = "SENT"
    MOCK_SENT = "MOCK_SENT"
    DELIVERY_FAILED = "DELIVERY_FAILED"


class IntricacyTier(StrEnum):
    """Carving intricacy tiers used by deterministic quote pricing."""

    STANDARD = "STANDARD"
    DETAILED = "DETAILED"
    MASTERWORK = "MASTERWORK"


class ApprovalDecision(StrEnum):
    """Manual fallback approval decision."""

    APPROVE = "APPROVE"
    REJECT = "REJECT"


class ErrorDetail(BaseModel):
    """Structured field-level validation issue."""

    field: str
    issue: str


class ErrorEnvelope(BaseModel):
    """Canonical API and WebSocket error envelope defined in API.md Section 5.2."""

    error_code: str
    message: str
    details: list[ErrorDetail] = Field(default_factory=list)
    retryable: bool = False
    request_id: str | None = None


class DomainError(Exception):
    """Structured domain/application exception mapped cleanly to HTTP ErrorEnvelope."""

    def __init__(
        self,
        *,
        status_code: int,
        error_code: str,
        message: str,
        retryable: bool = False,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        self.retryable = retryable
        self.headers = headers or {}


class HealthResponse(BaseModel):
    """Readiness and liveness payload returned by GET /api/v1/health."""

    status: str
    db: str
    whatsapp_mode: WhatsAppMode
    max_auto_discount_pct: float
    app_env: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class MarbleSlab(BaseModel):
    """Marble slab inventory row matching DATABASE.md Section 2.1."""

    slab_id: str
    marble_type: str
    height_inches: float = Field(gt=0)
    width_inches: float = Field(gt=0)
    depth_inches: float = Field(gt=0)
    rate_per_sqft: float = Field(gt=0)
    status: SlabStatus = SlabStatus.AVAILABLE


class InventoryListResponse(BaseModel):
    """Paginated response for GET /api/v1/inventory."""

    items: list[MarbleSlab]
    total: int
    limit: int
    offset: int
    has_more: bool


class MoortiOrder(BaseModel):
    """Committed moorti order row matching DATABASE.md Section 2.2."""

    order_id: str
    slab_id: str | None = None
    customer_name: str
    customer_phone: str
    deity_name: str
    size_inches: float = Field(gt=0)
    marble_type: str
    quoted_amount: float = Field(ge=0)
    discount_pct: float = Field(ge=0.0, le=100.0)
    approval_status: ApprovalStatus
    current_stage: CarvingStage
    assigned_karigar: str
    receipt_status: ReceiptStatus = ReceiptStatus.NOT_SENT
    updated_at: str


class OrderListResponse(BaseModel):
    """Paginated response for GET /api/v1/orders."""

    items: list[MoortiOrder]
    total: int
    limit: int
    offset: int
    has_more: bool


class ArtisanStageLog(BaseModel):
    """Immutable stage audit log row matching DATABASE.md Section 2.3."""

    log_id: str
    order_id: str
    karigar_name: str
    from_stage: CarvingStage | None = None
    to_stage: CarvingStage
    voice_transcript: str
    timestamp: str


class StageLogListResponse(BaseModel):
    """Paginated response for GET /api/v1/orders/{order_id}/logs."""

    order_id: str
    items: list[ArtisanStageLog]
    total: int
    limit: int
    offset: int
    has_more: bool


class QuoteDraft(BaseModel):
    """Ephemeral conversational quote held in SessionPolicyState prior to commit."""

    draft_id: str
    slab_id: str | None = None
    deity_name: str
    size_inches: float = Field(gt=0)
    marble_type: str
    intricacy_tier: IntricacyTier = IntricacyTier.STANDARD
    base_amount: float = Field(ge=0)
    discount_pct: float = Field(ge=0.0, le=100.0)
    quoted_amount: float = Field(ge=0)
    margin_impact_inr: float = Field(ge=0)
    approval_status: ApprovalStatus
    quote_hash: str
    customer_name: str | None = None
    customer_phone: str | None = None
    approval_requested_at: float | None = None
    approval_expires_at: float | None = None
    finalized_order_id: str | None = None


class ApprovalRequest(BaseModel):
    """Request body for POST /api/v1/orders/{target_id}/approval."""

    decision: ApprovalDecision
    pin: str | None = None
    quote_hash: str | None = None

    @field_validator("pin")
    @classmethod
    def _validate_pin(cls, value: str | None) -> str | None:
        return validate_optional_four_digit_pin(value)


class ApprovalResponse(BaseModel):
    """Response body for POST /api/v1/orders/{target_id}/approval."""

    target_id: str
    approval_status: ApprovalStatus
    resolved_at: str
    order_committed: bool = False


class CustomerUpdateRequest(BaseModel):
    """Request body for PATCH /api/v1/orders/{order_id}/customer."""

    customer_name: str
    customer_phone: str

    @field_validator("customer_name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return clean_plain_text(value, "customer_name", max_len=100)

    @field_validator("customer_phone")
    @classmethod
    def _validate_phone(cls, value: str) -> str:
        cleaned = value.strip()
        if not E164_PHONE_RE.match(cleaned):
            raise ValueError("customer_phone must use E.164 format (e.g., +919876543210).")
        return cleaned


class CustomerUpdateResponse(BaseModel):
    """Response body for PATCH /api/v1/orders/{order_id}/customer."""

    order_id: str
    customer_name: str
    customer_phone: str
    updated_at: str


class RetryReceiptResponse(BaseModel):
    """Response body for POST /api/v1/orders/{order_id}/retry-receipt."""

    order_id: str
    receipt_status: ReceiptStatus
    updated_at: str
    preview_text: str | None = None


class SessionCreateRequest(BaseModel):
    """Request body for POST /api/v1/auth/session."""

    role: UserRole = UserRole.SALESPERSON
    mode: ConsoleMode = ConsoleMode.SHOWROOM
    pin: str | None = None

    @field_validator("pin")
    @classmethod
    def _validate_optional_pin(cls, value: str | None) -> str | None:
        return validate_optional_four_digit_pin(value)


class SessionRoleUpdateRequest(BaseModel):
    """Request body for POST /api/v1/auth/role."""

    role: UserRole
    mode: ConsoleMode | None = None
    pin: str | None = None

    @field_validator("pin")
    @classmethod
    def _validate_optional_pin(cls, value: str | None) -> str | None:
        return validate_optional_four_digit_pin(value)


class SessionInfoResponse(BaseModel):
    """Authenticated operational session summary."""

    session_id: str
    role: UserRole
    mode: ConsoleMode
    expires_at: str
    owner_verified: bool
    session_token: str | None = None

