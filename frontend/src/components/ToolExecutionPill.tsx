import { useState } from "react";
import type { ToolRunStatus } from "../types/contracts";

interface ToolExecutionPillProps {
  toolName: string;
  status: ToolRunStatus;
  summary: string;
}

const STATUS_STYLES: Record<ToolRunStatus, string> = {
  RUNNING: "border-voice-ai/35 bg-[var(--voice-ai-tint)] text-voice-ai",
  COMPLETED: "border-border-subtle bg-[var(--surface-card)] text-ink-secondary shadow-sm",
  BLOCKED: "border-status-warning/40 bg-[var(--status-warning-tint)] text-status-warning",
  FAILED: "border-status-danger/40 bg-[var(--status-danger-tint)] text-status-danger",
};

/** Compact inline tool execution pill rendered inside TranscriptStream. */
export function ToolExecutionPill({ toolName, status, summary }: ToolExecutionPillProps) {
  const [expanded, setExpanded] = useState(false);

  return (
    <button
      type="button"
      onClick={() => setExpanded((v) => !v)}
      className={`flex min-h-[30px] w-full items-center justify-between gap-2 rounded-badge border px-3 py-1 text-left text-xs transition-colors ${STATUS_STYLES[status]}`}
    >
      <span className={expanded ? "whitespace-normal" : "truncate"}>
        <span className="tabular-nums-mono font-semibold">{toolName}</span>: {summary}
      </span>
      <span className="shrink-0 text-[10px] font-bold uppercase tracking-[0.04em]">
        {status}
      </span>
    </button>
  );
}
