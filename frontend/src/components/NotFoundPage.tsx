interface NotFoundPageProps {
  pathname: string;
  onNavigateHome: () => void;
}

/** Custom 404 recovery view for unknown client routes matching Corbel glass aesthetic. */
export function NotFoundPage({ pathname, onNavigateHome }: NotFoundPageProps) {
  return (
    <div className="relative isolate flex min-h-[100dvh] flex-col overflow-hidden bg-surface-canvas font-sans text-ink-primary">
      <div className="sv-mesh pointer-events-none fixed inset-0 -z-10 overflow-hidden" aria-hidden="true">
        <i />
        <i />
        <i />
      </div>

      <header className="sv-glass flex h-16 items-center justify-between border-b border-border-subtle px-5">
        <a
          href="/"
          onClick={(e) => {
            e.preventDefault();
            onNavigateHome();
          }}
          className="inline-flex min-h-[44px] items-center gap-2.5 rounded-badge px-1 text-[18px] font-bold tracking-[-0.02em] text-ink-primary hover:text-voice-live"
        >
          <span
            aria-hidden="true"
            className="inline-flex h-8 w-8 items-center justify-center rounded-[10px] bg-corbel-pill text-xs font-bold text-corbel-onPill shadow-sm"
          >
            S
          </span>
          <span>ShilpVani</span>
        </a>
      </header>

      <main className="flex flex-1 items-center justify-center p-4">
        <section
          aria-labelledby="not-found-heading"
          className="sv-glass-elevated w-full max-w-md rounded-card p-7 text-center"
        >
          <p className="tabular-nums-mono text-xs font-semibold uppercase tracking-[0.06em] text-status-warning">
            Error 404
          </p>
          <h1 id="not-found-heading" className="mt-2 text-xl font-bold text-ink-primary">
            Console page not found
          </h1>
          <p className="mt-2 break-words text-sm text-ink-secondary">
            The requested path{" "}
            <code className="tabular-nums-mono rounded-badge bg-[var(--surface-control)] px-2 py-0.5 text-xs text-ink-primary shadow-sm">
              {pathname}
            </code>{" "}
            does not exist in ShilpVani.
          </p>
          <a
            href="/"
            onClick={(e) => {
              e.preventDefault();
              onNavigateHome();
            }}
            className="mt-6 inline-flex min-h-[44px] items-center justify-center rounded-badge bg-corbel-pill px-6 py-2 text-sm font-semibold text-corbel-onPill shadow-sm transition-opacity hover:opacity-90"
          >
            Back to ShilpVani Console
          </a>
        </section>
      </main>
    </div>
  );
}
