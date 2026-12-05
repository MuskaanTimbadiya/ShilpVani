import type { AudioActivityState, VoiceConnectionState } from "../types/contracts";
import { StatusBadge, type BadgeTone } from "./StatusBadge";

interface VoiceVisualizerProps {
  voiceStatus: VoiceConnectionState;
  audioActivity: AudioActivityState;
  micRms: number;
  aiRms: number;
  sessionActive: boolean;
  onStartVoice: () => void;
  onStopVoice: () => void;
}

const BAR_WEIGHTS = [0.35, 0.55, 0.85, 1.0, 0.72, 0.95, 0.65, 0.9, 0.6, 0.8, 0.5, 0.35] as const;

const VOICE_BADGE_MAP: Record<VoiceConnectionState, { label: string; tone: BadgeTone }> = {
  IDLE: { label: "WS + Gemini Idle", tone: "neutral" },
  CONNECTING: { label: "Connecting Engine...", tone: "ai" },
  READY: { label: "WS + Gemini Live", tone: "live" },
  RECONNECTING: { label: "Reconnecting Link", tone: "warning" },
  DISCONNECTED: { label: "Voice Offline", tone: "danger" },
  MIC_DENIED: { label: "Mic Blocked", tone: "danger" },
};

/** Central header live voice toggle, RMS waveform meter, and connection badge. */
export function VoiceVisualizer({
  voiceStatus,
  audioActivity,
  micRms,
  aiRms,
  sessionActive,
  onStartVoice,
  onStopVoice,
}: VoiceVisualizerProps) {
  const isConnecting = voiceStatus === "CONNECTING";
  const isLive = voiceStatus === "READY" || voiceStatus === "RECONNECTING";
  const isSpeaking = audioActivity === "SPEAKING";
  const activeRms =
    audioActivity === "INTERRUPTED"
      ? 0
      : isSpeaking
        ? aiRms
        : voiceStatus === "READY"
          ? micRms
          : 0;

  const badge = VOICE_BADGE_MAP[voiceStatus];

  return (
    <div className="flex min-w-0 items-center gap-2 sm:gap-3">
      <button
        type="button"
        disabled={!sessionActive || isConnecting}
        onClick={isLive ? onStopVoice : onStartVoice}
        className={`min-h-[44px] max-w-full truncate rounded-control border px-2.5 text-[11px] font-semibold whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-60 sm:px-3.5 sm:text-xs ${
          isLive
            ? "border-status-danger/60 bg-[var(--status-danger-tint)] text-status-danger hover:border-status-danger"
            : "border-voice-live/60 bg-[var(--voice-live-tint)] text-voice-live hover:border-voice-live"
        }`}
      >
        {isConnecting
          ? "Connecting to ShilpVani Voice Engine..."
          : isLive
            ? "Stop Live Session"
            : "Start Live Session"}
      </button>

      <div
        className="hidden h-8 w-[132px] items-center justify-center gap-1 rounded-control border border-border-subtle bg-surface-inset px-2 sm:flex"
        aria-label={`Audio state: ${audioActivity}`}
      >
        {BAR_WEIGHTS.map((weight, idx) => {
          const heightPct = Math.max(14, Math.min(100, Math.round(activeRms * weight * 100)));
          const barColor = isSpeaking
            ? "bg-voice-ai"
            : voiceStatus === "READY"
              ? "bg-voice-live"
              : "bg-border-strong";
          return (
            <span
              key={idx}
              style={{ height: `${heightPct}%` }}
              className={`w-1.5 rounded-full transition-[height] duration-100 ease-out ${barColor}`}
            />
          );
        })}
      </div>

      <div className="hidden md:block">
        <StatusBadge label={badge.label} tone={badge.tone} />
      </div>
    </div>
  );
}
