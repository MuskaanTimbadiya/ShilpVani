import { useEffect, useState } from "react";
import { retryOrderReceipt, updateOrderCustomer } from "../services/apiClient";
import type {
  ActiveQuoteState,
  ApprovalStatus,
  ReceiptStatus,
  UserRole,
} from "../types/contracts";
import { formatInr, isValidE164Phone, isValidStructuredName } from "../utils/formatters";
import { StatusBadge, type BadgeTone } from "./StatusBadge";

interface ActiveQuoteCardProps {
  quote: ActiveQuoteState | null;
  maxAutoDiscountPct: number;
  role: UserRole;
  pulseTick: number;
  isShowroomFocused?: boolean;
  onOpenPrivacyPolicy?: () => void;
  onCustomerUpdated: (payload: {
    order_id: string;
    customer_name: string;
    customer_phone: string;
    updated_at: string;
  }) => void;
  onReceiptUpdated: (payload: {
    order_id: string;
    receipt_status: ReceiptStatus;
    preview_text?: string | null;
    error_message?: string | null;
  }) => void;
}

const APPROVAL_TONES: Record<ApprovalStatus, BadgeTone> = {
  AUTO_APPROVED: "success",
  OWNER_APPROVED: "success",
  PENDING_OWNER: "warning",
  REJECTED: "danger",
};

const RECEIPT_TONES: Record<ReceiptStatus, BadgeTone> = {
  NOT_SENT: "neutral",
  DISPATCHING: "ai",
  SENT: "success",
  MOCK_SENT: "success",
  DELIVERY_FAILED: "danger",
};

