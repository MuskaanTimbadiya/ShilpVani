import { useMemo, useState } from "react";
import type { CarvingStage, MoortiOrder } from "../types/contracts";
import { CANONICAL_STAGES, STAGE_LABELS, formatInr, formatRelativeTime } from "../utils/formatters";
import { StatusBadge } from "./StatusBadge";

interface KarigarStageBoardProps {
  orders: MoortiOrder[];
  loading: boolean;
  searchQuery: string;
  highlightedOrderId: string | null;
  onSelectOrder: (order: MoortiOrder) => void;
}

const STAGE_BORDER_COLORS: Record<CarvingStage, string> = {
  BLOCK_CUTTING: "border-l-[#94A3B8]",
  ROUGH_CARVING: "border-l-[#60A5FA]",
  FINE_DETAILING: "border-l-[#A78BFA]",
  POLISHING: "border-l-[#F59E0B]",
  DISPATCH_READY: "border-l-[#34D399]",
};

const STAGE_HEADER_BARS: Record<CarvingStage, string> = {
  BLOCK_CUTTING: "bg-[#94A3B8]",
  ROUGH_CARVING: "bg-[#60A5FA]",
  FINE_DETAILING: "bg-[#A78BFA]",
  POLISHING: "bg-[#F59E0B]",
  DISPATCH_READY: "bg-[#34D399]",
};

