"""Core shared Pydantic models, canonical domain enums, and strict schema validation."""

import math
import re
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    field_validator,
)

E164_PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")
FOUR_DIGIT_PIN_RE = re.compile(r"^\d{4}$")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
ORDER_ID_RE = re.compile(r"^ORD-[A-Za-z0-9-]{2,40}$")
DRAFT_ID_RE = re.compile(r"^DRF-[A-Za-z0-9-]{2,40}$")
TARGET_ID_RE = re.compile(r"^(?:ORD|DRF)-[A-Za-z0-9-]{2,40}$")
QUOTE_HASH_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
TWILIO_SID_RE = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
ISO_UTC_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$")
# Structured names/IDs: non-empty, requires a word char, rejects HTML/script chars.
STRUCTURED_TEXT_RE = re.compile(r"^(?=.*[\w\u0900-\u097F])[^\x00-\x1f\x7f<>{}\[\]\\;=`]+$")


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted in canonical ISO-8601 Z notation."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_plain_text(
    value: Any,
    field_name: str,
    max_len: int = 100,
    *,
    min_len: int = 1,
    pattern: re.Pattern[str] | None = None,
) -> str:
    """Strictly validate string type, control chars, length bounds, and format without stripping."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{field_name} must not contain control characters.")
    if len(value) > max_len:
        raise ValueError(f"{field_name} must not exceed {max_len} characters.")
    trimmed = value.strip()
    if len(trimmed) < min_len:
        raise ValueError(f"{field_name} must be at least {min_len} non-whitespace characters.")
    if pattern is not None and not pattern.match(trimmed):
        raise ValueError(f"{field_name} contains disallowed characters or invalid format.")
    return trimmed


def clean_plain_text(value: Any, field_name: str, max_len: int = 100) -> str:
    """Backward-compatible strict plain-text validator rejecting disallowed input."""
    return validate_plain_text(value, field_name, max_len=max_len)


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


def validate_optional_four_digit_pin(value: Any) -> str | None:
    """Validate optional 4-digit numeric Owner PIN strictly without coercing or trimming."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("PIN must be a 4-digit string.")
    if not FOUR_DIGIT_PIN_RE.match(value):
        raise ValueError("PIN must be exactly 4 numeric digits.")
    return value


def _validate_finite_number(value: int | float) -> float:
    if isinstance(value, bool) or not math.isfinite(float(value)):
        raise ValueError("Numeric value must be finite.")
    return float(value)


FiniteFloat = Annotated[StrictFloat | StrictInt, AfterValidator(_validate_finite_number)]


class StrictRequestModel(BaseModel):
    """Base schema forbidding unknown extra fields across all external inputs."""

    model_config = ConfigDict(extra="forbid")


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


class PaymentTerms(StrEnum):
    """Commercial payment schedule for workshop orders."""

    ADVANCE_ONLY = "ADVANCE_ONLY"
    PARTIAL_ADVANCE = "PARTIAL_ADVANCE"
    CREDIT_UDHAAR = "CREDIT_UDHAAR"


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
    is_custom_pricing: bool = False
    payment_terms: PaymentTerms = PaymentTerms.ADVANCE_ONLY
    credit_days: int = Field(default=0, ge=0, le=180)
    approval_reasons: list[str] = Field(default_factory=list)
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
    is_custom_pricing: bool = False
    custom_quoted_amount: float | None = Field(default=None, ge=0)
    payment_terms: PaymentTerms = PaymentTerms.ADVANCE_ONLY
    credit_days: int = Field(default=0, ge=0, le=180)
    approval_reasons: list[str] = Field(default_factory=list)
    approval_status: ApprovalStatus
    quote_hash: str
    customer_name: str | None = None
    customer_phone: str | None = None
    approval_requested_at: float | None = None
    approval_expires_at: float | None = None
    finalized_order_id: str | None = None


