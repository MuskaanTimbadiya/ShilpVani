import { useMemo, useState } from "react";
import type { MarbleSlab, SlabStatus } from "../types/contracts";
import { formatDimensions, formatInr } from "../utils/formatters";
import { StatusBadge, type BadgeTone } from "./StatusBadge";

interface SlabInventoryTableProps {
  slabs: MarbleSlab[];
  loading: boolean;
  searchQuery: string;
  highlightedSlabId: string | null;
}

const SLAB_TONES: Record<SlabStatus, BadgeTone> = {
  AVAILABLE: "success",
  RESERVED: "warning",
  CONSUMED: "neutral",
};

const GRADE_CHIPS = ["ALL", "Makrana Albeta", "Makrana Dungri", "Vietnam White"] as const;

/** Scannable Marble Slab Inventory Table matching Design.md Section 4.7. */
export function SlabInventoryTable({
  slabs,
  loading,
  searchQuery,
  highlightedSlabId,
}: SlabInventoryTableProps) {
  const [availableOnly, setAvailableOnly] = useState(false);
  const [gradeFilter, setGradeFilter] = useState<(typeof GRADE_CHIPS)[number]>("ALL");

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return slabs.filter((slab) => {
      if (availableOnly && slab.status !== "AVAILABLE") {
        return false;
      }
      if (gradeFilter !== "ALL" && slab.marble_type.toLowerCase() !== gradeFilter.toLowerCase()) {
        return false;
      }
      if (
        q &&
        !slab.slab_id.toLowerCase().includes(q) &&
        !slab.marble_type.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [slabs, availableOnly, gradeFilter, searchQuery]);

  if (loading) {
    return (
      <div className="space-y-2 rounded-card border border-border-subtle bg-surface-panel p-3" aria-label="Loading slab inventory">
        {[1, 2, 3, 4].map((row) => (
          <div key={row} className="h-11 rounded-control bg-surface-elevated" />
        ))}
      </div>
    );
  }

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col rounded-card border border-border-subtle bg-surface-panel">
      <div className="flex flex-wrap items-center gap-2 border-b border-border-subtle px-3 py-2.5">
        <button
          type="button"
          onClick={() => setAvailableOnly((v) => !v)}
          className={`min-h-[36px] rounded-control border px-2.5 text-xs font-medium ${
            availableOnly
              ? "border-status-success bg-[var(--status-success-tint)] text-status-success"
              : "border-border-subtle bg-surface-inset text-ink-secondary hover:border-border-strong"
          }`}
        >
          Available Only
        </button>
        {GRADE_CHIPS.map((grade) => (
          <button
            key={grade}
            type="button"
            onClick={() => setGradeFilter(grade)}
            className={`min-h-[36px] rounded-control border px-2.5 text-xs font-medium ${
              gradeFilter === grade
                ? "border-voice-live bg-[var(--voice-live-tint)] text-voice-live"
                : "border-border-subtle bg-surface-inset text-ink-secondary hover:border-border-strong"
            }`}
          >
            {grade === "ALL" ? "All Grades" : grade}
          </button>
        ))}
      </div>

      <div className="min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
        {filtered.length === 0 ? (
          <div className="flex h-40 flex-col items-center justify-center p-6 text-center">
            <p className="text-sm font-medium text-ink-secondary">
              No exact slab match in inventory
            </p>
            <p className="mt-1 text-xs text-ink-muted">
              Clear grade/status filters or ask ShilpVani for the nearest available marble block.
            </p>
          </div>
        ) : (
          <table className="w-full border-collapse text-left">
            <thead className="sticky top-0 z-10 hidden bg-surface-elevated text-[11px] font-semibold uppercase tracking-[0.04em] text-ink-secondary sm:table-header-group">
              <tr className="border-b border-border-subtle">
                <th className="px-3 py-2.5">Slab ID</th>
                <th className="px-3 py-2.5">Marble Grade</th>
                <th className="px-3 py-2.5">Dimensions (H × W × D)</th>
                <th className="px-3 py-2.5">Rate / Sq. Ft.</th>
                <th className="px-3 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="block divide-y divide-border-subtle text-[13px] sm:table-row-group">
              {filtered.map((slab) => {
                const isHighlighted = highlightedSlabId === slab.slab_id;
                const isConsumed = slab.status === "CONSUMED";
                return (
                  <tr
                    key={slab.slab_id}
                    className={`flex flex-col gap-1.5 p-3 transition-colors sm:table-row sm:min-h-[44px] sm:p-0 ${
                      isHighlighted
                        ? "bg-[var(--voice-live-tint)]"
                        : "odd:bg-surface-panel even:bg-surface-inset"
                    } ${isConsumed ? "opacity-55" : ""}`}
                  >
                    <td className="flex items-center justify-between gap-2 sm:table-cell sm:px-3 sm:py-3">
                      <span className="text-[11px] font-semibold uppercase text-ink-muted sm:hidden">
                        Slab ID
                      </span>
                      <span className="tabular-nums-mono font-semibold text-ink-primary">
                        {slab.slab_id}
                      </span>
                    </td>
                    <td className="flex items-center justify-between gap-2 sm:table-cell sm:px-3 sm:py-3">
                      <span className="text-[11px] font-semibold uppercase text-ink-muted sm:hidden">
                        Marble Grade
                      </span>
                      <span className="font-medium text-ink-primary">{slab.marble_type}</span>
                    </td>
                    <td className="flex items-center justify-between gap-2 sm:table-cell sm:px-3 sm:py-3">
                      <span className="text-[11px] font-semibold uppercase text-ink-muted sm:hidden">
                        Dimensions
                      </span>
                      <span className="tabular-nums-mono text-ink-secondary">
                        {formatDimensions(slab.height_inches, slab.width_inches, slab.depth_inches)}
                      </span>
                    </td>
                    <td className="flex items-center justify-between gap-2 sm:table-cell sm:px-3 sm:py-3">
                      <span className="text-[11px] font-semibold uppercase text-ink-muted sm:hidden">
                        Rate / Sq. Ft.
                      </span>
                      <span className="tabular-nums-mono font-medium text-ink-primary">
                        {formatInr(slab.rate_per_sqft)}/sq.ft
                      </span>
                    </td>
                    <td className="flex items-center justify-between gap-2 sm:table-cell sm:px-3 sm:py-3">
                      <span className="text-[11px] font-semibold uppercase text-ink-muted sm:hidden">
                        Status
                      </span>
                      <StatusBadge label={slab.status} tone={SLAB_TONES[slab.status]} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