/** Pinned left-panel Active Quote Summary Card matching Design.md Section 4.4. */
export function ActiveQuoteCard({
  quote,
  maxAutoDiscountPct,
  role,
  pulseTick,
  isShowroomFocused = true,
  onOpenPrivacyPolicy,
  onCustomerUpdated,
  onReceiptUpdated,
}: ActiveQuoteCardProps) {
  const [pulsing, setPulsing] = useState(false);
  const [isEditingCustomer, setIsEditingCustomer] = useState(false);
  const [editName, setEditName] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [hasConsent, setHasConsent] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [statusFeedback, setStatusFeedback] = useState<string | null>(null);
  const [isSavingCustomer, setIsSavingCustomer] = useState(false);
  const [isRetryingReceipt, setIsRetryingReceipt] = useState(false);

  useEffect(() => {
    if (pulseTick === 0) {
      return;
    }
    setPulsing(true);
    const timer = window.setTimeout(() => setPulsing(false), 600);
    return () => window.clearTimeout(timer);
  }, [pulseTick]);

  useEffect(() => {
    if (quote) {
      setEditName(quote.customer_name ?? "");
      setEditPhone(quote.customer_phone ?? "");
      setEditError(null);
      setStatusFeedback(null);
    }
  }, [quote?.order_id, quote?.customer_name, quote?.customer_phone, quote]);

  if (!quote) {
    return (
      <div
        className={`sv-glass-elevated rounded-card p-5 ${
          isShowroomFocused ? "ring-1 ring-[var(--border-subtle)]" : ""
        }`}
      >
        <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-muted">
          Active Quote Summary
        </p>
        <p className="mt-2 text-sm text-ink-secondary">
          No active quote — ask ShilpVani for a moorti rate to begin.
        </p>
      </div>
    );
  }

  const isOutOfPolicy = quote.discount_pct > maxAutoDiscountPct;
  const canEditOrSend = role === "SALESPERSON" || role === "SHOP_OWNER";
  const borderPulseClass = pulsing
    ? "border-voice-live ring-1 ring-voice-live/40"
    : isOutOfPolicy && quote.approval_status === "PENDING_OWNER"
      ? "border-status-warning/60"
      : "border-border-subtle";

  async function handleSaveCustomer() {
    if (!quote?.order_id) {
      return;
    }
    const trimmedName = editName.trim();
    const trimmedPhone = editPhone.trim();
    if (!isValidStructuredName(editName, 100)) {
      setEditError(
        "Enter a valid customer name (1–100 characters, without control characters or HTML symbols)."
      );
      return;
    }
    if (!isValidE164Phone(editPhone) || editPhone !== trimmedPhone) {
      setEditError("Enter WhatsApp number in E.164 format (e.g., +919829012345).");
      return;
    }
    if (!hasConsent) {
      setEditError("Please confirm customer consent for WhatsApp updates before saving.");
      return;
    }

    setIsSavingCustomer(true);
    setEditError(null);
    setStatusFeedback(null);
    try {
      const updated = await updateOrderCustomer(quote.order_id, {
        customer_name: trimmedName,
        customer_phone: trimmedPhone,
      });
      onCustomerUpdated(updated);
      setIsEditingCustomer(false);
      setHasConsent(false);
      setStatusFeedback("Customer contact saved.");
    } catch (err: unknown) {
      // Never wipe user-typed fields when save fails.
      setEditError(err instanceof Error ? err.message : "Failed to save customer info.");
    } finally {
      setIsSavingCustomer(false);
    }
  }

  async function handleRetryWhatsApp() {
    if (!quote?.order_id || isRetryingReceipt) {
      return;
    }
    setIsRetryingReceipt(true);
    setStatusFeedback(null);
    try {
      const res = await retryOrderReceipt(quote.order_id);
      onReceiptUpdated({
        order_id: res.order_id,
        receipt_status: res.receipt_status,
        preview_text: res.preview_text,
        error_message:
          res.receipt_status === "DELIVERY_FAILED"
            ? "WhatsApp delivery failed. Check number and retry."
            : null,
      });
      if (res.receipt_status === "SENT") {
        setStatusFeedback("WhatsApp receipt sent.");
      } else if (res.receipt_status === "MOCK_SENT") {
        setStatusFeedback("WhatsApp receipt preview generated (Sandbox).");
      }
    } catch (err: unknown) {
      onReceiptUpdated({
        order_id: quote.order_id,
        receipt_status: "DELIVERY_FAILED",
        error_message: err instanceof Error ? err.message : "WhatsApp retry failed.",
      });
    } finally {
      setIsRetryingReceipt(false);
    }
  }

  return (
    <section
      aria-label="Active Quote Summary"
      className={`sv-glass-elevated rounded-card bg-gradient-to-br from-[var(--surface-elevated)] via-[var(--surface-card)] to-[var(--surface-quote-accent)] p-5 transition-all duration-150 ${borderPulseClass}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="tabular-nums-mono text-xs font-semibold text-ink-secondary">
          {quote.order_id ?? quote.draft_id}
        </span>
        <StatusBadge
          label={quote.approval_status}
          tone={APPROVAL_TONES[quote.approval_status]}
        />
      </div>

      <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
        <div>
          <span className="text-ink-muted">Deity</span>
          <p className="font-semibold text-ink-primary">{quote.deity_name}</p>
        </div>
        <div>
          <span className="text-ink-muted">Height</span>
          <p className="tabular-nums-mono font-semibold text-ink-primary">
            {quote.size_inches}&quot;
          </p>
        </div>
        <div>
          <span className="text-ink-muted">Marble Grade</span>
          <p className="font-medium text-ink-secondary">{quote.marble_type}</p>
        </div>
        <div>
          <span className="text-ink-muted">Matched Slab</span>
          <p className="tabular-nums-mono font-medium text-ink-secondary">
            {quote.slab_id ?? "Custom / Nearest"}
          </p>
        </div>
      </div>

      <div className="mt-4 flex items-end justify-between border-t border-border-subtle pt-3">
        <div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-ink-secondary">
            <span>
              Base:{" "}
              <span className="tabular-nums-mono text-ink-primary">
                {formatInr(quote.base_amount)}
              </span>
            </span>
            <span>•</span>
            <span
              className={`tabular-nums-mono font-semibold ${
                isOutOfPolicy ? "text-status-warning" : "text-ink-secondary"
              }`}
            >
              {quote.discount_pct.toFixed(1)}% off
            </span>
            {quote.is_custom_pricing ? (
              <span className="rounded-badge border border-status-warning/40 bg-[var(--status-warning-tint)] px-2 py-0.5 text-[10px] font-bold text-status-warning">
                Custom Price (Owner Gate)
              </span>
            ) : null}
            {quote.payment_terms === "CREDIT_UDHAAR" || (quote.credit_days ?? 0) > 0 ? (
              <span className="rounded-badge border border-status-warning/40 bg-[var(--status-warning-tint)] px-2 py-0.5 text-[10px] font-bold text-status-warning">
                Udhaar • Net {quote.credit_days || 30}d (Owner Gate)
              </span>
            ) : null}
          </div>
          <p className="tabular-nums-mono mt-1 text-[32px] font-bold leading-[38px] tracking-[-0.02em] text-ink-primary">
            {formatInr(quote.quoted_amount)}
          </p>
          <p className="mt-0.5 text-[11px] font-medium text-ink-muted">
            GST &amp; standard crating included &bull; No hidden fees
          </p>
        </div>
      </div>

      <div className="mt-3 min-w-0 border-t border-border-subtle pt-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0 break-words text-xs">
            <span className="text-ink-muted">Customer: </span>
            <span className="font-medium text-ink-primary">
              {quote.customer_name ?? "Pending voice capture"}
            </span>
            {quote.customer_phone ? (
              isValidE164Phone(quote.customer_phone) ? (
                <a
                  href={`tel:${quote.customer_phone}`}
                  aria-label={`Call ${quote.customer_name ?? "customer"} at ${quote.customer_phone}`}
                  className="tabular-nums-mono ml-2 inline-block text-voice-live underline decoration-border-strong underline-offset-2 hover:opacity-85"
                >
                  {quote.customer_phone}
                </a>
              ) : (
                <span className="tabular-nums-mono ml-2 text-ink-secondary">
                  {quote.customer_phone}
                </span>
              )
            ) : null}
          </div>

          <div className="flex items-center gap-2">
            {quote.order_id && canEditOrSend ? (
              <button
                type="button"
                onClick={() => {
                  if (isEditingCustomer) {
                    setEditName(quote.customer_name ?? "");
                    setEditPhone(quote.customer_phone ?? "");
                    setEditError(null);
                  }
                  setHasConsent(false);
                  setIsEditingCustomer((v) => !v);
                }}
                className="min-h-[34px] rounded-badge border border-border-subtle bg-[var(--surface-control)] px-3 text-xs font-semibold text-ink-secondary shadow-sm transition-colors hover:bg-[var(--surface-card-hover)] hover:text-ink-primary"
              >
                {isEditingCustomer ? "Cancel" : "Edit"}
              </button>
            ) : null}
            <StatusBadge
              label={`WA: ${quote.receipt_status}`}
              tone={RECEIPT_TONES[quote.receipt_status]}
            />
          </div>
        </div>

        {statusFeedback ? (
          <p
            role="status"
            className="mt-2 rounded-[14px] border border-status-success/35 bg-[var(--status-success-tint)] px-3 py-1.5 text-xs font-medium text-status-success"
          >
            {statusFeedback}
          </p>
        ) : null}

        {isEditingCustomer && quote.order_id ? (
          <div className="mt-3 space-y-2.5 rounded-[18px] border border-border-subtle bg-[var(--surface-panel)] p-3.5 shadow-sm">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div>
                <label className="block text-[11px] font-semibold uppercase text-ink-muted" htmlFor="cust-name">
                  Customer Name
                </label>
                <input
                  id="cust-name"
                  type="text"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  className="mt-1 h-10 w-full rounded-badge border border-border-subtle bg-[var(--surface-control)] px-3 text-xs text-ink-primary focus:border-border-strong focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-[11px] font-semibold uppercase text-ink-muted" htmlFor="cust-phone">
                  WhatsApp (+91...)
                </label>
                <input
                  id="cust-phone"
                  type="tel"
                  value={editPhone}
                  onChange={(e) => setEditPhone(e.target.value)}
                  placeholder="+919829012345"
                  className="tabular-nums-mono mt-1 h-10 w-full rounded-badge border border-border-subtle bg-[var(--surface-control)] px-3 text-xs text-ink-primary focus:border-border-strong focus:outline-none"
                />
              </div>
            </div>
            <label
              htmlFor="cust-consent"
              className="flex cursor-pointer items-start gap-2 rounded-[12px] border border-border-subtle bg-[var(--surface-control)] p-2.5 text-[11.5px] leading-snug text-ink-secondary"
            >
              <input
                id="cust-consent"
                type="checkbox"
                checked={hasConsent}
                onChange={(e) => {
                  setHasConsent(e.target.checked);
                  if (editError) setEditError(null);
                }}
                className="mt-0.5 h-3.5 w-3.5 shrink-0"
              />
              <span>
                Customer explicitly consents to receiving quote &amp; GST receipt updates on WhatsApp (
                {onOpenPrivacyPolicy ? (
                  <button
                    type="button"
                    onClick={onOpenPrivacyPolicy}
                    className="font-semibold text-ink-primary underline underline-offset-2"
                  >
                    Privacy Policy
                  </button>
                ) : (
                  "Privacy Policy"
                )}
                ).
              </span>
            </label>
            {editError ? <p role="alert" className="text-xs font-medium text-status-danger">{editError}</p> : null}
            <button
              type="button"
              disabled={isSavingCustomer}
              onClick={() => void handleSaveCustomer()}
              className="min-h-[42px] rounded-badge bg-corbel-pill px-5 text-xs font-semibold text-corbel-onPill shadow-sm transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              {isSavingCustomer ? "Saving..." : "Save Contact"}
            </button>
          </div>
        ) : null}

        {quote.receipt_status === "DELIVERY_FAILED" && quote.order_id ? (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-[16px] border border-status-danger/35 bg-[var(--status-danger-tint)] p-3">
            <p className="text-xs text-status-danger">
              {quote.receipt_error ?? "Saved to ledger, but WhatsApp receipt failed."}
            </p>
            {canEditOrSend ? (
              <button
                type="button"
                disabled={isRetryingReceipt}
                onClick={() => void handleRetryWhatsApp()}
                className="min-h-[40px] rounded-badge border border-status-danger/40 bg-[var(--surface-control)] px-3.5 text-xs font-semibold text-status-danger shadow-sm hover:bg-[var(--surface-card-hover)] disabled:opacity-50"
              >
                {isRetryingReceipt ? "Retrying..." : "Retry WhatsApp"}
              </button>
            ) : null}
          </div>
        ) : null}

        {quote.receipt_status === "MOCK_SENT" && quote.receipt_preview ? (
          <p className="mt-2 whitespace-pre-line rounded-[14px] border border-border-subtle bg-[var(--surface-panel)] p-2.5 text-[11px] text-ink-secondary">
            {quote.receipt_preview}
          </p>
        ) : null}
      </div>
    </section>
  );
}
