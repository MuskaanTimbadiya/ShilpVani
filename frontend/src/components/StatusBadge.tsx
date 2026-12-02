import type { ReactNode } from "react";

export type BadgeTone = "live" | "ai" | "success" | "warning" | "danger" | "neutral";

interface StatusBadgeProps {
  label: string;
  tone?: BadgeTone;
  icon?: ReactNode;
  showDot?: boolean;
}

const TONE_CLASSES: Record<BadgeTone, string> = {
  live: "text-voice-live border-voice-live/30 bg-[var(--voice-live-tint)]",
  ai: "text-voice-ai border-voice-ai/30 bg-[var(--voice-ai-tint)]",
  success: "text-status-success border-status-success/30 bg-[var(--status-success-tint)]",
  warning: "text-status-warning border-status-warning/30 bg-[var(--status-warning-tint)]",
  danger: "text-status-danger border-status-danger/30 bg-[var(--status-danger-tint)]",
  neutral: "text-status-neutral border-status-neutral/30 bg-[var(--status-neutral-tint)]",
};

const DOT_CLASSES: Record<BadgeTone, string> = {
  live: "bg-voice-live",
  ai: "bg-voice-ai",
  success: "bg-status-success",
  warning: "bg-status-warning",
  danger: "bg-status-danger",
  neutral: "bg-status-neutral",
};

/** Reusable status pill adhering to Design.md Section 4.8 (non-color redundancy). */
export function StatusBadge({
  label,
  tone = "neutral",
  icon,
  showDot = true,
}: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex h-[22px] items-center gap-1 rounded-badge border px-2 text-[11px] font-semibold uppercase tracking-[0.04em] ${TONE_CLASSES[tone]}`}
    >
      {icon ?? (showDot ? <span className={`h-1.5 w-1.5 rounded-full ${DOT_CLASSES[tone]}`} aria-hidden="true" /> : null)}
      <span>{label}</span>
    </span>
  );
}
