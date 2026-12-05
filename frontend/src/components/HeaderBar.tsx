import { useEffect, useState } from "react";
import type {
  AudioActivityState,
  ConsoleMode,
  HealthResponse,
  SessionInfoResponse,
  UserRole,
  VoiceConnectionState,
} from "../types/contracts";
import { StatusBadge } from "./StatusBadge";
import { VoiceVisualizer } from "./VoiceVisualizer";

const ROLE_LABELS: Record<UserRole, string> = {
  SALESPERSON: "Showroom Salesperson",
  SUPERVISOR: "Workshop Supervisor",
  SHOP_OWNER: "Shop Owner",
};

interface HeaderBarProps {
  health: HealthResponse | null;
  session: SessionInfoResponse | null;
  isInitializing: boolean;
  error: string | null;
  voiceStatus: VoiceConnectionState;
  audioActivity: AudioActivityState;
  micRms: number;
  aiRms: number;
  onLogoClick: () => void;
  onStartVoice: () => void;
  onStopVoice: () => void;
  onModeChange: (mode: ConsoleMode) => void;
  onRoleChange: (role: UserRole) => void;
  onLogout: () => void;
  onStartSession: () => void;
}

/** Fixed 64px operational header matching Design.md Section 10.1 with responsive mobile menu. */
export function HeaderBar({
  health,
  session,
  isInitializing,
  error,
  voiceStatus,
  audioActivity,
  micRms,
  aiRms,
  onLogoClick,
  onStartVoice,
  onStopVoice,
  onModeChange,
  onRoleChange,
  onLogout,
  onStartSession,
}: HeaderBarProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    if (!mobileMenuOpen) {
      return;
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setMobileMenuOpen(false);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mobileMenuOpen]);

  const sessionStatusBadge = error ? (
    <StatusBadge label="Auth / API Issue" tone="danger" />
  ) : isInitializing ? (
    <StatusBadge label="Connecting..." tone="neutral" />
  ) : health && session ? (
    <StatusBadge label="Session Active" tone="live" />
  ) : (
    <StatusBadge label="Session Ended" tone="neutral" />
  );

  return (
    <header className="relative z-20 shrink-0 border-b border-border-subtle bg-surface-panel">
      <div className="flex h-16 min-w-0 items-center justify-between gap-2 px-3 sm:gap-3 sm:px-4">
        <div className="flex min-w-0 shrink-0 items-center gap-2">
          <a
            href="/"
            onClick={(e) => {
              e.preventDefault();
              setMobileMenuOpen(false);
              onLogoClick();
            }}
            aria-label="ShilpVani Console Home"
            className="inline-flex min-h-[44px] items-center gap-2 rounded-control px-1 text-[17px] font-semibold tracking-[-0.01em] text-ink-primary transition-colors hover:text-voice-live sm:text-[18px]"
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              className="h-6 w-6 shrink-0"
              fill="none"
            >
              <rect width="24" height="24" rx="6" className="fill-surface-elevated stroke-border-strong" />
              <path
                d="M7 16V11C7 8.239 9.239 6 12 6C14.761 6 17 8.239 17 11V16"
                className="stroke-ink-primary"
                strokeWidth="1.75"
                strokeLinecap="round"
              />
              <path
                d="M10 13V11M12 14.5V9.5M14 13V11"
                className="stroke-voice-live"
                strokeWidth="2"
                strokeLinecap="round"
              />
            </svg>
            <span className="truncate">ShilpVani</span>
          </a>
          {health ? (
            <div className="hidden sm:block">
              <StatusBadge
                label={health.whatsapp_mode}
                tone={health.whatsapp_mode === "LIVE" ? "success" : "warning"}
              />
            </div>
          ) : null}
        </div>

        <VoiceVisualizer
          voiceStatus={voiceStatus}
          audioActivity={audioActivity}
          micRms={micRms}
          aiRms={aiRms}
          sessionActive={Boolean(session)}
          onStartVoice={onStartVoice}
          onStopVoice={onStopVoice}
        />

        {/* Desktop controls (>= 768px) */}
        <div className="hidden shrink-0 items-center gap-2 md:flex">
          {session ? (
            <>
              <div
                className="inline-flex rounded-full border border-border-subtle bg-surface-inset p-0.5"
                role="group"
                aria-label="Console Mode"
              >
                {(["SHOWROOM", "WORKSHOP"] as ConsoleMode[]).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => onModeChange(mode)}
                    className={`rounded-full px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                      session.mode === mode
                        ? "bg-surface-elevated text-voice-live"
                        : "text-ink-muted hover:text-ink-secondary"
                    }`}
                  >
                    {mode === "SHOWROOM" ? "Showroom" : "Workshop"}
                  </button>
                ))}
              </div>

              <label className="sr-only" htmlFor="role-select">
                Operational Role
              </label>
              <select
                id="role-select"
                value={session.role}
                onChange={(e) => onRoleChange(e.target.value as UserRole)}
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
                onClick={onLogout}
                className="h-9 rounded-control border border-border-subtle bg-surface-inset px-2.5 text-xs font-medium text-ink-secondary hover:border-border-strong hover:text-ink-primary"
              >
                End Session
              </button>
            </>
          ) : !isInitializing ? (
            <button
              type="button"
              onClick={onStartSession}
              className="h-9 rounded-control border border-voice-live/50 bg-[var(--voice-live-tint)] px-3 text-xs font-semibold text-voice-live"
            >
              Start Session
            </button>
          ) : null}

          {sessionStatusBadge}
        </div>

        {/* Mobile Menu Trigger (< 768px) */}
        <button
          type="button"
          onClick={() => setMobileMenuOpen((open) => !open)}
          aria-expanded={mobileMenuOpen}
          aria-controls="mobile-console-menu"
          aria-label={mobileMenuOpen ? "Close console menu" : "Open console menu"}
          className="inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-control border border-border-strong bg-surface-elevated px-2.5 text-xs font-semibold text-ink-primary md:hidden"
        >
          {mobileMenuOpen ? "Close" : "Menu"}
        </button>
      </div>

      {/* Collapsible Mobile Menu Drawer (< 768px) */}
      {mobileMenuOpen ? (
        <div
          id="mobile-console-menu"
          role="region"
          aria-label="Mobile Console Controls"
          className="space-y-3 border-t border-border-subtle bg-surface-elevated p-4 md:hidden"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            {sessionStatusBadge}
            {health ? (
              <StatusBadge
                label={`WhatsApp: ${health.whatsapp_mode}`}
                tone={health.whatsapp_mode === "LIVE" ? "success" : "warning"}
              />
            ) : null}
          </div>

          {session ? (
            <>
              <div>
                <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.04em] text-ink-muted">
                  Console Mode
                </p>
                <div className="grid grid-cols-2 gap-2" role="group" aria-label="Mobile Console Mode">
                  {(["SHOWROOM", "WORKSHOP"] as ConsoleMode[]).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => {
                        onModeChange(mode);
                        setMobileMenuOpen(false);
                      }}
                      className={`min-h-[44px] rounded-control border text-xs font-semibold ${
                        session.mode === mode
                          ? "border-voice-live bg-[var(--voice-live-tint)] text-voice-live"
                          : "border-border-subtle bg-surface-panel text-ink-secondary"
                      }`}
                    >
                      {mode === "SHOWROOM" ? "Showroom" : "Workshop"}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label
                  htmlFor="mobile-role-select"
                  className="mb-1.5 block text-[11px] font-semibold uppercase tracking-[0.04em] text-ink-muted"
                >
                  Operational Role
                </label>
                <select
                  id="mobile-role-select"
                  value={session.role}
                  onChange={(e) => {
                    onRoleChange(e.target.value as UserRole);
                    setMobileMenuOpen(false);
                  }}
                  className="min-h-[44px] w-full rounded-control border border-border-strong bg-surface-panel px-3 text-sm font-medium text-ink-primary"
                >
                  {(Object.keys(ROLE_LABELS) as UserRole[]).map((roleKey) => (
                    <option key={roleKey} value={roleKey}>
                      {ROLE_LABELS[roleKey]}
                    </option>
                  ))}
                </select>
              </div>

              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  onLogout();
                }}
                className="min-h-[44px] w-full rounded-control border border-status-danger/50 bg-[var(--status-danger-tint)] px-3 text-xs font-semibold text-status-danger"
              >
                End Session
              </button>
            </>
          ) : !isInitializing ? (
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                onStartSession();
              }}
              className="min-h-[44px] w-full rounded-control border border-voice-live/60 bg-[var(--voice-live-tint)] px-3 text-xs font-semibold text-voice-live"
            >
              Start Session
            </button>
          ) : null}
        </div>
      ) : null}
    </header>
  );
}
