"""Deterministic marble moorti quote pricing, policy classification, and quote-hash binding."""

import hashlib
import uuid

from backend.app.domain.models import (
    ApprovalStatus,
    IntricacyTier,
    PaymentTerms,
    QuoteDraft,
)
from backend.app.domain.workshop_nlp import normalize_marble_grade

INTRICACY_MULTIPLIERS: dict[IntricacyTier, float] = {
    IntricacyTier.STANDARD: 1.0,
    IntricacyTier.DETAILED: 1.25,
    IntricacyTier.MASTERWORK: 1.55,
}

DEFAULT_GRADE_RATES_INR: dict[str, float] = {
    "makrana albeta": 2650.0,
    "makrana dungri": 1750.0,
    "vietnam white": 1550.0,
}


def compute_quote_hash(
    *,
    deity_name: str,
    size_inches: float,
    marble_type: str,
    intricacy_tier: IntricacyTier,
    discount_pct: float,
    is_custom_pricing: bool = False,
    custom_quoted_amount: float | None = None,
    payment_terms: PaymentTerms = PaymentTerms.ADVANCE_ONLY,
    credit_days: int = 0,
) -> str:
    """Compute a deterministic hash binding owner approval to quote, custom price & credit."""
    custom_part = f"{custom_quoted_amount:.0f}" if custom_quoted_amount is not None else "none"
    canonical = (
        f"{deity_name.strip().lower()}|{size_inches:.2f}|"
        f"{normalize_marble_grade(marble_type).lower()}|{intricacy_tier.value}|"
        f"{discount_pct:.2f}|{int(is_custom_pricing)}|{custom_part}|"
        f"{payment_terms.value}|{credit_days}"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


class QuotingService:
    """Computes authoritative INR quotes from slab rates and deterministic workshop factors."""

    def __init__(self, max_auto_discount_pct: float = 5.0) -> None:
        self._max_auto_discount_pct = max_auto_discount_pct

    def calculate_quote(
        self,
        *,
        deity_name: str,
        size_inches: float,
        marble_type: str,
        rate_per_sqft: float | None = None,
        slab_id: str | None = None,
        intricacy_tier: IntricacyTier = IntricacyTier.STANDARD,
        discount_pct: float = 0.0,
        custom_quoted_amount: float | None = None,
        payment_terms: PaymentTerms = PaymentTerms.ADVANCE_ONLY,
        credit_days: int = 0,
        draft_id: str | None = None,
    ) -> QuoteDraft:
        """Compute deterministic base/quoted INR totals plus custom price & credit gate state."""
        canonical_marble = normalize_marble_grade(marble_type)
        resolved_rate = (
            rate_per_sqft
            if rate_per_sqft is not None and rate_per_sqft > 0
            else DEFAULT_GRADE_RATES_INR.get(canonical_marble.lower(), 2000.0)
        )

        # Deterministic surface-area scaling from idol height in inches.
        surface_area_factor = round((size_inches / 12.0) ** 1.8 * 8.5, 4)
        multiplier = INTRICACY_MULTIPLIERS[intricacy_tier]
        base_amount = round(resolved_rate * surface_area_factor * multiplier, 0)

        is_custom_pricing = custom_quoted_amount is not None
        if is_custom_pricing and custom_quoted_amount is not None:
            quoted_amount = round(max(0.0, custom_quoted_amount), 0)
            if discount_pct == 0.0 and base_amount > 0 and quoted_amount < base_amount:
                effective_discount = round(((base_amount - quoted_amount) / base_amount) * 100.0, 2)
            else:
                effective_discount = round(discount_pct, 2)
        else:
            discount_amount = base_amount * (discount_pct / 100.0)
            quoted_amount = round(max(0.0, base_amount - discount_amount), 0)
            effective_discount = round(discount_pct, 2)

        standard_floor = round(base_amount * (1.0 - self._max_auto_discount_pct / 100.0), 0)
        margin_impact_inr = max(0.0, round(standard_floor - quoted_amount, 0))

        resolved_payment_terms = (
            PaymentTerms.CREDIT_UDHAAR if credit_days > 0 else payment_terms
        )
        approval_reasons: list[str] = []
        if effective_discount > self._max_auto_discount_pct:
            approval_reasons.append("DISCOUNT_OVER_CAP")
        if is_custom_pricing:
            approval_reasons.append("CUSTOM_PRICING")
        if resolved_payment_terms == PaymentTerms.CREDIT_UDHAAR or credit_days > 0:
            approval_reasons.append("CREDIT_UDHAAR")

        approval_status = (
            ApprovalStatus.PENDING_OWNER if approval_reasons else ApprovalStatus.AUTO_APPROVED
        )

        quote_hash = compute_quote_hash(
            deity_name=deity_name,
            size_inches=size_inches,
            marble_type=canonical_marble,
            intricacy_tier=intricacy_tier,
            discount_pct=effective_discount,
            is_custom_pricing=is_custom_pricing,
            custom_quoted_amount=quoted_amount if is_custom_pricing else None,
            payment_terms=resolved_payment_terms,
            credit_days=credit_days,
        )

        return QuoteDraft(
            draft_id=draft_id or f"DRF-{uuid.uuid4().hex[:8].upper()}",
            slab_id=slab_id,
            deity_name=deity_name.strip(),
            size_inches=size_inches,
            marble_type=canonical_marble,
            intricacy_tier=intricacy_tier,
            base_amount=base_amount,
            discount_pct=effective_discount,
            quoted_amount=quoted_amount,
            margin_impact_inr=margin_impact_inr,
            is_custom_pricing=is_custom_pricing,
            custom_quoted_amount=quoted_amount if is_custom_pricing else None,
            payment_terms=resolved_payment_terms,
            credit_days=credit_days,
            approval_reasons=approval_reasons,
            approval_status=approval_status,
            quote_hash=quote_hash,
        )
