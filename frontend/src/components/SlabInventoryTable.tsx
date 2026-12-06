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
      <div className="sv-glass space-y-2 rounded-card p-4" aria-label="Loading slab inventory">
        {[1, 2, 3, 4].map((row) => (
          <div key={row} className="h-11 rounded-[14px] bg-[var(--surface-card)]" />
        ))}
      </div>
    );
  }

  return (
    <div className="sv-glass flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-card">
      <div className="flex flex-wrap items-center gap-2 border-b border-border-subtle px-4 py-3">
        <button
          type="button"
          onClick={() => setAvailableOnly((v) => !v)}
          className={`min-h-[34px] rounded-badge border px-3 text-xs font-semibold transition-all ${
            availableOnly
              ? "border-transparent bg-status-success text-[var(--text-inverse)] shadow-sm"
              : "border-border-subtle bg-[var(--surface-control)] text-ink-secondary hover:bg-[var(--surface-card-hover)] hover:text-ink-primary"
          }`}
        >
          Available Only
        </button>
        {GRADE_CHIPS.map((grade) => (
          <button
            key={grade}
            type="button"
            onClick={() => setGradeFilter(grade)}
            className={`min-h-[34px] rounded-badge border px-3 text-xs font-semibold transition-all ${
              gradeFilter === grade
                ? "border-transparent bg-corbel-pill text-corbel-onPill shadow-sm"
                : "border-border-subtle bg-[var(--surface-control)] text-ink-secondary hover:bg-[var(--surface-card-hover)] hover:text-ink-primary"
            }`}
          >
            {grade === "ALL" ? "All Grades" : grade}
          </button>
        ))}
      </div>

      <div className="min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
        {filtered.length === 0 ? (
          <div className="flex h-40 flex-col items-center justify-center p-6 text-center">
            <p className="text-sm font-semibold text-ink-secondary">
              No exact slab match in inventory
            </p>
            <p className="mt-1 text-xs text-ink-muted">
              Clear grade/status filters or ask ShilpVani for the nearest available marble block.
            </p>
          </div>
        ) : (
          <table className="w-full border-collapse text-left">
            <thead className="sv-glass-elevated sticky top-0 z-10 hidden text-[11px] font-semibold uppercase tracking-[0.05em] text-ink-muted sm:table-header-group">
              <tr className="border-b border-border-subtle">
                <th className="px-4 py-3">Slab ID</th>
                <th className="px-4 py-3">Marble Grade</th>
                <th className="px-4 py-3">Dimensions (H × W × D)</th>
                <th className="px-4 py-3">Rate / Sq. Ft.</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="block divide-y divide-border-subtle text-[13px] sm:table-row-group">
              {filtered.map((slab) => {
                const isHighlighted = highlightedSlabId === slab.slab_id;
                const isConsumed = slab.status === "CONSUMED";
                return (
                  <tr
                    key={slab.slab_id}
                    className={`flex flex-col gap-1.5 p-3 transition-colors sm:table-row sm:min-h-[46px] sm:p-0 ${
                      isHighlighted
                        ? "bg-[var(--surface-bubble-user)]"
                        : "odd:bg-[var(--surface-row-odd)] even:bg-[var(--surface-row-even)] hover:bg-[var(--surface-card-hover)]"
                    } ${isConsumed ? "opacity-55" : ""}`}
                  >
                    <td className="flex items-center justify-between gap-2 sm:table-cell sm:px-4 sm:py-3">
                      <span className="text-[11px] font-semibold uppercase text-ink-muted sm:hidden">
                        Slab ID
                      </span>
                      <span className="tabular-nums-mono font-semibold text-ink-primary">
                        {slab.slab_id}
                      </span>
                    </td>
                    <td className="flex items-center justify-between gap-2 sm:table-cell sm:px-4 sm:py-3">
                      <span className="text-[11px] font-semibold uppercase text-ink-muted sm:hidden">
                        Marble Grade
                      </span>
                      <span className="font-medium text-ink-primary">{slab.marble_type}</span>
                    </td>
                    <td className="flex items-center justify-between gap-2 sm:table-cell sm:px-4 sm:py-3">
                      <span className="text-[11px] font-semibold uppercase text-ink-muted sm:hidden">
                        Dimensions
                      </span>
                      <span className="tabular-nums-mono text-ink-secondary">
                        {formatDimensions(slab.height_inches, slab.width_inches, slab.depth_inches)}
                      </span>
                    </td>
                    <td className="flex items-center justify-between gap-2 sm:table-cell sm:px-4 sm:py-3">
                      <span className="text-[11px] font-semibold uppercase text-ink-muted sm:hidden">
                        Rate / Sq. Ft.
                      </span>
                      <span className="tabular-nums-mono font-semibold text-ink-primary">
                        {formatInr(slab.rate_per_sqft)}/sq.ft
                      </span>
                    </td>
                    <td className="flex items-center justify-between gap-2 sm:table-cell sm:px-4 sm:py-3">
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
