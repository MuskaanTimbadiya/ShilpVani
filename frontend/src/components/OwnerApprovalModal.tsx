import { useEffect, useRef, useState } from "react";
import { submitManualApproval } from "../services/apiClient";
import type { ApprovalDecision, ApprovalGateState, ApprovalStatus, UserRole } from "../types/contracts";
import { formatInr } from "../utils/formatters";
import { StatusBadge } from "./StatusBadge";

interface OwnerApprovalModalProps {
  gate: ApprovalGateState | null;
  role: UserRole;
  onResolved: (payload: { target_id: string; approval_status: ApprovalStatus }) => void;
}

/**
 * Blocking Shop Owner discount approval overlay matching Design.md Section 4.5 & 10.4.
 * Escape never auto-approves or dismisses an active PENDING_OWNER policy gate.
 */
export function OwnerApprovalModal({ gate, role, onResolved }: OwnerApprovalModalProps) {
  const [pin, setPin] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [remainingSec, setRemainingSec] = useState(30);
  const pinInputRef = useRef<HTMLInputElement | null>(null);
  const dialogRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!gate) {
      setPin("");
      setErrorMsg(null);
      return;
    }
    setRemainingSec(gate.timeout_seconds);
    pinInputRef.current?.focus();

    const interval = window.setInterval(() => {
      const elapsed = Math.floor((Date.now() - gate.opened_at_ms) / 1000);
      setRemainingSec(Math.max(0, gate.timeout_seconds - elapsed));
    }, 500);
    return () => window.clearInterval(interval);
  }, [gate]);

  useEffect(() => {
    if (!gate) {
      return;
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        // Explicit policy invariant: Escape must never dismiss/approve PENDING_OWNER gate.
        e.preventDefault();
        return;
      }
      if (e.key === "Tab" && dialogRef.current) {
        const focusables = dialogRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])'
        );
        if (focusables.length === 0) {
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [gate]);

  if (!gate) {
    return null;
  }

  const isOwner = role === "SHOP_OWNER";
  const hasCustomPricing = Boolean(gate.is_custom_pricing || gate.approval_reasons?.includes("CUSTOM_PRICING"));
  const hasCredit = Boolean(
    gate.payment_terms === "CREDIT_UDHAAR" ||
      (gate.credit_days ?? 0) > 0 ||
      gate.approval_reasons?.includes("CREDIT_UDHAAR")
  );
  const progressPct = Math.max(
    0,
    Math.min(100, Math.round((remainingSec / Math.max(1, gate.timeout_seconds)) * 100))
  );

  async function handleDecision(decision: ApprovalDecision) {
    if (!gate || submitting) {
      return;
    }
    if (decision === "APPROVE" && !/^\d{4}$/.test(pin)) {
      setErrorMsg("Enter 4-digit Owner PIN to approve.");
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await submitManualApproval(gate.draft_id, {
        decision,
        pin: decision === "APPROVE" ? pin : undefined,
        quote_hash: gate.quote_hash,
      });
      onResolved({
        target_id: res.target_id,
        approval_status: res.approval_status,
      });
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Approval failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="fixed inset-x-0 bottom-0 top-16 z-40 flex items-center justify-center bg-[var(--backdrop-scrim)] p-4 backdrop-blur-md"
      role="alertdialog"
      aria-modal="true"
      aria-live="assertive"
      aria-labelledby="owner-approval-title"
    >
      <div
        ref={dialogRef}
        className="sv-glass-elevated w-full max-w-lg rounded-modal border-2 border-status-warning/65 p-6 shadow-[0_24px_60px_-16px_rgba(20,32,42,0.28)]"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <StatusBadge label="Policy Gate Active" tone="warning" />
            <h2
              id="owner-approval-title"
              className="mt-2 text-[18px] font-bold text-ink-primary"
            >
              {hasCustomPricing || hasCredit
                ? "Owner Approval Required — Custom Pricing / Credit"
                : "Owner Approval Required — Out-of-Policy Discount"}
            </h2>
          </div>
          <span className="tabular-nums-mono rounded-badge border border-status-warning/40 bg-[var(--status-warning-tint)] px-3 py-1 text-xs font-bold text-status-warning">
            {remainingSec}s
          </span>
        </div>

        <div className="mt-4 grid grid-cols-3 gap-3 rounded-[18px] border border-border-subtle bg-[var(--surface-card)] p-3.5 text-xs shadow-sm">
          <div>
            <span className="text-ink-muted">Requested</span>
            <p className="tabular-nums-mono mt-0.5 text-base font-bold text-status-warning">
              {gate.requested_discount_pct.toFixed(1)}%
            </p>
          </div>
          <div>
            <span className="text-ink-muted">Standard Cap</span>
            <p className="tabular-nums-mono mt-0.5 text-base font-semibold text-ink-primary">
              {gate.max_auto_discount_pct.toFixed(1)}%
            </p>
          </div>
          <div>
            <span className="text-ink-muted">Margin Impact</span>
            <p className="tabular-nums-mono mt-0.5 text-base font-bold text-status-danger">
              -{formatInr(gate.margin_impact_inr)}
            </p>
          </div>
        </div>

        <div className="mt-3 rounded-[14px] border border-border-subtle bg-[var(--surface-panel)] p-3 text-xs text-ink-secondary">
          <span className="font-semibold text-ink-primary">
            {gate.deity_name} ({gate.size_inches}&quot; {gate.marble_type})
          </span>{" "}
          — Proposed Total:{" "}
          <span className="tabular-nums-mono font-bold text-ink-primary">
            {formatInr(gate.quoted_amount)}
          </span>
          {(hasCustomPricing || hasCredit) && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {hasCustomPricing ? (
                <span className="rounded-badge border border-status-warning/40 bg-[var(--status-warning-tint)] px-2.5 py-0.5 text-[11px] font-semibold text-status-warning">
                  Custom Rate Override
                </span>
              ) : null}
              {hasCredit ? (
                <span className="rounded-badge border border-status-warning/40 bg-[var(--status-warning-tint)] px-2.5 py-0.5 text-[11px] font-semibold text-status-warning">
                  Credit / Udhaar ({gate.credit_days || 30} Days)
                </span>
              ) : null}
            </div>
          )}
        </div>

        <div className="mt-4">
          <p className="text-xs font-medium text-voice-live">
            Waiting for Owner&apos;s spoken approval (&ldquo;Haan, manzoor hai / approve kar do&rdquo;)...
          </p>
          <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-[var(--surface-inset)]">
            <div
              className="h-full rounded-full bg-status-warning transition-[width] duration-300"
              style={{ width: `${progressPct}%` }}
            />
          </div>
        </div>

        <div className="mt-5 border-t border-border-subtle pt-4">
          {!isOwner ? (
            <p className="mb-3 rounded-[14px] border border-border-subtle bg-[var(--surface-panel)] px-3 py-2 text-xs text-ink-secondary">
              Switch role to <strong className="text-ink-primary">Shop Owner</strong> in the header
              to use the manual 4-digit PIN fallback.
            </p>
          ) : null}

          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <label
                htmlFor="owner-pin-input"
                className="block text-[11px] font-semibold uppercase tracking-[0.04em] text-ink-muted"
              >
                4-Digit Owner PIN Fallback
              </label>
              <input
                ref={pinInputRef}
                id="owner-pin-input"
                type="password"
                inputMode="numeric"
                maxLength={4}
                disabled={!isOwner || submitting}
                value={pin}
                onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 4))}
                placeholder="••••"
                className="tabular-nums-mono mt-1 h-12 w-full rounded-badge border border-border-subtle bg-[var(--surface-control)] px-4 text-base tracking-[0.3em] text-ink-primary shadow-sm focus:border-border-strong focus:outline-none disabled:opacity-50"
              />
            </div>

            <div className="flex gap-2.5">
              <button
                type="button"
                disabled={!isOwner || submitting}
                onClick={() => void handleDecision("APPROVE")}
                className="min-h-[48px] rounded-badge bg-status-success px-5 text-xs font-bold text-[var(--text-inverse)] shadow-sm transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {submitting ? "Verifying..." : "Approve Discount"}
              </button>
              <button
                type="button"
                disabled={!isOwner || submitting}
                onClick={() => void handleDecision("REJECT")}
                className="min-h-[48px] rounded-badge border border-status-danger/40 bg-[var(--surface-control)] px-4 text-xs font-semibold text-status-danger shadow-sm hover:bg-[var(--surface-card-hover)] disabled:cursor-not-allowed disabled:opacity-50"
              >
                Reject
              </button>
            </div>
          </div>

          {errorMsg ? <p className="mt-2 text-xs text-status-danger">{errorMsg}</p> : null}
        </div>
      </div>
    </div>
  );
}
