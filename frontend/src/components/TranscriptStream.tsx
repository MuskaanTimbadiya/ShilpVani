import { type FormEvent, useEffect, useRef, useState } from "react";
import { Send } from "lucide-react";
import type { TranscriptItem } from "../types/contracts";
import { ToolExecutionPill } from "./ToolExecutionPill";

interface TranscriptStreamProps {
  items: TranscriptItem[];
  onSelectSamplePrompt: (prompt: string) => void;
  onSendCommand?: (text: string) => void;
}

export const HINGLISH_SAMPLE_PROMPTS = [
  "24-inch Albeta... nahi dhai foot Dungri Radha-Krishna pe custom rate ₹72,000 aur 30 din udhaar batao",
  "Ganesha order ko ghisai stage pe Ramu karigar ko assign karo",
  "Makrana Albeta mein dedh foot aur teen foot ke kitne slabs available hain?",
] as const;

/** Real-time Hinglish conversation stream with clickable prompts and voice/text command bar. */
export function TranscriptStream({
  items,
  onSelectSamplePrompt,
  onSendCommand,
}: TranscriptStreamProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [showJumpLatest, setShowJumpLatest] = useState(false);
  const [draftCommand, setDraftCommand] = useState("");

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

  function handleCommandSubmit(e: FormEvent) {
    e.preventDefault();
    const cleaned = draftCommand.trim();
    if (!cleaned) return;
    if (onSendCommand) {
      onSendCommand(cleaned);
    } else {
      onSelectSamplePrompt(cleaned);
    }
    setDraftCommand("");
  }

  return (
    <div className="sv-glass-elevated relative flex min-h-0 flex-1 flex-col rounded-card">
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        aria-live="polite"
        aria-relevant="additions"
        className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3.5"
      >
        {items.length === 0 ? (
          <div className="flex h-full flex-col justify-center py-6">
            <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-muted">
              Try Speaking or Click a Hinglish Sample Prompt
            </p>
            <div className="mt-3 space-y-2.5">
              {HINGLISH_SAMPLE_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => onSelectSamplePrompt(prompt)}
                  className="min-h-[44px] w-full rounded-[16px] border border-border-subtle bg-[var(--surface-card)] px-3.5 py-2.5 text-left text-xs font-semibold text-ink-primary shadow-[0_6px_18px_-12px_rgba(20,32,42,0.16)] transition-all hover:-translate-y-0.5 hover:bg-[var(--surface-card-hover)] hover:shadow-[0_10px_22px_-12px_rgba(20,32,42,0.22)]"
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
                className={`rounded-[16px] border p-3 shadow-[0_6px_18px_-14px_rgba(20,32,42,0.16)] ${
                  isUser
                    ? "border-voice-live/25 bg-[var(--surface-bubble-user)]"
                    : "border-border-subtle bg-[var(--surface-bubble-ai)]"
                }`}
              >
                <div className="flex items-center justify-between gap-2 text-[11px] font-semibold uppercase tracking-[0.05em]">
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
          className="absolute bottom-16 right-3 rounded-badge bg-corbel-pill px-3.5 py-1.5 text-xs font-semibold text-corbel-onPill shadow-lg transition-opacity hover:opacity-90"
        >
          Jump to latest
        </button>
      ) : null}

      <form
        onSubmit={handleCommandSubmit}
        className="flex items-center gap-2 border-t border-border-subtle px-3 py-2.5"
      >
        <label htmlFor="voice-command-input" className="sr-only">
          Hinglish or Marwari command
        </label>
        <input
          id="voice-command-input"
          type="text"
          maxLength={480}
          value={draftCommand}
          onChange={(e) => setDraftCommand(e.target.value)}
          placeholder="Type Hinglish/Marwari command or 'Haan approve kar do'..."
          className="h-9 min-w-0 flex-1 rounded-badge border border-border-subtle bg-[var(--surface-control)] px-3.5 text-xs text-ink-primary placeholder:text-ink-muted focus:border-border-strong focus:outline-none"
        />
        <button
          type="submit"
          aria-label="Send command"
          className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-badge bg-corbel-pill px-3.5 text-xs font-semibold text-corbel-onPill shadow-sm hover:opacity-90"
        >
          <Send className="h-3.5 w-3.5" aria-hidden="true" />
          Send
        </button>
      </form>
    </div>
  );
}
