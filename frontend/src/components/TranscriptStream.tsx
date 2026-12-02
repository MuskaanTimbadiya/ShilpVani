import { useEffect, useRef, useState } from "react";
import type { TranscriptItem } from "../types/contracts";
import { ToolExecutionPill } from "./ToolExecutionPill";

interface TranscriptStreamProps {
  items: TranscriptItem[];
  onSelectSamplePrompt: (prompt: string) => void;
}

export const HINGLISH_SAMPLE_PROMPTS = [
  "24-inch Makrana Albeta Radha-Krishna ka rate batao",
  "Ganesha order ko polishing stage pe Ramu karigar ko assign karo",
  "Makrana Dungri mein 30-inch ke kitne slabs available hain?",
] as const;

/** Real-time Hinglish conversation stream with 3 clickable empty-state prompts. */
export function TranscriptStream({ items, onSelectSamplePrompt }: TranscriptStreamProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [showJumpLatest, setShowJumpLatest] = useState(false);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || showJumpLatest) {
      return;
    }
    el.scrollTop = el.scrollHeight;
  }, [items, showJumpLatest]);

  function handleScroll() {
    const el = scrollRef.current;
    if (!el) {
      return;
    }
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    setShowJumpLatest(distanceFromBottom > 48);
  }

  function jumpToLatest() {
    const el = scrollRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
      setShowJumpLatest(false);
    }
  }

  return (
    <div className="relative flex min-h-0 flex-1 flex-col rounded-card border border-border-subtle bg-surface-inset">
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        aria-live="polite"
        aria-relevant="additions"
        className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3.5"
      >
        {items.length === 0 ? (
          <div className="flex h-full flex-col justify-center py-6">
            <p className="text-xs font-semibold uppercase tracking-[0.04em] text-ink-muted">
              Try Speaking or Click a Hinglish Sample Prompt
            </p>
            <div className="mt-3 space-y-2">
              {HINGLISH_SAMPLE_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => onSelectSamplePrompt(prompt)}
                  className="min-h-[44px] w-full rounded-control border border-border-subtle bg-surface-elevated px-3 py-2 text-left text-xs font-medium text-ink-primary transition-colors hover:border-voice-live/60"
                >
                  &ldquo;{prompt}&rdquo;
                </button>
              ))}
            </div>
          </div>
        ) : (
          items.map((item) => {
            if (item.kind === "tool") {
              return (
                <ToolExecutionPill
                  key={item.id}
                  toolName={item.tool_name}
                  status={item.status}
                  summary={item.summary}
                />
              );
            }
            const isUser = item.speaker === "USER";
            return (
              <div
                key={item.id}
                className={`rounded-control border border-border-subtle border-l-2 p-3 ${
                  isUser
                    ? "border-l-voice-live bg-surface-elevated"
                    : "border-l-voice-ai bg-surface-panel"
                }`}
              >
                <div className="flex items-center justify-between gap-2 text-[11px] font-semibold uppercase tracking-[0.04em]">
                  <span className={isUser ? "text-voice-live" : "text-voice-ai"}>
                    {isUser ? "Floor Staff / Customer" : "ShilpVani"}
                  </span>
                  {item.interrupted ? (
                    <span className="text-ink-muted">[Interrupted]</span>
                  ) : null}
                </div>
                <p className="mt-1 text-sm leading-[22px] text-ink-primary">{item.text}</p>
              </div>
            );
          })
        )}
      </div>

      {showJumpLatest ? (
        <button
          type="button"
          onClick={jumpToLatest}
          className="absolute bottom-3 right-3 rounded-control border border-voice-live/60 bg-surface-overlay px-3 py-1.5 text-xs font-semibold text-voice-live shadow-lg"
        >
          Jump to latest
        </button>
      ) : null}
    </div>
  );
}
