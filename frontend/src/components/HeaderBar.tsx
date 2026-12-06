import { Moon, Sun } from "lucide-react";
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
  theme?: "light" | "dark";
  onToggleTheme?: () => void;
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
  theme = "light",
  onToggleTheme,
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
    <header className="sv-glass relative z-20 shrink-0 border-b border-border-subtle">
      <div className="flex h-16 min-w-0 items-center justify-between gap-2 px-3 sm:gap-3 sm:px-5">
        <div className="flex min-w-0 shrink-0 items-center gap-2.5">
          <a
            href="/"
            onClick={(e) => {
              e.preventDefault();
              setMobileMenuOpen(false);
              onLogoClick();
            }}
            aria-label="ShilpVani Console Home"
            className="inline-flex min-h-[44px] items-center gap-2.5 rounded-badge px-1 text-[17px] font-bold tracking-[-0.02em] text-ink-primary transition-colors hover:text-voice-live sm:text-[18px]"
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              className="h-8 w-8 shrink-0 shadow-sm"
              fill="none"
            >
              <rect width="24" height="24" rx="8" fill="var(--cb-pill)" />
              <path
                d="M7 16V11C7 8.239 9.239 6 12 6C14.761 6 17 8.239 17 11V16"
                stroke="var(--cb-on-pill)"
                strokeWidth="1.75"
                strokeLinecap="round"
              />
              <path
                d="M10 13V11M12 14.5V9.5M14 13V11"
                stroke="var(--voice-live)"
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

        {/* Desktop controls (>= 1280px) */}
        <div className="hidden shrink-0 items-center gap-2 xl:flex">
          {session ? (
            <>
              <div
                className="inline-flex rounded-full bg-[var(--surface-inset)] p-1"
                role="group"
                aria-label="Console Mode"
              >
                {(["SHOWROOM", "WORKSHOP"] as ConsoleMode[]).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => onModeChange(mode)}
                    className={`rounded-full px-3 py-1 text-[11px] font-semibold transition-all ${
                      session.mode === mode
                        ? "bg-[var(--surface-overlay)] text-ink-primary shadow-[0_4px_12px_-4px_rgba(20,32,42,0.16)]"
                        : "text-ink-secondary hover:text-ink-primary"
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
                className="h-9 max-w-[168px] rounded-badge border border-border-subtle bg-[var(--surface-control)] px-3 text-xs font-semibold text-ink-primary shadow-sm focus:border-border-strong focus:outline-none"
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
                className="h-9 rounded-badge border border-border-subtle bg-[var(--surface-control)] px-3 text-xs font-semibold text-ink-secondary shadow-sm transition-colors hover:bg-[var(--surface-card-hover)] hover:text-ink-primary"
              >
                End Session
              </button>
            </>
          ) : !isInitializing ? (
            <button
              type="button"
              onClick={onStartSession}
              className="h-9 rounded-badge bg-corbel-pill px-4 text-xs font-semibold text-corbel-onPill shadow-sm transition-opacity hover:opacity-90"
            >
              Start Session
            </button>
          ) : null}

          {onToggleTheme ? (
            <button
              type="button"
              onClick={onToggleTheme}
              aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              className="grid h-9 w-9 shrink-0 place-items-center rounded-full border border-border-subtle bg-[var(--surface-control)] text-ink-primary shadow-sm transition-colors hover:bg-[var(--surface-card-hover)]"
            >
              {theme === "dark" ? <Sun size={15} aria-hidden="true" /> : <Moon size={15} aria-hidden="true" />}
            </button>
          ) : null}

          {sessionStatusBadge}
        </div>

        {/* Mobile/Tablet Menu Trigger (< 1280px) */}
        <button
          type="button"
          onClick={() => setMobileMenuOpen((open) => !open)}
          aria-expanded={mobileMenuOpen}
          aria-controls="mobile-console-menu"
          aria-label={mobileMenuOpen ? "Close console menu" : "Open console menu"}
          className="inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-badge border border-border-subtle bg-[var(--surface-control)] px-3 text-xs font-semibold text-ink-primary shadow-sm xl:hidden"
        >
          {mobileMenuOpen ? "Close" : "Menu"}
        </button>
      </div>

      {/* Collapsible Mobile/Tablet Menu Drawer (< 1280px) */}
      {mobileMenuOpen ? (
        <div
          id="mobile-console-menu"
          role="region"
          aria-label="Mobile Console Controls"
          className="sv-glass-elevated space-y-3 border-t border-border-subtle p-4 xl:hidden"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {sessionStatusBadge}
              {health ? (
                <StatusBadge
                  label={`WhatsApp: ${health.whatsapp_mode}`}
                  tone={health.whatsapp_mode === "LIVE" ? "success" : "warning"}
                />
              ) : null}
            </div>
            {onToggleTheme ? (
              <button
                type="button"
                onClick={onToggleTheme}
                aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
                className="inline-flex h-9 items-center gap-1.5 rounded-badge border border-border-subtle bg-[var(--surface-control)] px-3 text-xs font-semibold text-ink-primary shadow-sm"
              >
                {theme === "dark" ? <Sun size={14} aria-hidden="true" /> : <Moon size={14} aria-hidden="true" />}
                <span>{theme === "dark" ? "Light" : "Dark"}</span>
              </button>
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
                      className={`min-h-[44px] rounded-badge border text-xs font-semibold transition-all ${
                        session.mode === mode
                          ? "border-transparent bg-corbel-pill text-corbel-onPill shadow-sm"
                          : "border-border-subtle bg-[var(--surface-control)] text-ink-secondary"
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
                  className="min-h-[44px] w-full rounded-badge border border-border-subtle bg-[var(--surface-control)] px-3 text-sm font-medium text-ink-primary"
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
                className="min-h-[44px] w-full rounded-badge border border-status-danger/35 bg-[var(--status-danger-tint)] px-3 text-xs font-semibold text-status-danger"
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
              className="min-h-[44px] w-full rounded-badge bg-corbel-pill px-3 text-xs font-semibold text-corbel-onPill shadow-sm"
            >
              Start Session
            </button>
          ) : null}
        </div>
      ) : null}
    </header>
  );
}
