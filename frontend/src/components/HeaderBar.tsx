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
  onStartVoice: () => void;
  onStopVoice: () => void;
  onModeChange: (mode: ConsoleMode) => void;
  onRoleChange: (role: UserRole) => void;
  onLogout: () => void;
  onStartSession: () => void;
}

/** Fixed 64px operational header matching Design.md Section 10.1. */
export function HeaderBar({
  health,
  session,
  isInitializing,
  error,
  voiceStatus,
  audioActivity,
  micRms,
  aiRms,
  onStartVoice,
  onStopVoice,
  onModeChange,
  onRoleChange,
  onLogout,
  onStartSession,
}: HeaderBarProps) {
  return (
    <header className="flex h-16 shrink-0 items-center justify-between gap-3 border-b border-border-subtle bg-surface-panel px-4">
      <div className="flex items-center gap-2.5">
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

      <VoiceVisualizer
        voiceStatus={voiceStatus}
        audioActivity={audioActivity}
        micRms={micRms}
        aiRms={aiRms}
        sessionActive={Boolean(session)}
        onStartVoice={onStartVoice}
        onStopVoice={onStopVoice}
      />

      <div className="flex items-center gap-2">
        {session ? (
          <>
            <div
              className="hidden rounded-full border border-border-subtle bg-surface-inset p-0.5 xl:inline-flex"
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
  );
}
