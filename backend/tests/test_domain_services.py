"""Unit tests for deterministic quoting, policy gate, stage machine, and WhatsApp service."""

import pytest

from backend.app.config import Settings
from backend.app.domain.models import (
    ApprovalStatus,
    CarvingStage,
    DomainError,
    IntricacyTier,
    MoortiOrder,
    ReceiptStatus,
    UserRole,
)
from backend.app.domain.policy import PolicyService, hash_owner_pin, verify_owner_pin
from backend.app.domain.quoting import QuotingService
from backend.app.domain.stages import WorkshopStageService
from backend.app.services.session_manager import SessionManager
from backend.app.services.whatsapp import WhatsAppService, format_inr, mask_phone


def test_quoting_determinism_and_policy_threshold() -> None:
    """Verify <= 5% auto-approves, > 5% flags PENDING_OWNER, and quote_hash changes on pivot."""
    quoting = QuotingService(max_auto_discount_pct=5.0)
    draft_24 = quoting.calculate_quote(
        deity_name="Radha-Krishna",
        size_inches=24.0,
        marble_type="Makrana Albeta",
        rate_per_sqft=2400.0,
        intricacy_tier=IntricacyTier.DETAILED,
        discount_pct=5.0,
    )
    assert draft_24.approval_status == ApprovalStatus.AUTO_APPROVED
    assert draft_24.margin_impact_inr == 0.0
    assert draft_24.quoted_amount < draft_24.base_amount

    draft_30_10pct = quoting.calculate_quote(
        deity_name="Radha-Krishna",
        size_inches=30.0,
        marble_type="Makrana Albeta",
        rate_per_sqft=2650.0,
        intricacy_tier=IntricacyTier.DETAILED,
        discount_pct=10.0,
    )
    assert draft_30_10pct.approval_status == ApprovalStatus.PENDING_OWNER
    assert draft_30_10pct.margin_impact_inr > 0.0
    assert draft_30_10pct.quote_hash != draft_24.quote_hash


def test_session_policy_invalidates_approval_when_barge_in_alters_quote() -> None:
    """Verify changing quote parameters after owner approval resets approval status."""
    quoting = QuotingService(max_auto_discount_pct=5.0)
    sessions = SessionManager()
    session = sessions.create_session()

    approved_draft = quoting.calculate_quote(
        deity_name="Radha-Krishna",
        size_inches=30.0,
        marble_type="Makrana Albeta",
        discount_pct=10.0,
    )
    session.set_draft(approved_draft)
    session.resolve_approval(approved=True, quote_hash=approved_draft.quote_hash)
    assert session.active_draft is not None
    assert session.active_draft.approval_status == ApprovalStatus.OWNER_APPROVED

    # Customer barges in and changes discount to 15% -> prior approval must not survive.
    revised_draft = quoting.calculate_quote(
        deity_name="Radha-Krishna",
        size_inches=30.0,
        marble_type="Makrana Albeta",
        discount_pct=15.0,
    )
    session.set_draft(revised_draft)
    assert session.active_draft.approval_status == ApprovalStatus.PENDING_OWNER


def test_owner_pin_verification_and_rate_limit_lockout() -> None:
    """Verify PBKDF2 PIN check and 5-failure lockout (429 PIN_LOCKED)."""
    pin_hash = hash_owner_pin("4829", iterations=20_000)
    assert verify_owner_pin("4829", pin_hash) is True
    assert verify_owner_pin("0000", pin_hash) is False

    policy = PolicyService(max_auto_discount_pct=5.0, owner_pin_hash=pin_hash)

    with pytest.raises(DomainError) as role_exc:
        policy.authorize_pin_approval(role=UserRole.SALESPERSON, pin="4829", rate_key="s1")
    assert role_exc.value.error_code == "OWNER_ROLE_REQUIRED"

    for _ in range(5):
        with pytest.raises(DomainError) as bad_exc:
            policy.authorize_pin_approval(role=UserRole.SHOP_OWNER, pin="1111", rate_key="s1")
        assert bad_exc.value.error_code == "INVALID_OWNER_PIN"

    with pytest.raises(DomainError) as lock_exc:
        policy.authorize_pin_approval(role=UserRole.SHOP_OWNER, pin="4829", rate_key="s1")
    assert lock_exc.value.status_code == 429
    assert lock_exc.value.error_code == "PIN_LOCKED"
    assert "Retry-After" in lock_exc.value.headers


def test_stage_machine_enforces_sequential_transitions_and_role() -> None:
    """Verify canonical 5-stage forward order and supervisor/owner role enforcement."""
    stages = WorkshopStageService()
    stages.validate_transition(
        role=UserRole.SUPERVISOR,
        current_stage=CarvingStage.FINE_DETAILING,
        target_stage=CarvingStage.POLISHING,
    )

    with pytest.raises(DomainError) as role_exc:
        stages.validate_transition(
            role=UserRole.SALESPERSON,
            current_stage=CarvingStage.FINE_DETAILING,
            target_stage=CarvingStage.POLISHING,
        )
    assert role_exc.value.status_code == 403

    with pytest.raises(DomainError) as skip_exc:
        stages.validate_transition(
            role=UserRole.SUPERVISOR,
            current_stage=CarvingStage.BLOCK_CUTTING,
            target_stage=CarvingStage.POLISHING,
        )
    assert skip_exc.value.status_code == 409
    assert skip_exc.value.error_code == "INVALID_STAGE_TRANSITION"


async def test_whatsapp_sandbox_and_failure_isolation() -> None:
    """Verify Indian INR formatting, phone masking, sandbox preview, and failure handling."""
    assert format_inr(145000) == "₹1,45,000"
    assert mask_phone("+919829077889") == "+91******7889"

    order = MoortiOrder(
        order_id="ORD-2026-501",
        slab_id="SLB-MAK-002",
        customer_name="Rohan Sethi",
        customer_phone="+919829077889",
        deity_name="Ganesha",
        size_inches=24.0,
        marble_type="Makrana Albeta",
        quoted_amount=85000.0,
        discount_pct=5.0,
        approval_status=ApprovalStatus.AUTO_APPROVED,
        current_stage=CarvingStage.BLOCK_CUTTING,
        assigned_karigar="Ramu Karigar",
        receipt_status=ReceiptStatus.NOT_SENT,
        updated_at="2026-12-02T12:15:00Z",
    )

    sandbox_svc = WhatsAppService(Settings(twilio_account_sid="", twilio_auth_token=""))
    result = await sandbox_svc.send_order_receipt(order)
    assert result.receipt_status == ReceiptStatus.MOCK_SENT
    assert result.preview_text is not None
    assert "₹85,000" in result.preview_text

    # Simulate Twilio gateway failure under LIVE configuration.
    live_svc = WhatsAppService(
        Settings(twilio_account_sid="AC_TEST", twilio_auth_token="TOKEN_TEST")
    )

    def _raise_gateway(*, to_phone: str, body: str) -> str:
        raise RuntimeError("Twilio timeout")

    live_svc._send_twilio_sync = _raise_gateway  # type: ignore[method-assign]
    failed_result = await live_svc.send_order_receipt(order)
    assert failed_result.receipt_status == ReceiptStatus.DELIVERY_FAILED
