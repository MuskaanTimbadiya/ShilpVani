import { useEffect, useState } from "react";
import { StatusBadge } from "./components/StatusBadge";
import {
  createOperationalSession,
  fetchHealth,
  logoutOperationalSession,
  switchOperationalRole,
} from "./services/apiClient";
import type { HealthResponse, SessionInfoResponse, UserRole } from "./types/contracts";

const ROLE_LABELS: Record<UserRole, string> = {
  SALESPERSON: "Showroom Salesperson",
  SUPERVISOR: "Workshop Supervisor",
  SHOP_OWNER: "Shop Owner",
};

/**
 * ShilpVani operational console shell with server-backed session & role lifecycle.
 * Full voice engine, quote card, and workshop board features are implemented in Phases 6–7.
 */
export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [session, setSession] = useState<SessionInfoResponse | null>(null);
  const [isInitializing, setIsInitializing] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([fetchHealth(), createOperationalSession()])
      .then(([healthData, sessionData]) => {
        if (active) {
          setHealth(healthData);
          setSession(sessionData);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Unable to reach backend.");
        }
      })
      .finally(() => {
        if (active) {
          setIsInitializing(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleRoleChange(nextRole: UserRole) {
    if (!session) {
      return;
    }
    try {
      const updated = await switchOperationalRole({ role: nextRole, mode: session.mode });
      setSession(updated);
      setError(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Unable to switch role.");
    }
  }

  async function handleLogout() {
    await logoutOperationalSession();
    setSession(null);
  }

  async function handleStartSession() {
    setIsInitializing(true);
    try {
      const next = await createOperationalSession();
      setSession(next);
      setError(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Unable to start session.");
    } finally {
      setIsInitializing(false);
    }
  }

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-surface-canvas text-ink-primary">
      <header className="flex h-16 shrink-0 items-center justify-between border-b border-border-subtle bg-surface-panel px-4">
        <div className="flex items-center gap-3">
          <span className="text-[18px] font-semibold tracking-[-0.01em] text-ink-primary">
            ShilpVani
          </span>
          {health ? (
            <StatusBadge
              label={health.whatsapp_mode}
              tone={health.whatsapp_mode === "LIVE" ? "success" : "warning"}
            />
          ) : null}
        </div>

        <div className="flex items-center gap-3">
          {session ? (
            <>
              <label className="sr-only" htmlFor="role-select">
                Operational Role
              </label>
              <select
                id="role-select"
                value={session.role}
                onChange={(e) => void handleRoleChange(e.target.value as UserRole)}
                className="h-9 rounded-control border border-border-strong bg-surface-elevated px-2.5 text-xs font-medium text-ink-primary"
              >
                {(Object.keys(ROLE_LABELS) as UserRole[]).map((roleKey) => (
                  <option key={roleKey} value={roleKey}>
                    {ROLE_LABELS[roleKey]}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => void handleLogout()}
                className="h-9 rounded-control border border-border-subtle bg-surface-inset px-3 text-xs font-medium text-ink-secondary hover:border-border-strong hover:text-ink-primary"
              >
                End Session
              </button>
            </>
          ) : !isInitializing ? (
            <button
              type="button"
              onClick={() => void handleStartSession()}
              className="h-9 rounded-control border border-voice-live/50 bg-[var(--voice-live-tint)] px-3 text-xs font-semibold text-voice-live"
            >
              Start Session
            </button>
          ) : null}

          {error ? (
            <StatusBadge label="Auth / API Issue" tone="danger" />
          ) : isInitializing ? (
            <StatusBadge label="Connecting..." tone="neutral" />
          ) : health && session ? (
            <StatusBadge label="Session Active" tone="live" />
          ) : (
            <StatusBadge label="Session Ended" tone="neutral" />
          )}
        </div>
      </header>

      <main className="grid min-h-0 flex-1 grid-cols-1 overflow-y-auto lg:grid-cols-[minmax(380px,40%)_1fr] lg:overflow-hidden">
        <section
          aria-label="Voice and Quote Console"
          className="flex min-h-0 flex-col border-b border-border-subtle bg-surface-panel p-4 lg:border-b-0 lg:border-r"
        >
          <div className="rounded-card border border-border-subtle bg-surface-elevated p-5">
            <p className="text-[11px] font-semibold uppercase tracking-[0.04em] text-ink-muted">
              Active Quote Summary
            </p>
            <p className="mt-2 text-sm text-ink-secondary">
              {isInitializing
                ? "Initializing operational session..."
                : session
                  ? `Active role: ${ROLE_LABELS[session.role]}. Live voice engine activates in Phases 5–7.`
                  : "Session ended. Click Start Session to resume operational access."}
            </p>
          </div>
          <div className="mt-4 flex-1 rounded-card border border-border-subtle bg-surface-inset p-4">
            <p className="text-sm text-ink-muted">
              {error ? `Status error: ${error}` : "Live transcript stream ready for Phase 7 wiring."}
            </p>
          </div>
        </section>

        <section
          aria-label="Workshop and Slab Operations"
          className="flex min-h-0 flex-col bg-surface-canvas p-4"
        >
          <div className="flex flex-1 items-center justify-center rounded-card border border-border-subtle bg-surface-panel p-6">
            <div className="text-center">
              <p className="text-sm font-semibold text-ink-primary">
                Workshop &amp; Slab Inventory Workspace
              </p>
              <p className="mt-1 text-xs text-ink-secondary">
                Policy threshold:{" "}
                <span className="tabular-nums-mono text-ink-primary">
                  {health ? `${health.max_auto_discount_pct}%` : "5%"}
                </span>{" "}
                auto-approval cap
              </p>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}

export default App;
