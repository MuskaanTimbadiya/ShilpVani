import { useEffect } from "react";
import type { ArtisanStageLog, MoortiOrder } from "../types/contracts";
import { STAGE_LABELS, formatInr, formatRelativeTime, isValidE164Phone } from "../utils/formatters";
import { StatusBadge } from "./StatusBadge";

interface StageAuditDrawerProps {
  order: MoortiOrder | null;
  logs: ArtisanStageLog[];
  loading: boolean;
  error?: string | null;
  onClose: () => void;
}

/** Right-edge slide-over Stage Audit Trail Drawer matching Design.md Section 5.1 & 10.3. */
export function StageAuditDrawer({
  order,
  logs,
  loading,
  error = null,
  onClose,
}: StageAuditDrawerProps) {
  useEffect(() => {
    if (!order) {
      return;
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        onClose();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [order, onClose]);

  if (!order) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-20 flex justify-end bg-[var(--backdrop-scrim)] backdrop-blur-md"
      role="dialog"
      aria-modal="true"
      aria-label={`Stage Audit Trail for ${order.order_id}`}
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <aside className="sv-glass-elevated flex h-full w-full max-w-[400px] flex-col rounded-l-[28px] border-l border-border-subtle shadow-[-16px_0_48px_-12px_rgba(20,32,42,0.2)]">
        <div className="flex items-start justify-between border-b border-border-subtle p-5">
          <div>
            <span className="tabular-nums-mono text-xs font-semibold text-ink-muted">
              {order.order_id}
            </span>
            <h2 className="mt-0.5 text-lg font-semibold text-ink-primary">
              {order.deity_name} ({order.size_inches}&quot;)
            </h2>
            <p className="text-xs text-ink-secondary">
              {order.marble_type} • <span className="tabular-nums-mono">{formatInr(order.quoted_amount)}</span>
            </p>
            <p className="mt-1 text-xs text-ink-secondary">
              {order.customer_name}
              {order.customer_phone && isValidE164Phone(order.customer_phone) ? (
                <>
                  {" · "}
                  <a
                    href={`tel:${order.customer_phone}`}
                    aria-label={`Call ${order.customer_name} at ${order.customer_phone}`}
                    className="tabular-nums-mono text-voice-live underline decoration-border-strong underline-offset-2 hover:opacity-85"
                  >
                    {order.customer_phone}
                  </a>
                </>
              ) : null}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close audit drawer"
            className="min-h-[40px] min-w-[44px] rounded-badge border border-border-subtle bg-[var(--surface-control)] px-3.5 text-xs font-semibold text-ink-secondary shadow-sm transition-colors hover:bg-[var(--surface-card-hover)] hover:text-ink-primary"
          >
            Close
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-[0.05em] text-ink-muted">
              Artisan Stage Audit Trail
            </h3>
            <StatusBadge label={STAGE_LABELS[order.current_stage]} tone="live" />
          </div>

          {error ? (
            <div
              role="alert"
              className="rounded-[16px] border border-status-danger/35 bg-[var(--status-danger-tint)] p-3 text-xs text-status-danger"
            >
              {error}
            </div>
          ) : loading ? (
            <div className="space-y-3">
              {[1, 2].map((n) => (
                <div key={n} className="h-20 rounded-[18px] bg-[var(--surface-card)]" />
              ))}
            </div>
          ) : logs.length === 0 ? (
            <p className="text-xs text-ink-muted">No stage transition logs recorded yet.</p>
          ) : (
            <ol className="space-y-3">
              {logs.map((log) => (
                <li
                  key={log.log_id}
                  className="rounded-[18px] border border-border-subtle bg-[var(--surface-card)] p-3.5 shadow-[0_6px_18px_-14px_rgba(20,32,42,0.14)]"
                >
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-semibold text-ink-primary">{log.karigar_name}</span>
                    <span className="tabular-nums-mono text-[11px] text-ink-muted">
                      {formatRelativeTime(log.timestamp)}
                    </span>
                  </div>
                  <p className="mt-1 text-xs font-semibold text-voice-live">
                    {log.from_stage ? STAGE_LABELS[log.from_stage] : "Created"} →{" "}
                    {STAGE_LABELS[log.to_stage]}
                  </p>
                  <p className="mt-2 rounded-[12px] bg-[var(--surface-inset)] p-2.5 text-xs text-ink-secondary">
                    {log.voice_transcript}
                  </p>
                </li>
              ))}
            </ol>
          )}
        </div>
      </aside>
    </div>
  );
}
