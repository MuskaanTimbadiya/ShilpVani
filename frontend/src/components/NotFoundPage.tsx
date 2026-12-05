interface NotFoundPageProps {
  pathname: string;
  onNavigateHome: () => void;
}

/** Custom 404 recovery view for unknown client routes matching Design.md dark-tech tokens. */
export function NotFoundPage({ pathname, onNavigateHome }: NotFoundPageProps) {
  return (
    <div className="flex min-h-[100dvh] flex-col bg-surface-canvas text-ink-primary">
      <header className="flex h-16 items-center justify-between border-b border-border-subtle bg-surface-panel px-4">
        <a
          href="/"
          onClick={(e) => {
            e.preventDefault();
            onNavigateHome();
          }}
          className="inline-flex min-h-[44px] items-center gap-2 rounded-control px-1 text-[18px] font-semibold tracking-[-0.01em] text-ink-primary hover:text-voice-live"
        >
          <span
            aria-hidden="true"
            className="inline-flex h-7 w-7 items-center justify-center rounded-control border border-border-strong bg-surface-elevated text-xs font-bold text-voice-live"
          >
            S
          </span>
          <span>ShilpVani</span>
        </a>
      </header>

      <main className="flex flex-1 items-center justify-center p-4">
        <section
          aria-labelledby="not-found-heading"
          className="w-full max-w-md rounded-card border border-border-subtle bg-surface-panel p-6 text-center"
        >
          <p className="tabular-nums-mono text-xs font-semibold uppercase tracking-[0.06em] text-status-warning">
            Error 404
          </p>
          <h1 id="not-found-heading" className="mt-2 text-xl font-semibold text-ink-primary">
            Console page not found
          </h1>
          <p className="mt-2 break-words text-sm text-ink-secondary">
            The requested path{" "}
            <code className="tabular-nums-mono rounded-badge bg-surface-elevated px-1.5 py-0.5 text-xs text-ink-primary">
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
            className="mt-5 inline-flex min-h-[44px] items-center justify-center rounded-control bg-voice-live px-5 py-2 text-sm font-semibold text-ink-inverse hover:opacity-90"
          >
            Back to ShilpVani Console
          </a>
        </section>
      </main>
    </div>
  );
}
