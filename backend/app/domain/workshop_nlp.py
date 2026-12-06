"""Hinglish/Marwari marble-trade lexicon, mid-sentence parser, and 85 dB grinder DSP."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from backend.app.domain.models import CarvingStage, IntricacyTier, PaymentTerms

MARBLE_GRADE_SYNONYMS: dict[str, str] = {
    "albeta": "Makrana Albeta",
    "makrana albeta": "Makrana Albeta",
    "makrana a1": "Makrana Albeta",
    "sangemarmar albeta": "Makrana Albeta",
    "dungri": "Makrana Dungri",
    "dungari": "Makrana Dungri",
    "doongri": "Makrana Dungri",
    "makrana dungri": "Makrana Dungri",
    "kumhari": "Makrana Dungri",
    "kumari": "Makrana Dungri",
    "vietnam": "Vietnam White",
    "vietnam white": "Vietnam White",
    "vietnam safed": "Vietnam White",
    "safed vietnam": "Vietnam White",
}

CARVING_STAGE_SYNONYMS: dict[str, CarvingStage] = {
    "block cutting": CarvingStage.BLOCK_CUTTING,
    "block_cutting": CarvingStage.BLOCK_CUTTING,
    "katai": CarvingStage.BLOCK_CUTTING,
    "thok katai": CarvingStage.BLOCK_CUTTING,
    "rough carving": CarvingStage.ROUGH_CARVING,
    "rough_carving": CarvingStage.ROUGH_CARVING,
    "kacha kaam": CarvingStage.ROUGH_CARVING,
    "chheeni": CarvingStage.ROUGH_CARVING,
    "thagda": CarvingStage.ROUGH_CARVING,
    "fine detailing": CarvingStage.FINE_DETAILING,
    "fine_detailing": CarvingStage.FINE_DETAILING,
    "naqqashi": CarvingStage.FINE_DETAILING,
    "nakkashi": CarvingStage.FINE_DETAILING,
    "netra khulai": CarvingStage.FINE_DETAILING,
    "mukut": CarvingStage.FINE_DETAILING,
    "bariq": CarvingStage.FINE_DETAILING,
    "polishing": CarvingStage.POLISHING,
    "ghisai": CarvingStage.POLISHING,
    "regmaal": CarvingStage.POLISHING,
    "chamak": CarvingStage.POLISHING,
    "dispatch ready": CarvingStage.DISPATCH_READY,
    "dispatch_ready": CarvingStage.DISPATCH_READY,
    "peti": CarvingStage.DISPATCH_READY,
    "packing": CarvingStage.DISPATCH_READY,
    "ravana": CarvingStage.DISPATCH_READY,
}

INTRICACY_SYNONYMS: dict[str, IntricacyTier] = {
    "standard": IntricacyTier.STANDARD,
    "sada": IntricacyTier.STANDARD,
    "saada": IntricacyTier.STANDARD,
    "detailed": IntricacyTier.DETAILED,
    "bariq": IntricacyTier.DETAILED,
    "barik": IntricacyTier.DETAILED,
    "nakkashi": IntricacyTier.DETAILED,
    "masterwork": IntricacyTier.MASTERWORK,
    "utkrisht": IntricacyTier.MASTERWORK,
    "darbar": IntricacyTier.MASTERWORK,
    "singhasan": IntricacyTier.MASTERWORK,
    "royal": IntricacyTier.MASTERWORK,
}

MARWARI_SIZE_PHRASES_INCHES: dict[str, float] = {
    "ek foot": 12.0,
    "ik foot": 12.0,
    "sava foot": 15.0,
    "sawa foot": 15.0,
    "dedh foot": 18.0,
    "deed foot": 18.0,
    "do foot": 24.0,
    "do foota": 24.0,
    "dhai foot": 30.0,
    "dhai foota": 30.0,
    "teen foot": 36.0,
    "teen foota": 36.0,
    "sade teen foot": 42.0,
    "chaar foot": 48.0,
    "char foot": 48.0,
    "paanch foot": 60.0,
}

CORRECTION_SPLIT_RE = re.compile(
    r"(?:,?\s*\b(?:nahi|nahin|konya|kona|ruko|sorry|matlab|actually|pehle\s+wala\s+hatao|badal\s+do|change\s+karo|wait)\b[\s,:-]*)",
    re.IGNORECASE,
)
INCH_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:inch|inches|in|\")\b", re.IGNORECASE)
FEET_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:ft|foot|feet)\b", re.IGNORECASE)
DISCOUNT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:%|percent|pratishat|chhoot)\b", re.IGNORECASE)
CUSTOM_PRICE_RE = re.compile(
    r"(?:custom\s*(?:rate|price)|final\s*(?:rate|price)|rate|rupaye|rs\.?|₹)\s*(?:of|at|pe|par|:)?\s*₹?\s*([\d,]{3,9}(?:\.\d+)?)",
    re.IGNORECASE,
)
CREDIT_DAYS_RE = re.compile(
    r"(?:udhaar|udhar|credit|khata|baaki|due)\s*(?:for|pe|of|days|din)?\s*(\d{1,3})?\s*(?:din|days|day)?",
    re.IGNORECASE,
)


def normalize_marble_grade(raw: str) -> str:
    """Resolve Hinglish/Marwari stone aliases to canonical workshop marble grades."""
    cleaned = " ".join(raw.strip().lower().split())
    if cleaned in MARBLE_GRADE_SYNONYMS:
        return MARBLE_GRADE_SYNONYMS[cleaned]
    for alias, canonical in MARBLE_GRADE_SYNONYMS.items():
        if alias in cleaned:
            return canonical
    return raw.strip()


def normalize_stage(raw: str) -> CarvingStage | None:
    """Resolve Hinglish/Marwari stage synonyms to canonical CarvingStage."""
    cleaned = " ".join(raw.strip().lower().split())
    if cleaned in CARVING_STAGE_SYNONYMS:
        return CARVING_STAGE_SYNONYMS[cleaned]
    for alias, stage in CARVING_STAGE_SYNONYMS.items():
        if alias in cleaned:
            return stage
    return None


@dataclass(slots=True)
class ParsedWorkshopUtterance:
    """Structured semantic slots resolved cleanly after mid-sentence self-corrections."""

    active_clause: str
    corrected_from_clauses: list[str]
    marble_type: str | None = None
    size_inches: float | None = None
    intricacy_tier: IntricacyTier | None = None
    discount_pct: float | None = None
    custom_quoted_amount: float | None = None
    payment_terms: PaymentTerms | None = None
    credit_days: int = 0
    stage: CarvingStage | None = None


def _extract_slots_from_clause(clause: str) -> ParsedWorkshopUtterance:
    lower = clause.lower()
    marble: str | None = None
    for alias in sorted(MARBLE_GRADE_SYNONYMS, key=len, reverse=True):
        if alias in lower:
            marble = MARBLE_GRADE_SYNONYMS[alias]
            break

    size_inches: float | None = None
    for phrase, inches in MARWARI_SIZE_PHRASES_INCHES.items():
        if phrase in lower:
            size_inches = inches
            break
    if size_inches is None:
        m_in = INCH_RE.search(clause)
        if m_in:
            size_inches = float(m_in.group(1))
        else:
            m_ft = FEET_RE.search(clause)
            if m_ft:
                size_inches = round(float(m_ft.group(1)) * 12.0, 2)

    intricacy: IntricacyTier | None = None
    for alias, tier in INTRICACY_SYNONYMS.items():
        if alias in lower:
            intricacy = tier
            break

    disc_match = DISCOUNT_RE.search(clause)
    discount_pct = float(disc_match.group(1)) if disc_match else None

    custom_price: float | None = None
    price_match = CUSTOM_PRICE_RE.search(clause)
    if price_match:
        raw_num = price_match.group(1).replace(",", "")
        try:
            parsed_price = float(raw_num)
            if parsed_price >= 500:
                custom_price = parsed_price
        except ValueError:
            custom_price = None

    payment_terms: PaymentTerms | None = None
    credit_days = 0
    if any(kw in lower for kw in ("udhaar", "udhar", "credit", "khata pe")):
        payment_terms = PaymentTerms.CREDIT_UDHAAR
        m_cr = CREDIT_DAYS_RE.search(clause)
        if m_cr and m_cr.group(1):
            credit_days = max(1, min(180, int(m_cr.group(1))))
        else:
            credit_days = 30
    elif any(kw in lower for kw in ("bayaana", "bayana", "half advance", "50% advance")):
        payment_terms = PaymentTerms.PARTIAL_ADVANCE

    stage = normalize_stage(clause)

    return ParsedWorkshopUtterance(
        active_clause=clause.strip(),
        corrected_from_clauses=[],
        marble_type=marble,
        size_inches=size_inches,
        intricacy_tier=intricacy,
        discount_pct=discount_pct,
        custom_quoted_amount=custom_price,
        payment_terms=payment_terms,
        credit_days=credit_days,
        stage=stage,
    )


def resolve_mid_sentence_corrections(text: str) -> ParsedWorkshopUtterance:
    """
    Parse Hinglish/Marwari utterance with mid-sentence self-correction markers
    ("nahi", "konya", "ruko", "sorry", "matlab", "actually") so newer slots
    deterministically supersede aborted segments while preserving un-retracted context.
    """
    parts = [p.strip() for p in CORRECTION_SPLIT_RE.split(text) if p and p.strip()]
    if not parts:
        return ParsedWorkshopUtterance(active_clause="", corrected_from_clauses=[])

    merged = _extract_slots_from_clause(parts[0])
    retracted: list[str] = []

    for next_part in parts[1:]:
        retracted.append(merged.active_clause)
        nxt = _extract_slots_from_clause(next_part)
        merged.active_clause = next_part
        if nxt.marble_type is not None:
            merged.marble_type = nxt.marble_type
        if nxt.size_inches is not None:
            merged.size_inches = nxt.size_inches
        if nxt.intricacy_tier is not None:
            merged.intricacy_tier = nxt.intricacy_tier
        if nxt.discount_pct is not None:
            merged.discount_pct = nxt.discount_pct
            if nxt.custom_quoted_amount is None:
                merged.custom_quoted_amount = None
        if nxt.custom_quoted_amount is not None:
            merged.custom_quoted_amount = nxt.custom_quoted_amount
        if nxt.payment_terms is not None:
            merged.payment_terms = nxt.payment_terms
            merged.credit_days = nxt.credit_days
        if nxt.stage is not None:
            merged.stage = nxt.stage

    merged.corrected_from_clauses = retracted
    return merged


def apply_grinder_85db_dsp_and_vad(
    pcm16_bytes: bytes,
    *,
    sample_rate: int = 16000,
    cutoff_hz: float = 180.0,
) -> tuple[bytes, dict[str, float | bool]]:
    """
    Apply 180 Hz high-pass filtering (suppressing 85 dB grinder rumble) + adaptive VAD.
    Returns filtered PCM16 bytes and acoustic metrics (rms_dbfs, noise_floor_dbfs, snr_db).
    """
    n_samples = len(pcm16_bytes) // 2
    if n_samples == 0:
        return pcm16_bytes, {
            "rms_dbfs": -96.0,
            "noise_floor_dbfs": -96.0,
            "snr_db": 0.0,
            "speech_active": False,
        }

    samples = [
        int.from_bytes(pcm16_bytes[2 * i : 2 * i + 2], "little", signed=True) / 32768.0
        for i in range(n_samples)
    ]

    dt = 1.0 / max(1, sample_rate)
    rc = 1.0 / (2.0 * math.pi * cutoff_hz)
    alpha = rc / (rc + dt)

    filtered: list[float] = [0.0] * n_samples
    prev_x = 0.0
    prev_y = 0.0
    for i, x in enumerate(samples):
        y = alpha * (prev_y + x - prev_x)
        filtered[i] = y
        prev_x = x
        prev_y = y

    raw_sq = sum(x * x for x in samples) / n_samples
    filt_sq = sum(y * y for y in filtered) / n_samples
    raw_rms = max(1e-6, math.sqrt(raw_sq))
    filt_rms = max(1e-6, math.sqrt(filt_sq))

    # Track stationary grinder floor from 10ms sub-frame energy after 20ms filter settle.
    win = max(16, sample_rate // 100)
    sub_energies: list[float] = []
    for start in range(0, n_samples, win):
        chunk = filtered[start : start + win]
        if chunk:
            sub_energies.append(math.sqrt(sum(v * v for v in chunk) / len(chunk)))
    steady_energies = sorted(sub_energies[2:] if len(sub_energies) > 3 else sub_energies)
    noise_rms = max(1e-6, steady_energies[len(steady_energies) // 3])
    peak_speech_rms = max(filt_rms, steady_energies[-1] if steady_energies else filt_rms)

    rms_dbfs = round(20.0 * math.log10(filt_rms), 2)
    noise_floor_dbfs = round(20.0 * math.log10(noise_rms), 2)
    snr_db = round(max(0.0, 20.0 * math.log10(peak_speech_rms / noise_rms)), 2)
    rumble_rejection_db = round(max(0.0, 20.0 * math.log10(raw_rms / filt_rms)), 2)
    speech_active = snr_db >= 4.0 and peak_speech_rms > 0.015

    # Soft noise-gate attenuation only if noise floor dominates without active speech bursts.
    gain = 1.0 if speech_active else 0.45
    out = bytearray(n_samples * 2)
    for i, y in enumerate(filtered):
        val = max(-1.0, min(1.0, y * gain))
        scaled = int(val * 32767.0)
        out[2 * i : 2 * i + 2] = scaled.to_bytes(2, "little", signed=True)

    return bytes(out), {
        "rms_dbfs": rms_dbfs,
        "noise_floor_dbfs": noise_floor_dbfs,
        "snr_db": snr_db,
        "rumble_rejection_db": rumble_rejection_db,
        "speech_active": speech_active,
    }