/** Five-stage workshop Kanban board (desktop/tablet) + collapsible accordion (mobile). */
export function KarigarStageBoard({
  orders,
  loading,
  searchQuery,
  highlightedOrderId,
  onSelectOrder,
}: KarigarStageBoardProps) {
  const [compactList, setCompactList] = useState(false);
  const [expandedMobileStage, setExpandedMobileStage] = useState<CarvingStage | null>(
    "FINE_DETAILING"
  );

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) {
      return orders;
    }
    return orders.filter(
      (o) =>
        o.order_id.toLowerCase().includes(q) ||
        o.deity_name.toLowerCase().includes(q) ||
        o.assigned_karigar.toLowerCase().includes(q) ||
        o.customer_name.toLowerCase().includes(q) ||
        o.marble_type.toLowerCase().includes(q)
    );
  }, [orders, searchQuery]);

  const grouped = useMemo(() => {
    const map: Record<CarvingStage, MoortiOrder[]> = {
      BLOCK_CUTTING: [],
      ROUGH_CARVING: [],
      FINE_DETAILING: [],
      POLISHING: [],
      DISPATCH_READY: [],
    };
    for (const order of filtered) {
      map[order.current_stage].push(order);
    }
    return map;
  }, [filtered]);

  if (loading) {
    return (
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-5" aria-label="Loading karigar stage board">
        {CANONICAL_STAGES.map((stage) => (
          <div key={stage} className="rounded-card border border-border-subtle bg-surface-panel p-3">
            <div className="h-4 w-24 rounded-badge bg-surface-elevated" />
            <div className="mt-3 h-24 rounded-card bg-surface-elevated" />
          </div>
        ))}
      </div>
    );
  }

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="mb-2 hidden items-center justify-end lg:flex xl:hidden">
        <button
          type="button"
          onClick={() => setCompactList((v) => !v)}
          className="min-h-[36px] rounded-control border border-border-strong bg-surface-elevated px-3 text-xs font-medium text-ink-secondary hover:text-ink-primary"
        >
          {compactList ? "Kanban View" : "Compact Stage List"}
        </button>
      </div>

      {/* Mobile (< 1024px) vertical stage accordions */}
      <div className="min-w-0 space-y-2 lg:hidden">
        {CANONICAL_STAGES.map((stage) => {
          const stageOrders = grouped[stage];
          const isOpen = expandedMobileStage === stage;
          return (
            <div key={stage} className="rounded-card border border-border-subtle bg-surface-panel">
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() =>
                  setExpandedMobileStage((prev) => (prev === stage ? null : stage))
                }
                className="flex min-h-[48px] w-full items-center justify-between px-3 py-2 text-left"
              >
                <div className="flex items-center gap-2">
                  <span className={`h-3 w-1 rounded-full ${STAGE_HEADER_BARS[stage]}`} />
                  <span className="text-xs font-semibold uppercase tracking-[0.02em] text-ink-primary">
                    {STAGE_LABELS[stage]}
                  </span>
                </div>
                <StatusBadge label={String(stageOrders.length)} showDot={false} />
              </button>
              {isOpen ? (
                <div className="space-y-2 border-t border-border-subtle p-3">
                  {stageOrders.length === 0 ? (
                    <p className="py-3 text-center text-xs text-ink-muted">No idols in this stage</p>
                  ) : (
                    stageOrders.map((order) => (
                      <OrderCard
                        key={order.order_id}
                        order={order}
                        highlighted={highlightedOrderId === order.order_id}
                        onClick={() => onSelectOrder(order)}
                      />
                    ))
                  )}
                </div>
              ) : null}
            </div>
          );
        })}
      </div>

      {/* Tablet/Desktop (>= 1024px) */}
      {compactList ? (
        <div className="hidden min-h-0 flex-1 space-y-2 overflow-y-auto lg:block xl:hidden">
          {filtered.length === 0 ? (
            <p className="py-8 text-center text-xs text-ink-muted">No idols match the filter.</p>
          ) : (
            filtered.map((order) => (
              <OrderCard
                key={order.order_id}
                order={order}
                showStageBadge
                highlighted={highlightedOrderId === order.order_id}
                onClick={() => onSelectOrder(order)}
              />
            ))
          )}
        </div>
      ) : (
        <div className="hidden min-h-0 flex-1 gap-3 overflow-x-auto pb-1 lg:grid lg:grid-flow-col lg:auto-cols-[minmax(220px,1fr)] xl:grid-flow-row xl:grid-cols-5">
          {CANONICAL_STAGES.map((stage) => {
            const stageOrders = grouped[stage];
            return (
              <div
                key={stage}
                className="flex min-h-0 flex-col rounded-card border border-border-subtle bg-surface-panel"
              >
                <div className={`h-[3px] w-full rounded-t-card ${STAGE_HEADER_BARS[stage]}`} />
                <div className="flex items-center justify-between border-b border-border-subtle px-3 py-2.5">
                  <h3 className="text-xs font-semibold uppercase tracking-[0.02em] text-ink-primary">
                    {STAGE_LABELS[stage]}
                  </h3>
                  <span className="tabular-nums-mono rounded-badge bg-surface-elevated px-1.5 py-0.5 text-[11px] font-semibold text-ink-secondary">
                    {stageOrders.length}
                  </span>
                </div>
                <div className="min-h-0 flex-1 space-y-2.5 overflow-y-auto p-2.5">
                  {stageOrders.length === 0 ? (
                    <div className="flex h-24 items-center justify-center rounded-card border border-dashed border-border-subtle px-2 text-center">
                      <span className="text-xs text-ink-muted">No idols in this stage</span>
                    </div>
                  ) : (
                    stageOrders.map((order) => (
                      <OrderCard
                        key={order.order_id}
                        order={order}
                        highlighted={highlightedOrderId === order.order_id}
                        onClick={() => onSelectOrder(order)}
                      />
                    ))
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function OrderCard({
  order,
  highlighted,
  showStageBadge = false,
  onClick,
}: {
  order: MoortiOrder;
  highlighted: boolean;
  showStageBadge?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`w-full rounded-card border border-l-[3px] bg-surface-elevated p-3 text-left transition-colors duration-150 hover:border-border-strong ${
        STAGE_BORDER_COLORS[order.current_stage]
      } ${
        highlighted
          ? "border-voice-live ring-1 ring-voice-live/40"
          : "border-border-subtle"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="tabular-nums-mono text-[11px] font-semibold text-ink-muted">
          {order.order_id}
        </span>
        <span className="tabular-nums-mono text-[11px] text-ink-muted">
          {formatRelativeTime(order.updated_at)}
        </span>
      </div>
      <div className="mt-1 flex items-baseline justify-between gap-2">
        <span className="truncate text-sm font-semibold text-ink-primary">
          {order.deity_name}
        </span>
        <span className="tabular-nums-mono shrink-0 text-xs font-semibold text-ink-secondary">
          {order.size_inches}&quot;
        </span>
      </div>
      <p className="mt-0.5 truncate text-xs text-ink-secondary">
        {order.marble_type} • <span className="tabular-nums-mono">{formatInr(order.quoted_amount)}</span>
      </p>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-1">
        <span className="inline-flex items-center gap-1 rounded-badge bg-surface-inset px-2 py-0.5 text-[11px] font-medium text-ink-secondary">
          {order.assigned_karigar}
        </span>
        {showStageBadge ? (
          <StatusBadge label={STAGE_LABELS[order.current_stage]} showDot={false} />
        ) : null}
      </div>
    </button>
  );
}
