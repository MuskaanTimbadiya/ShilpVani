"""Twilio WhatsApp Business API receipt dispatcher with sandbox dry-run fallback."""

import asyncio
import logging
from dataclasses import dataclass

from twilio.rest import Client as TwilioClient

from backend.app.config import Settings
from backend.app.domain.models import MoortiOrder, ReceiptStatus

logger = logging.getLogger(__name__)


def mask_phone(phone: str) -> str:
    """Mask middle digits of an E.164 phone number before structured logging."""
    if len(phone) <= 6:
        return "***"
    return f"{phone[:3]}******{phone[-4:]}"


def format_inr(amount: float) -> str:
    """Format an INR numeric amount using Indian digit grouping (e.g., ₹1,45,000)."""
    whole = int(round(amount))
    sign = "-" if whole < 0 else ""
    digits = str(abs(whole))
    if len(digits) <= 3:
        return f"{sign}₹{digits}"
    last_three = digits[-3:]
    rest = digits[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    grouped = ",".join(reversed(groups))
    return f"{sign}₹{grouped},{last_three}"


@dataclass(frozen=True)
class DispatchResult:
    """Outcome returned after attempting WhatsApp receipt delivery."""

    receipt_status: ReceiptStatus
    preview_text: str | None = None
    error_message: str | None = None


class WhatsAppService:
    """Sends itemized moorti order receipts via Twilio or safe local sandbox dry-run."""

    def __init__(self, settings: Settings, *, timeout_seconds: float = 5.0) -> None:
        self._settings = settings
        self._timeout_seconds = timeout_seconds

    @staticmethod
    def build_receipt_text(order: MoortiOrder) -> str:
        """Build formatted plain-text receipt summary for WhatsApp delivery."""
        return (
            f"ShilpVani Order Receipt ({order.order_id})\n"
            f"Customer: {order.customer_name}\n"
            f"Moorti: {order.deity_name} ({order.size_inches:.0f}\" {order.marble_type})\n"
            f"Discount: {order.discount_pct:.1f}% ({order.approval_status.value})\n"
            f"Final Total: {format_inr(order.quoted_amount)}\n"
            f"Current Stage: {order.current_stage.value} (Karigar: {order.assigned_karigar})"
        )

    def _send_twilio_sync(self, *, order_id: str, to_phone: str, body: str) -> str:
        client = TwilioClient(
            self._settings.twilio_account_sid,
            self._settings.twilio_auth_token,
        )
        # Enforce bounded HTTP timeout on underlying Twilio HTTP client.
        client.http_client.timeout = self._timeout_seconds
        from_whatsapp = self._settings.twilio_whatsapp_from
        if not from_whatsapp.startswith("whatsapp:"):
            from_whatsapp = f"whatsapp:{from_whatsapp}"
        to_whatsapp = to_phone if to_phone.startswith("whatsapp:") else f"whatsapp:{to_phone}"
        create_kwargs: dict[str, str] = {
            "from_": from_whatsapp,
            "to": to_whatsapp,
            "body": body,
        }
        callback_base = self._settings.twilio_status_callback_base_url.strip().rstrip("/")
        if callback_base:
            create_kwargs["status_callback"] = (
                f"{callback_base}/api/v1/webhooks/twilio/status?order_id={order_id}"
            )
        message = client.messages.create(**create_kwargs)
        return str(message.sid)

    async def send_order_receipt(self, order: MoortiOrder) -> DispatchResult:
        """Send itemized receipt via Twilio or return MOCK_SENT in SANDBOX mode."""
        body = self.build_receipt_text(order)
        masked = mask_phone(order.customer_phone)

        if self._settings.whatsapp_mode == "SANDBOX":
            logger.info(
                "WhatsApp SANDBOX dry-run receipt generated for order=%s phone=%s",
                order.order_id,
                masked,
            )
            return DispatchResult(receipt_status=ReceiptStatus.MOCK_SENT, preview_text=body)

        try:
            # Single-attempt send avoids duplicate customer WhatsApp messages on ambiguous timeouts;
            # operators can safely recover via single-flight POST /retry-receipt.
            sid = await asyncio.wait_for(
                asyncio.to_thread(
                    self._send_twilio_sync,
                    order_id=order.order_id,
                    to_phone=order.customer_phone,
                    body=body,
                ),
                timeout=self._timeout_seconds + 0.5,
            )
            logger.info(
                "WhatsApp receipt dispatched for order=%s phone=%s sid=%s",
                order.order_id,
                masked,
                sid,
            )
            return DispatchResult(receipt_status=ReceiptStatus.SENT)
        except Exception as exc:
            logger.warning(
                "WhatsApp delivery failed for order=%s phone=%s error=%s",
                order.order_id,
                masked,
                type(exc).__name__,
            )
            return DispatchResult(
                receipt_status=ReceiptStatus.DELIVERY_FAILED,
                error_message="Unable to reach WhatsApp gateway. Order saved; retry available.",
            )
