import { Cookie } from "lucide-react";

export type CookieConsentDecision = "unset" | "essential" | "all";

interface CookieConsentBannerProps {
  decision: CookieConsentDecision;
  onDecide: (choice: "essential" | "all") => void;
  onOpenPolicy: () => void;
}

export function CookieConsentBanner({ decision, onDecide, onOpenPolicy }: CookieConsentBannerProps) {
  if (decision !== "unset") return null;

  return (
    <aside
      role="region"
      aria-label="Cookie and storage consent"
      className="sv-glass-elevated fixed bottom-3 left-3 right-3 z-40 mx-auto max-w-2xl rounded-card border border-border-strong p-3.5 text-ink-primary shadow-2xl sm:bottom-4 sm:left-auto sm:right-4 sm:p-4"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-2.5 text-xs leading-relaxed text-ink-secondary">
          <Cookie className="mt-0.5 h-4 w-4 shrink-0 text-ink-primary" aria-hidden="true" />
          <div>
            <p className="font-semibold text-ink-primary">Essential Security &amp; Optional Theme Storage</p>
            <p className="mt-0.5">
              ShilpVani uses strictly essential session security storage and zero tracking or ad cookies. You may accept
              optional browser theme storage or decline non-essential preferences.{" "}
              <button
                type="button"
                onClick={onOpenPolicy}
                className="font-semibold text-ink-primary underline underline-offset-2"
              >
                Cookie Policy
              </button>
            </p>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onDecide("essential")}
            className="min-h-[36px] rounded-badge border border-border-strong bg-[var(--surface-control)] px-3.5 py-1.5 text-xs font-semibold text-ink-primary hover:bg-[var(--surface-card-hover)]"
          >
            Decline Non-Essential
          </button>
          <button
            type="button"
            onClick={() => onDecide("all")}
            className="min-h-[36px] rounded-badge border border-transparent bg-corbel-pill px-3.5 py-1.5 text-xs font-semibold text-corbel-onPill shadow-sm hover:opacity-90"
          >
            Accept Preferences
          </button>
        </div>
      </div>
    </aside>
  );
}
