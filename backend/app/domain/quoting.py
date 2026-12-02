"""Deterministic marble moorti quote pricing and quote-hash computation."""

import hashlib
import uuid

from backend.app.domain.models import (
    ApprovalStatus,
    IntricacyTier,
    QuoteDraft,
)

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
) -> str:
    """Compute a deterministic hash binding owner approval to exact quote parameters."""
    canonical = (
        f"{deity_name.strip().lower()}|{size_inches:.2f}|"
        f"{marble_type.strip().lower()}|{intricacy_tier.value}|{discount_pct:.2f}"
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
        draft_id: str | None = None,
    ) -> QuoteDraft:
        """Compute deterministic base and discounted INR totals plus policy gate state."""
        resolved_rate = (
            rate_per_sqft
            if rate_per_sqft is not None and rate_per_sqft > 0
            else DEFAULT_GRADE_RATES_INR.get(marble_type.strip().lower(), 2000.0)
        )

        # Deterministic surface-area scaling from idol height in inches.
        surface_area_factor = round((size_inches / 12.0) ** 1.8 * 8.5, 4)
        multiplier = INTRICACY_MULTIPLIERS[intricacy_tier]
        base_amount = round(resolved_rate * surface_area_factor * multiplier, 0)

        discount_amount = base_amount * (discount_pct / 100.0)
        quoted_amount = round(max(0.0, base_amount - discount_amount), 0)

        standard_floor = round(base_amount * (1.0 - self._max_auto_discount_pct / 100.0), 0)
        margin_impact_inr = max(0.0, round(standard_floor - quoted_amount, 0))

        approval_status = (
            ApprovalStatus.AUTO_APPROVED
            if discount_pct <= self._max_auto_discount_pct
            else ApprovalStatus.PENDING_OWNER
        )

        quote_hash = compute_quote_hash(
            deity_name=deity_name,
            size_inches=size_inches,
            marble_type=marble_type,
            intricacy_tier=intricacy_tier,
            discount_pct=discount_pct,
        )

        return QuoteDraft(
            draft_id=draft_id or f"DRF-{uuid.uuid4().hex[:8].upper()}",
            slab_id=slab_id,
            deity_name=deity_name.strip(),
            size_inches=size_inches,
            marble_type=marble_type.strip(),
            intricacy_tier=intricacy_tier,
            base_amount=base_amount,
            discount_pct=round(discount_pct, 2),
            quoted_amount=quoted_amount,
            margin_impact_inr=margin_impact_inr,
            approval_status=approval_status,
            quote_hash=quote_hash,
        )
