import { useEffect } from "react";
import type { ArtisanStageLog, MoortiOrder } from "../types/contracts";
import { STAGE_LABELS, formatInr, formatRelativeTime } from "../utils/formatters";
import { StatusBadge } from "./StatusBadge";

interface StageAuditDrawerProps {
  order: MoortiOrder | null;
  logs: ArtisanStageLog[];
  loading: boolean;
  onClose: () => void;
}

/** Right-edge slide-over Stage Audit Trail Drawer matching Design.md Section 5.1 & 10.3. */
export function StageAuditDrawer({ order, logs, loading, onClose }: StageAuditDrawerProps) {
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
      className="fixed inset-0 z-20 flex justify-end bg-[var(--backdrop-scrim)]"
      role="dialog"
      aria-modal="true"
      aria-label={`Stage Audit Trail for ${order.order_id}`}
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <aside className="flex h-full w-full max-w-[400px] flex-col border-l border-border-strong bg-surface-overlay shadow-2xl">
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
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close audit drawer"
            className="min-h-[44px] min-w-[44px] rounded-control border border-border-strong bg-surface-elevated px-3 text-xs font-medium text-ink-secondary hover:text-ink-primary"
          >
            Close
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-[0.04em] text-ink-muted">
              Artisan Stage Audit Trail
            </h3>
            <StatusBadge label={STAGE_LABELS[order.current_stage]} tone="live" />
          </div>

          {loading ? (
            <div className="space-y-3">
              {[1, 2].map((n) => (
                <div key={n} className="h-20 rounded-card bg-surface-elevated" />
              ))}
            </div>
          ) : logs.length === 0 ? (
            <p className="text-xs text-ink-muted">No stage transition logs recorded yet.</p>
          ) : (
            <ol className="space-y-3">
              {logs.map((log) => (
                <li
                  key={log.log_id}
                  className="rounded-card border border-border-subtle bg-surface-elevated p-3.5"
                >
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-semibold text-ink-primary">{log.karigar_name}</span>
                    <span className="tabular-nums-mono text-[11px] text-ink-muted">
                      {formatRelativeTime(log.timestamp)}
                    </span>
                  </div>
                  <p className="mt-1 text-xs font-medium text-voice-live">
                    {log.from_stage ? STAGE_LABELS[log.from_stage] : "Created"} →{" "}
                    {STAGE_LABELS[log.to_stage]}
                  </p>
                  <p className="mt-2 rounded-badge bg-surface-inset p-2 text-xs text-ink-secondary">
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
