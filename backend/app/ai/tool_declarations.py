"""Gemini Live function declarations matching PRD Section 8 and API.md Section 7.1."""

from google.genai import types


def get_live_tool_declarations() -> list[types.FunctionDeclaration]:
    """Return the 5 canonical NON_BLOCKING and BLOCKING tool declarations."""
    return [
        types.FunctionDeclaration(
            name="check_slab_inventory",
            description=(
                "Check available marble slabs by marble grade and minimum height in inches. "
                "Returns exact matches or nearest available alternatives."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "marble_type": types.Schema(
                        type=types.Type.STRING,
                        description=(
                            "Marble grade, e.g. Makrana Albeta, Makrana Dungri, Vietnam White."
                        ),
                    ),
                    "min_height_inches": types.Schema(
                        type=types.Type.NUMBER,
                        description="Minimum required slab height in inches.",
                    ),
                },
                required=["marble_type", "min_height_inches"],
            ),
        ),
        types.FunctionDeclaration(
            name="calculate_moorti_quote",
            description=(
                "Calculate authoritative INR quote from slab rate, idol height, intricacy tier, "
                "and requested discount percentage."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "deity_name": types.Schema(
                        type=types.Type.STRING,
                        description="Deity name, e.g. Radha-Krishna, Ganesha, Shiv Parivar.",
                    ),
                    "size_inches": types.Schema(
                        type=types.Type.NUMBER,
                        description="Target moorti height in inches.",
                    ),
                    "marble_type": types.Schema(
                        type=types.Type.STRING,
                        description="Marble grade name.",
                    ),
                    "intricacy_tier": types.Schema(
                        type=types.Type.STRING,
                        description="STANDARD, DETAILED, or MASTERWORK.",
                    ),
                    "discount_pct": types.Schema(
                        type=types.Type.NUMBER,
                        description="Requested discount percentage between 0 and 100.",
                    ),
                    "custom_quoted_amount": types.Schema(
                        type=types.Type.NUMBER,
                        description=(
                            "Optional custom final INR price agreed with customer that overrides "
                            "standard catalog rate (requires Owner approval)."
                        ),
                    ),
                    "payment_terms": types.Schema(
                        type=types.Type.STRING,
                        description=(
                            "ADVANCE_ONLY (default), PARTIAL_ADVANCE, or CREDIT_UDHAAR "
                            "(deferred khata/udhaar balance requires Owner approval)."
                        ),
                    ),
                    "credit_days": types.Schema(
                        type=types.Type.INTEGER,
                        description="Credit / udhaar repayment window in days (1-180).",
                    ),
                },
                required=["deity_name", "size_inches", "marble_type"],
            ),
        ),
        types.FunctionDeclaration(
            name="request_owner_approval",
            description=(
                "Trigger the blocking Shop Owner approval gate when discount exceeds cap, "
                "custom pricing is set, or credit/udhaar payment terms are requested."
            ),
            behavior=types.Behavior.BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "draft_id": types.Schema(
                        type=types.Type.STRING,
                        description="Active draft identifier to lock pending owner approval.",
                    ),
                    "discount_pct": types.Schema(
                        type=types.Type.NUMBER,
                        description="Requested discount percentage requiring owner approval.",
                    ),
                    "is_custom_pricing": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="True when requesting an off-catalog custom final INR quote.",
                    ),
                    "custom_quoted_amount": types.Schema(
                        type=types.Type.NUMBER,
                        description="Requested custom final INR amount.",
                    ),
                    "payment_terms": types.Schema(
                        type=types.Type.STRING,
                        description="ADVANCE_ONLY, PARTIAL_ADVANCE, or CREDIT_UDHAAR.",
                    ),
                    "credit_days": types.Schema(
                        type=types.Type.INTEGER,
                        description="Requested credit/udhaar term in days.",
                    ),
                    "reason": types.Schema(
                        type=types.Type.STRING,
                        description=(
                            "Short negotiation reason (discount, custom price, or credit)."
                        ),
                    ),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="finalize_order_and_receipt",
            description=(
                "Commit the approved quote atomically to the order ledger, reserve the slab, "
                "and send an itemized WhatsApp receipt."
            ),
            behavior=types.Behavior.BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "draft_id": types.Schema(
                        type=types.Type.STRING,
                        description="Approved draft ID to finalize.",
                    ),
                    "customer_name": types.Schema(
                        type=types.Type.STRING,
                        description="Customer full name.",
                    ),
                    "customer_phone": types.Schema(
                        type=types.Type.STRING,
                        description="Customer WhatsApp phone in E.164 format (+91XXXXXXXXXX).",
                    ),
                    "assigned_karigar": types.Schema(
                        type=types.Type.STRING,
                        description="Optional initial karigar name for BLOCK_CUTTING.",
                    ),
                },
                required=["customer_name", "customer_phone"],
            ),
        ),
        types.FunctionDeclaration(
            name="update_karigar_stage",
            description=(
                "Advance an active moorti order to the next canonical carving stage and "
                "record an immutable artisan audit log."
            ),
            behavior=types.Behavior.BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "order_id": types.Schema(
                        type=types.Type.STRING,
                        description="Order ID (e.g., ORD-2026-103) or deity keyword if ID omitted.",
                    ),
                    "to_stage": types.Schema(
                        type=types.Type.STRING,
                        description=(
                            "Next canonical stage: BLOCK_CUTTING, ROUGH_CARVING, "
                            "FINE_DETAILING, POLISHING, or DISPATCH_READY."
                        ),
                    ),
                    "karigar_name": types.Schema(
                        type=types.Type.STRING,
                        description="Assigned karigar name.",
                    ),
                    "voice_transcript": types.Schema(
                        type=types.Type.STRING,
                        description="Spoken Hinglish command triggering the transition.",
                    ),
                },
                required=["order_id", "to_stage", "karigar_name"],
            ),
        ),
    ]