class ApprovalRequest(StrictRequestModel):
    """Request body for POST /api/v1/orders/{target_id}/approval."""

    decision: ApprovalDecision
    pin: StrictStr | None = None
    quote_hash: StrictStr | None = None

    @field_validator("pin")
    @classmethod
    def _validate_pin(cls, value: str | None) -> str | None:
        return validate_optional_four_digit_pin(value)

    @field_validator("quote_hash")
    @classmethod
    def _validate_quote_hash(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not QUOTE_HASH_RE.match(value):
            raise ValueError("quote_hash must match ^[A-Za-z0-9_-]{4,64}$.")
        return value


class ApprovalResponse(BaseModel):
    """Response body for POST /api/v1/orders/{target_id}/approval."""

    target_id: str
    approval_status: ApprovalStatus
    resolved_at: str
    order_committed: bool = False


class CustomerUpdateRequest(StrictRequestModel):
    """Request body for PATCH /api/v1/orders/{order_id}/customer."""

    customer_name: StrictStr
    customer_phone: StrictStr

    @field_validator("customer_name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return validate_plain_text(
            value,
            "customer_name",
            max_len=100,
            pattern=STRUCTURED_TEXT_RE,
        )

    @field_validator("customer_phone")
    @classmethod
    def _validate_phone(cls, value: str) -> str:
        if CONTROL_CHAR_RE.search(value) or not E164_PHONE_RE.match(value):
            raise ValueError("customer_phone must use strict E.164 format (e.g., +919876543210).")
        return value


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


class SessionCreateRequest(StrictRequestModel):
    """Request body for POST /api/v1/auth/session."""

    role: UserRole = UserRole.SALESPERSON
    mode: ConsoleMode = ConsoleMode.SHOWROOM
    pin: StrictStr | None = None

    @field_validator("pin")
    @classmethod
    def _validate_optional_pin(cls, value: str | None) -> str | None:
        return validate_optional_four_digit_pin(value)


class SessionRoleUpdateRequest(StrictRequestModel):
    """Request body for POST /api/v1/auth/role."""

    role: UserRole
    mode: ConsoleMode | None = None
    pin: StrictStr | None = None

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


class WsClientEventType(StrEnum):
    """Canonical client-to-server WebSocket control message types."""

    PING = "PING"
    CONTEXT_UPDATE = "CONTEXT_UPDATE"
    SESSION_START = "SESSION_START"
    SESSION_STOP = "SESSION_STOP"
    TEXT_PROMPT = "TEXT_PROMPT"
    PIN_APPROVAL = "PIN_APPROVAL"


class WsEnvelopeModel(StrictRequestModel):
    """Strict top-level WebSocket text frame envelope."""

    type: WsClientEventType
    payload: dict[str, Any] = Field(default_factory=dict)
    ts: StrictStr | None = None

    @field_validator("ts")
    @classmethod
    def _validate_ts(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not ISO_UTC_TS_RE.match(value):
            raise ValueError("ts must use ISO-8601 UTC format.")
        return value


class WsPingPayload(StrictRequestModel):
    """Strict payload schema for PING WebSocket events."""

    client_ts: FiniteFloat | StrictStr | None = None

    @field_validator("client_ts")
    @classmethod
    def _validate_client_ts(cls, value: float | str | None) -> float | str | None:
        if isinstance(value, str):
            return validate_plain_text(value, "client_ts", max_len=64)
        return value


class WsSessionStartPayload(StrictRequestModel):
    """Strict payload schema for SESSION_START WebSocket events."""

    mode: ConsoleMode | None = None
    role: UserRole | None = None


class WsSessionStopPayload(StrictRequestModel):
    """Strict payload schema for SESSION_STOP WebSocket events."""


class WsContextUpdatePayload(StrictRequestModel):
    """Strict payload schema for CONTEXT_UPDATE WebSocket events."""

    mode: ConsoleMode | None = None
    role: UserRole | None = None


class WsTextPromptPayload(StrictRequestModel):
    """Strict payload schema for TEXT_PROMPT WebSocket events."""

    text: StrictStr

    @field_validator("text")
    @classmethod
    def _validate_text(cls, value: str) -> str:
        return validate_plain_text(value, "text", max_len=500)


class WsPinApprovalPayload(StrictRequestModel):
    """Strict payload schema for PIN_APPROVAL WebSocket events."""

    draft_id: StrictStr
    decision: ApprovalDecision
    pin: StrictStr | None = None
    quote_hash: StrictStr | None = None

    @field_validator("draft_id")
    @classmethod
    def _validate_draft_id(cls, value: str) -> str:
        if not DRAFT_ID_RE.match(value):
            raise ValueError("draft_id must match ^DRF-[A-Za-z0-9-]{2,40}$.")
        return value

    @field_validator("pin")
    @classmethod
    def _validate_pin(cls, value: str | None) -> str | None:
        return validate_optional_four_digit_pin(value)

    @field_validator("quote_hash")
    @classmethod
    def _validate_quote_hash(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not QUOTE_HASH_RE.match(value):
            raise ValueError("quote_hash must match ^[A-Za-z0-9_-]{4,64}$.")
        return value


class CheckSlabInventoryArgs(StrictRequestModel):
    """Strict tool argument schema for check_slab_inventory."""

    marble_type: StrictStr
    min_height_inches: FiniteFloat = Field(gt=0, le=1000)

    @field_validator("marble_type")
    @classmethod
    def _validate_marble(cls, value: str) -> str:
        return validate_plain_text(value, "marble_type", max_len=60, pattern=STRUCTURED_TEXT_RE)


class CalculateMoortiQuoteArgs(StrictRequestModel):
    """Strict tool argument schema for calculate_moorti_quote."""

    deity_name: StrictStr
    size_inches: FiniteFloat = Field(gt=0, le=500)
    marble_type: StrictStr
    intricacy_tier: IntricacyTier = IntricacyTier.STANDARD
    discount_pct: FiniteFloat = Field(default=0.0, ge=0.0, le=100.0)
    custom_quoted_amount: FiniteFloat | None = Field(default=None, gt=0, le=50_000_000)
    payment_terms: PaymentTerms = PaymentTerms.ADVANCE_ONLY
    credit_days: StrictInt = Field(default=0, ge=0, le=180)

    @field_validator("deity_name")
    @classmethod
    def _validate_deity(cls, value: str) -> str:
        return validate_plain_text(value, "deity_name", max_len=80, pattern=STRUCTURED_TEXT_RE)

    @field_validator("marble_type")
    @classmethod
    def _validate_marble(cls, value: str) -> str:
        return validate_plain_text(value, "marble_type", max_len=60, pattern=STRUCTURED_TEXT_RE)


class RequestOwnerApprovalArgs(StrictRequestModel):
    """Strict tool argument schema for request_owner_approval."""

    draft_id: StrictStr | None = None
    discount_pct: FiniteFloat = Field(default=0.0, ge=0.0, le=100.0)
    is_custom_pricing: StrictBool = False
    custom_quoted_amount: FiniteFloat | None = Field(default=None, gt=0, le=50_000_000)
    payment_terms: PaymentTerms = PaymentTerms.ADVANCE_ONLY
    credit_days: StrictInt = Field(default=0, ge=0, le=180)
    reason: StrictStr = "Customer requested custom pricing, higher discount, or credit terms."

    @field_validator("draft_id")
    @classmethod
    def _validate_draft_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not DRAFT_ID_RE.match(value):
            raise ValueError("draft_id must match ^DRF-[A-Za-z0-9-]{2,40}$.")
        return value

    @field_validator("reason")
    @classmethod
    def _validate_reason(cls, value: str) -> str:
        return validate_plain_text(value, "reason", max_len=300)


class FinalizeOrderArgs(StrictRequestModel):
    """Strict tool argument schema for finalize_order_and_receipt."""

    draft_id: StrictStr | None = None
    customer_name: StrictStr
    customer_phone: StrictStr
    assigned_karigar: StrictStr = "Mahesh Kumawat"

    @field_validator("draft_id")
    @classmethod
    def _validate_draft_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not DRAFT_ID_RE.match(value):
            raise ValueError("draft_id must match ^DRF-[A-Za-z0-9-]{2,40}$.")
        return value

    @field_validator("customer_name")
    @classmethod
    def _validate_customer_name(cls, value: str) -> str:
        return validate_plain_text(
            value,
            "customer_name",
            max_len=100,
            pattern=STRUCTURED_TEXT_RE,
        )

    @field_validator("customer_phone")
    @classmethod
    def _validate_customer_phone(cls, value: str) -> str:
        if CONTROL_CHAR_RE.search(value) or not E164_PHONE_RE.match(value):
            raise ValueError("customer_phone must use strict E.164 format (e.g., +919876543210).")
        return value

    @field_validator("assigned_karigar")
    @classmethod
    def _validate_karigar(cls, value: str) -> str:
        return validate_plain_text(
            value,
            "assigned_karigar",
            max_len=80,
            pattern=STRUCTURED_TEXT_RE,
        )


class UpdateKarigarStageArgs(StrictRequestModel):
    """Strict tool argument schema for update_karigar_stage."""

    order_id: StrictStr
    to_stage: CarvingStage
    karigar_name: StrictStr
    voice_transcript: StrictStr | None = None

    @field_validator("order_id")
    @classmethod
    def _validate_order_ref(cls, value: str) -> str:
        return validate_plain_text(value, "order_id", max_len=60, pattern=STRUCTURED_TEXT_RE)

    @field_validator("karigar_name")
    @classmethod
    def _validate_karigar_name(cls, value: str) -> str:
        return validate_plain_text(value, "karigar_name", max_len=80, pattern=STRUCTURED_TEXT_RE)

    @field_validator("voice_transcript")
    @classmethod
    def _validate_transcript(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_plain_text(value, "voice_transcript", max_len=300)


EMAIL_CONTACT_RE = re.compile(
    r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$"
)


class DataDeletionStatus(StrEnum):
    """Lifecycle status for a customer DPDP Act 2023 erasure request."""

    RECEIVED = "RECEIVED"


class DataDeletionRequest(StrictRequestModel):
    """Strict validated payload for POST /api/v1/privacy/deletion-request."""

    requester_name: StrictStr
    contact: StrictStr
    order_id: StrictStr | None = None
    reason: StrictStr | None = None
    consent_confirmed: StrictBool

    @field_validator("requester_name")
    @classmethod
    def _validate_requester_name(cls, value: str) -> str:
        return validate_plain_text(
            value,
            "requester_name",
            max_len=100,
            pattern=STRUCTURED_TEXT_RE,
        )

    @field_validator("contact")
    @classmethod
    def _validate_contact(cls, value: str) -> str:
        if CONTROL_CHAR_RE.search(value):
            raise ValueError("contact must not contain control characters.")
        trimmed = value.strip()
        if not (E164_PHONE_RE.match(trimmed) or EMAIL_CONTACT_RE.match(trimmed)):
            raise ValueError(
                "contact must be a valid E.164 phone (e.g., +919829011223) or email address."
            )
        return trimmed

    @field_validator("order_id")
    @classmethod
    def _validate_optional_order_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if CONTROL_CHAR_RE.search(value):
            raise ValueError("order_id must not contain control characters.")
        trimmed = value.strip()
        if not trimmed:
            return None
        if not ORDER_ID_RE.match(trimmed):
            raise ValueError("order_id must match ^ORD-[A-Za-z0-9-]{2,40}$.")
        return trimmed

    @field_validator("reason")
    @classmethod
    def _validate_optional_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if CONTROL_CHAR_RE.search(value):
            raise ValueError("reason must not contain control characters.")
        trimmed = value.strip()
        if not trimmed:
            return None
        if "<" in trimmed or ">" in trimmed:
            raise ValueError("reason contains disallowed HTML characters.")
        if len(trimmed) > 300:
            raise ValueError("reason must not exceed 300 characters.")
        return trimmed

    @field_validator("consent_confirmed")
    @classmethod
    def _validate_consent_confirmed(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError(
                "Explicit consent confirmation is required to submit a data deletion request."
            )
        return True


class DataDeletionResponse(BaseModel):
    """Response envelope returned after storing a DPDP data deletion request."""

    request_id: str
    status: DataDeletionStatus
    sla_days: int
    recorded_at: str
    message: str

