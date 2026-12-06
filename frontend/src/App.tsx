import { useCallback, useEffect, useRef, useState } from "react";
import { MicCapture, MicPermissionDeniedError } from "./audio/micCapture";
import { PcmPlayer } from "./audio/pcmPlayer";
import { ActiveQuoteCard } from "./components/ActiveQuoteCard";
import { CookieConsentBanner, type CookieConsentDecision } from "./components/CookieConsentBanner";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { HeaderBar } from "./components/HeaderBar";
import { KarigarStageBoard } from "./components/KarigarStageBoard";
import { LegalComplianceModal, type LegalTab } from "./components/LegalComplianceModal";
import { NotFoundPage } from "./components/NotFoundPage";
import { OwnerApprovalModal } from "./components/OwnerApprovalModal";
import { SlabInventoryTable } from "./components/SlabInventoryTable";
import { StageAuditDrawer } from "./components/StageAuditDrawer";
import { TranscriptStream } from "./components/TranscriptStream";
import {
  createOperationalSession,
  fetchCurrentSession,
  fetchHealth,
  fetchInventory,
  fetchOrderLogs,
  fetchOrders,
  logoutOperationalSession,
  switchOperationalRole,
} from "./services/apiClient";
import { LiveWsClient } from "./services/wsClient";
import CorbelDashboard, {
  type CorbelPalette,
  type CorbelTheme,
} from "@/components/ui/corbel-sales-dashboard";
import { ConsoleProvider, useConsoleStore } from "./state/consoleStore";
import type { ConsoleMode, MoortiOrder, UserRole } from "./types/contracts";

type RightTab = "BOARD" | "INVENTORY" | "ANALYTICS";
type MobileTab = "VOICE" | "BOARD" | "SLABS" | "ANALYTICS";

const OWNER_NAME_BY_ROLE: Record<UserRole, string> = {
  SALESPERSON: "Showroom Salesperson",
  SUPERVISOR: "Workshop Supervisor",
  SHOP_OWNER: "Shop Owner",
};

function isConsoleRootPath(path: string): boolean {
  return path === "/" || path === "/index.html";
}

function ShilpVaniConsole({
  pathname,
  onNavigateHome,
}: {
  pathname: string;
  onNavigateHome: () => void;
}) {
  const { state, dispatch } = useConsoleStore();
  const [rightTab, setRightTab] = useState<RightTab>("ANALYTICS");
  const [mobileTab, setMobileTab] = useState<MobileTab>("VOICE");
  const [searchQuery, setSearchQuery] = useState("");
  const [legalTab, setLegalTab] = useState<LegalTab | null>(null);
  const [cookieConsent, setCookieConsent] = useState<CookieConsentDecision>(() => {
    try {
      const saved = window.localStorage.getItem("shilpvani_cookie_consent_v1");
      if (saved === "all" || saved === "essential") return saved;
    } catch {
      /* storage unavailable */
    }
    return "unset";
  });
  const [theme, setTheme] = useState<CorbelTheme>(() => {
    try {
      const consent = window.localStorage.getItem("shilpvani_cookie_consent_v1");
      if (consent === "all") {
        const savedTheme = window.localStorage.getItem("shilpvani_theme");
        if (savedTheme === "dark" || savedTheme === "light") return savedTheme;
      }
    } catch {
      /* storage unavailable */
    }
    return "light";
  });
  const [palette, setPalette] = useState<CorbelPalette>("pastel");

  const handleCookieDecision = useCallback(
    (choice: "essential" | "all") => {
      setCookieConsent(choice);
      try {
        window.localStorage.setItem("shilpvani_cookie_consent_v1", choice);
        if (choice === "all") {
          window.localStorage.setItem("shilpvani_theme", theme);
        } else {
          window.localStorage.removeItem("shilpvani_theme");
        }
      } catch {
        /* storage unavailable */
      }
    },
    [theme]
  );

  const handleClearLocalPreferences = useCallback(() => {
    setCookieConsent("essential");
    try {
      window.localStorage.setItem("shilpvani_cookie_consent_v1", "essential");
      window.localStorage.removeItem("shilpvani_theme");
    } catch {
      /* storage unavailable */
    }
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", theme === "dark");
    root.dataset.theme = theme;
    root.dataset.palette = palette;
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
      metaTheme.setAttribute("content", theme === "dark" ? "#0c1216" : "#e6ecef");
    }
    if (cookieConsent === "all") {
      try {
        window.localStorage.setItem("shilpvani_theme", theme);
      } catch {
        /* storage unavailable */
      }
    }
  }, [theme, palette, cookieConsent]);

  const wsRef = useRef<LiveWsClient | null>(null);
  const micRef = useRef<MicCapture | null>(null);
  const playerRef = useRef<PcmPlayer | null>(null);
  const pendingPromptRef = useRef<string | null>(null);
  const activeVoiceModelRef = useRef<string | null>(null);
  const receivedPcmThisTurnRef = useRef<boolean>(false);

  const hydrateWorkspace = useCallback(async () => {
    dispatch({ type: "HYDRATE_LOADING" });
    try {
      const [invResp, ordResp] = await Promise.all([
        fetchInventory({ limit: 200 }),
        fetchOrders({ limit: 200 }),
      ]);
      dispatch({ type: "HYDRATE_DATA", slabs: invResp.items, orders: ordResp.items });
    } catch {
      dispatch({ type: "HYDRATE_ERROR" });
    }
  }, [dispatch]);

  useEffect(() => {
    let active = true;
    dispatch({ type: "INIT_START" });
    Promise.all([fetchHealth(), createOperationalSession()])
      .then(([healthData, sessionData]) => {
        if (!active) {
          return;
        }
        dispatch({ type: "INIT_SUCCESS", health: healthData, session: sessionData });
        void hydrateWorkspace();
      })
      .catch((err: unknown) => {
        if (active) {
          dispatch({
            type: "INIT_ERROR",
            message: err instanceof Error ? err.message : "Unable to reach backend.",
          });
        }
      });

    return () => {
      active = false;
      wsRef.current?.disconnect();
      void micRef.current?.stop();
      void playerRef.current?.close();
    };
  }, [dispatch, hydrateWorkspace]);

  // Synchronize browser page title cleanly with active console route/panel.
  useEffect(() => {
    if (!isConsoleRootPath(pathname)) {
      document.title = "Page Not Found (404) — ShilpVani";
      return;
    }
    if (rightTab === "ANALYTICS") {
      document.title = "Sales Analytics — ShilpVani";
    } else if (rightTab === "INVENTORY") {
      document.title = "Marble Slab Inventory — ShilpVani";
    } else if (state.session?.mode === "WORKSHOP") {
      document.title = "Karigar Stage Board — ShilpVani";
    } else {
      document.title = "ShilpVani — Workshop & Showroom Co-Pilot";
    }
  }, [pathname, rightTab, state.session?.mode]);

  // Auto-dismiss transient success feedback after 5 seconds.
  useEffect(() => {
    if (!state.feedbackBanner) {
      return;
    }
    const timer = window.setTimeout(() => dispatch({ type: "CLEAR_FEEDBACK" }), 5000);
    return () => window.clearTimeout(timer);
  }, [state.feedbackBanner, dispatch]);

  // Clear transient border pulse highlights smoothly.
  useEffect(() => {
    if (!state.highlightedOrderId && !state.highlightedSlabId) {
      return;
    }
    const timer = window.setTimeout(() => dispatch({ type: "CLEAR_HIGHLIGHTS" }), 1200);
    return () => window.clearTimeout(timer);
  }, [state.highlightedOrderId, state.highlightedSlabId, dispatch]);

  const stopVoicePipeline = useCallback(async () => {
    wsRef.current?.disconnect();
    wsRef.current = null;
    await micRef.current?.stop();
    micRef.current = null;
    await playerRef.current?.close();
    playerRef.current = null;
    dispatch({ type: "SET_VOICE_STATUS", status: "IDLE", reconnectAttempt: 0 });
    dispatch({ type: "SET_AUDIO_ACTIVITY", activity: "IDLE" });
    dispatch({ type: "SET_MIC_RMS", rms: 0 });
    dispatch({ type: "SET_AI_RMS", rms: 0 });
  }, [dispatch]);

  const startVoicePipeline = useCallback(async () => {
    if (!state.session) {
      return;
    }
    wsRef.current?.disconnect();
    wsRef.current = null;
    void micRef.current?.stop();
    micRef.current = null;
    void playerRef.current?.close();
    playerRef.current = null;

    dispatch({ type: "SET_VOICE_ERROR", message: null });
    dispatch({ type: "SET_VOICE_STATUS", status: "CONNECTING", reconnectAttempt: 0 });

    const player = new PcmPlayer({
      onPlaybackStateChange: (isSpeaking, rms) => {
        dispatch({ type: "SET_AI_RMS", rms });
        dispatch({ type: "SET_AUDIO_ACTIVITY", activity: isSpeaking ? "SPEAKING" : "LISTENING" });
      },
    });
    player.warmUp();
    playerRef.current = player;

    const mic = new MicCapture();
    micRef.current = mic;

    const ensureSessionActive = async (): Promise<boolean> => {
      try {
        await fetchCurrentSession();
        return true;
      } catch {
        try {
          const refreshed = await createOperationalSession({
            role: state.session?.role ?? "SALESPERSON",
            mode: state.session?.mode ?? "SHOWROOM",
          });
          dispatch({ type: "SESSION_UPDATED", session: refreshed });
          return true;
        } catch (err: unknown) {
          dispatch({
            type: "SET_VOICE_ERROR",
            message:
              err instanceof Error
                ? err.message
                : "Session expired and could not be renewed. Please refresh.",
          });
          return false;
        }
      }
    };

    const ws = new LiveWsClient({
      onEnsureSession: ensureSessionActive,
      onOpen: () => {
        ws.sendEvent("SESSION_START", {
          mode: state.session?.mode ?? "SHOWROOM",
          role: state.session?.role ?? "SALESPERSON",
        });
      },
      onServerEvent: (envelope) => {
        if (envelope.type === "AUDIO_INTERRUPTED" || envelope.type === "interrupted") {
          receivedPcmThisTurnRef.current = false;
          player.flush();
        }
        if (envelope.type === "SESSION_READY") {
          activeVoiceModelRef.current = envelope.payload.model_active
            ? String(envelope.payload.model_active)
            : null;
          receivedPcmThisTurnRef.current = false;
        }
        dispatch({ type: "WS_EVENT", envelope });
        if (envelope.type === "TRANSCRIPT_FINAL" && envelope.payload.speaker === "ASSISTANT") {
          if (
            activeVoiceModelRef.current === "local-workshop-voice" ||
            !receivedPcmThisTurnRef.current
          ) {
            player.speakText(String(envelope.payload.text ?? ""));
          }
          receivedPcmThisTurnRef.current = false;
        }
        if (envelope.type === "SESSION_READY") {
          if (pendingPromptRef.current) {
            const queued = pendingPromptRef.current;
            pendingPromptRef.current = null;
            ws.sendEvent("TEXT_PROMPT", { text: queued });
          }
          void mic
            .start({
              onAudioChunk: (pcm) => ws.sendAudio(pcm),
              onRms: (rms) => dispatch({ type: "SET_MIC_RMS", rms }),
              onAcousticTelemetry: (telemetry) =>
                dispatch({ type: "SET_ACOUSTIC_TELEMETRY", telemetry }),
            })
            .catch((err: unknown) => {
              if (err instanceof MicPermissionDeniedError) {
                dispatch({ type: "SET_VOICE_STATUS", status: "MIC_DENIED" });
                dispatch({ type: "SET_VOICE_ERROR", message: err.message });
              } else {
                // Keep WebSocket + spoken AI audio active even if no hardware mic is present.
                dispatch({
                  type: "SET_VOICE_ERROR",
                  message: err instanceof Error ? err.message : "Microphone unavailable; text+voice reply active.",
                });
              }
            });
        }
      },
      onAudioData: (buffer) => {
        receivedPcmThisTurnRef.current = true;
        player.enqueuePcm(buffer);
      },
      onReconnecting: (attempt) => {
        player.flush();
        dispatch({ type: "SET_VOICE_STATUS", status: "RECONNECTING", reconnectAttempt: attempt });
      },
      onDisconnected: (exhausted) => {
        player.flush();
        void mic.stop();
        dispatch({
          type: "SET_VOICE_STATUS",
          status: exhausted ? "DISCONNECTED" : "IDLE",
        });
        dispatch({ type: "SET_AUDIO_ACTIVITY", activity: "IDLE" });
      },
    });
    wsRef.current = ws;
    ws.connect();
  }, [state.session, dispatch]);

  async function handleRoleChange(nextRole: UserRole) {
    if (!state.session) {
      return;
    }
    try {
      const updated = await switchOperationalRole({ role: nextRole, mode: state.session.mode });
      dispatch({ type: "SESSION_UPDATED", session: updated });
      wsRef.current?.sendEvent("CONTEXT_UPDATE", { role: nextRole, mode: updated.mode });
      dispatch({
        type: "SET_FEEDBACK",
        tone: "success",
        message: `Switched role to ${updated.role}.`,
      });
    } catch (err: unknown) {
      dispatch({
        type: "INIT_ERROR",
        message: err instanceof Error ? err.message : "Unable to switch role.",
      });
    }
  }

  async function handleModeChange(nextMode: ConsoleMode) {
    if (!state.session) {
      return;
    }
    if (rightTab !== "ANALYTICS") {
      setRightTab(nextMode === "WORKSHOP" ? "BOARD" : "INVENTORY");
    }
    try {
      const updated = await switchOperationalRole({ role: state.session.role, mode: nextMode });
      dispatch({ type: "SESSION_UPDATED", session: updated });
      wsRef.current?.sendEvent("CONTEXT_UPDATE", { role: updated.role, mode: nextMode });
      dispatch({
        type: "SET_FEEDBACK",
        tone: "success",
        message: `Console mode set to ${nextMode === "WORKSHOP" ? "Workshop" : "Showroom"}.`,
      });
    } catch (err: unknown) {
      dispatch({
        type: "INIT_ERROR",
        message: err instanceof Error ? err.message : "Unable to switch mode.",
      });
    }
  }

  async function handleLogout() {
    await stopVoicePipeline();
    try {
      await logoutOperationalSession();
      dispatch({ type: "SESSION_UPDATED", session: null });
      dispatch({
        type: "SET_FEEDBACK",
        tone: "success",
        message: "Operational session ended.",
      });
    } catch (err: unknown) {
      dispatch({
        type: "INIT_ERROR",
        message: err instanceof Error ? err.message : "Unable to end session cleanly.",
      });
    }
  }

  async function handleStartSession() {
    dispatch({ type: "INIT_START" });
    try {
      const [healthData, sessionData] = await Promise.all([
        fetchHealth(),
        createOperationalSession(),
      ]);
      dispatch({ type: "INIT_SUCCESS", health: healthData, session: sessionData });
      dispatch({
        type: "SET_FEEDBACK",
        tone: "success",
        message: "Operational session started.",
      });
      void hydrateWorkspace();
    } catch (err: unknown) {
      dispatch({
        type: "INIT_ERROR",
        message: err instanceof Error ? err.message : "Unable to start session.",
      });
    }
  }

  async function handleSelectOrder(order: MoortiOrder) {
    dispatch({ type: "OPEN_AUDIT_DRAWER", order });
    try {
      const logsResp = await fetchOrderLogs(order.order_id);
      dispatch({ type: "SET_AUDIT_LOGS", logs: logsResp.items });
    } catch (err: unknown) {
      dispatch({
        type: "SET_AUDIT_ERROR",
        message:
          err instanceof Error
            ? err.message
            : "Unable to load carving stage history. Please close and try again.",
      });
    }
  }

  function handleSamplePrompt(promptText: string) {
    playerRef.current?.warmUp();
    const sent = wsRef.current?.sendEvent("TEXT_PROMPT", { text: promptText });
    if (!sent) {
      if (!state.session) {
        dispatch({
          type: "SET_VOICE_ERROR",
          message: `Start an operational session first to send: "${promptText}"`,
        });
        return;
      }
      pendingPromptRef.current = promptText;
      void startVoicePipeline();
    }
  }

  if (!isConsoleRootPath(pathname)) {
    return <NotFoundPage pathname={pathname} onNavigateHome={onNavigateHome} />;
  }

  const availableSlabCount = state.slabs.filter((s) => s.status === "AVAILABLE").length;

  return (
    <div className="relative isolate flex h-dvh w-full max-w-full flex-col overflow-hidden bg-surface-canvas font-sans text-ink-primary">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <div className="sv-mesh pointer-events-none fixed inset-0 -z-10 overflow-hidden" aria-hidden="true">
        <i />
        <i />
        <i />
      </div>

      <HeaderBar
        health={state.health}
        session={state.session}
        isInitializing={state.isInitializing}
        error={state.authError}
        voiceStatus={state.voiceStatus}
        audioActivity={state.audioActivity}
        micRms={state.micRms}
        aiRms={state.aiRms}
        theme={theme}
        onToggleTheme={() => setTheme((prev) => (prev === "dark" ? "light" : "dark"))}
        onLogoClick={() => {
          onNavigateHome();
          setMobileTab("VOICE");
          dispatch({ type: "CLOSE_AUDIT_DRAWER" });
        }}
        onStartVoice={() => void startVoicePipeline()}
        onStopVoice={() => void stopVoicePipeline()}
        onModeChange={(m) => void handleModeChange(m)}
        onRoleChange={(r) => void handleRoleChange(r)}
        onLogout={() => void handleLogout()}
        onStartSession={() => void handleStartSession()}
      />

      {state.feedbackBanner ? (
        <div
          role={state.feedbackBanner.tone === "danger" ? "alert" : "status"}
          className={`z-30 flex items-center justify-between gap-2 border-b px-4 py-2 text-xs font-semibold backdrop-blur-md ${
            state.feedbackBanner.tone === "danger"
              ? "border-status-danger/30 bg-[var(--status-danger-tint)] text-status-danger"
              : "border-status-success/30 bg-[var(--status-success-tint)] text-status-success"
          }`}
        >
          <span>{state.feedbackBanner.message}</span>
          <button
            type="button"
            onClick={() => dispatch({ type: "CLEAR_FEEDBACK" })}
            aria-label="Dismiss notification"
            className="rounded-badge bg-[var(--surface-control)] px-2.5 py-0.5 text-[11px] font-semibold shadow-sm hover:bg-[var(--surface-card-hover)]"
          >
            Dismiss
          </button>
        </div>
      ) : null}

      {/* Persistent Reconnect / Mic Permission / Error Strip (z-30) */}
      {state.voiceStatus === "RECONNECTING" ? (
        <div
          role="alert"
          className="z-30 flex items-center justify-between border-b border-status-warning/30 bg-[var(--status-warning-tint)] px-4 py-2 text-xs font-semibold text-status-warning backdrop-blur-md"
        >
          <span>Reconnecting voice link (Attempt {state.reconnectAttempt} of 3)...</span>
        </div>
      ) : null}

      {state.voiceStatus === "DISCONNECTED" || state.voiceStatus === "MIC_DENIED" || state.voiceError ? (
        <div
          role="alert"
          className="z-30 flex flex-wrap items-center justify-between gap-2 border-b border-status-danger/30 bg-[var(--status-danger-tint)] px-4 py-2 text-xs font-medium text-status-danger backdrop-blur-md"
        >
          <span>
            {state.voiceStatus === "MIC_DENIED"
              ? "Microphone permission denied. Allow mic access in browser site settings and retry."
              : state.voiceError ?? "Voice connection lost."}
          </span>
          <button
            type="button"
            onClick={() => void startVoicePipeline()}
            className="rounded-badge bg-corbel-pill px-3 py-1 text-xs font-semibold text-corbel-onPill shadow-sm hover:opacity-90"
          >
            Reconnect Voice
          </button>
        </div>
      ) : null}

      {/* Mobile 4-Tab Switcher (< 1024px) */}
      <nav
        aria-label="Mobile Console Sections"
        className="sv-glass grid grid-cols-4 gap-1 border-b border-border-subtle px-2 py-1.5 lg:hidden"
      >
        {(
          [
            ["VOICE", "Voice & Quote"],
            ["ANALYTICS", "Analytics"],
            ["BOARD", "Karigar Board"],
            ["SLABS", "Slabs"],
          ] as [MobileTab, string][]
        ).map(([tabKey, label]) => (
          <button
            key={tabKey}
            type="button"
            onClick={() => {
              setMobileTab(tabKey);
              if (tabKey === "BOARD") setRightTab("BOARD");
              if (tabKey === "SLABS") setRightTab("INVENTORY");
              if (tabKey === "ANALYTICS") setRightTab("ANALYTICS");
            }}
            className={`min-h-[38px] truncate rounded-badge px-2 text-[11px] font-semibold transition-all sm:text-xs ${
              mobileTab === tabKey
                ? "bg-corbel-pill text-corbel-onPill shadow-sm"
                : "text-ink-secondary hover:bg-[var(--surface-control)] hover:text-ink-primary"
            }`}
          >
            {label}
          </button>
        ))}
      </nav>

      <main
        id="main-content"
        className="grid min-h-0 min-w-0 flex-1 grid-cols-1 overflow-y-auto overflow-x-hidden lg:grid-cols-[minmax(380px,40%)_1fr] lg:gap-3.5 lg:overflow-hidden lg:p-3.5"
      >
        {/* Left Panel: Voice & Commercial Engine */}
        <section
          aria-label="Voice and Quote Console"
          className={`${
            mobileTab === "VOICE" ? "flex" : "hidden lg:flex"
          } sv-glass min-h-0 min-w-0 flex-col gap-3.5 p-3.5 lg:rounded-card`}
        >
          {state.isInitializing ? (
            <div className="sv-glass-elevated rounded-card p-5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-muted">
                Active Quote Summary
              </p>
              <p className="mt-2 text-sm text-ink-secondary">Initializing operational session...</p>
            </div>
          ) : !state.session ? (
            <div className="sv-glass-elevated rounded-card p-5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-muted">
                Active Quote Summary
              </p>
              <p className="mt-2 text-sm text-ink-secondary">
                {state.authError
                  ? `Status error: ${state.authError}`
                  : "Session ended. Click Start Session to resume operational access."}
              </p>
            </div>
          ) : (
            <ActiveQuoteCard
              quote={state.activeQuote}
              maxAutoDiscountPct={state.health?.max_auto_discount_pct ?? 5.0}
              role={state.session.role}
              pulseTick={state.quotePulseTick}
              isShowroomFocused={state.session.mode === "SHOWROOM"}
              onOpenPrivacyPolicy={() => setLegalTab("privacy")}
              onCustomerUpdated={(payload) =>
                dispatch({ type: "APPLY_CUSTOMER_UPDATE", ...payload })
              }
              onReceiptUpdated={(payload) =>
                dispatch({ type: "APPLY_RECEIPT_UPDATE", ...payload })
              }
            />
          )}

          <TranscriptStream
            items={state.transcript}
            onSelectSamplePrompt={handleSamplePrompt}
            onSendCommand={handleSamplePrompt}
          />
        </section>

        {/* Right Panel: Workshop & Inventory Operations */}
        <section
          aria-label="Workshop and Slab Operations"
          className={`${
            mobileTab !== "VOICE" ? "flex" : "hidden lg:flex"
          } min-h-0 min-w-0 flex-col p-3 lg:p-0`}
        >
          {state.hydrateError ? (
            <div
              role="alert"
              className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-[16px] border border-status-danger/30 bg-[var(--status-danger-tint)] px-3.5 py-2.5 text-xs font-medium text-status-danger backdrop-blur-md"
            >
              <span>{state.hydrateError}</span>
              <button
                type="button"
                onClick={() => void hydrateWorkspace()}
                className="min-h-[32px] rounded-badge bg-corbel-pill px-3 text-xs font-semibold text-corbel-onPill shadow-sm hover:opacity-90"
              >
                Retry Load
              </button>
            </div>
          ) : null}
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div
              role="tablist"
              aria-label="Operations Board Tabs"
              className="hidden items-center gap-1 rounded-badge bg-[var(--surface-inset)] p-1 backdrop-blur-md lg:inline-flex"
            >
              <button
                type="button"
                role="tab"
                aria-selected={rightTab === "ANALYTICS"}
                onClick={() => setRightTab("ANALYTICS")}
                className={`rounded-badge px-3.5 py-1.5 text-[13px] font-semibold transition-all ${
                  rightTab === "ANALYTICS"
                    ? "bg-[var(--surface-overlay)] text-ink-primary shadow-[0_4px_12px_-4px_rgba(20,32,42,0.16)]"
                    : "text-ink-secondary hover:text-ink-primary"
                }`}
              >
                Sales Analytics
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={rightTab === "BOARD"}
                onClick={() => setRightTab("BOARD")}
                className={`rounded-badge px-3.5 py-1.5 text-[13px] font-semibold transition-all ${
                  rightTab === "BOARD"
                    ? "bg-[var(--surface-overlay)] text-ink-primary shadow-[0_4px_12px_-4px_rgba(20,32,42,0.16)]"
                    : "text-ink-secondary hover:text-ink-primary"
                }`}
              >
                Karigar Stage Board{" "}
                <span
                  className={`tabular-nums-mono ml-1.5 rounded-badge px-1.5 py-0.5 text-[11px] ${
                    rightTab === "BOARD" ? "bg-[var(--surface-inset)] text-ink-primary" : "bg-[var(--surface-control)] text-ink-secondary"
                  }`}
                >
                  {state.orders.length}
                </span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={rightTab === "INVENTORY"}
                onClick={() => setRightTab("INVENTORY")}
                className={`rounded-badge px-3.5 py-1.5 text-[13px] font-semibold transition-all ${
                  rightTab === "INVENTORY"
                    ? "bg-[var(--surface-overlay)] text-ink-primary shadow-[0_4px_12px_-4px_rgba(20,32,42,0.16)]"
                    : "text-ink-secondary hover:text-ink-primary"
                }`}
              >
                Marble Slab Inventory{" "}
                <span
                  className={`tabular-nums-mono ml-1.5 rounded-badge px-1.5 py-0.5 text-[11px] ${
                    rightTab === "INVENTORY" ? "bg-[var(--surface-inset)] text-ink-primary" : "bg-[var(--surface-control)] text-ink-secondary"
                  }`}
                >
                  {availableSlabCount}
                </span>
              </button>
            </div>

            {rightTab !== "ANALYTICS" ? (
              <div className="w-full sm:w-64 lg:ml-auto">
                <label htmlFor="ops-search" className="sr-only">
                  Filter orders or slabs
                </label>
                <input
                  id="ops-search"
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter deity, karigar, slab ID..."
                  className="h-9 w-full rounded-badge border border-border-subtle bg-[var(--surface-control)] px-4 text-xs text-ink-primary shadow-sm backdrop-blur-md placeholder:text-ink-muted focus:border-border-strong focus:bg-[var(--surface-card-hover)] focus:outline-none"
                />
              </div>
            ) : null}
          </div>

          {rightTab === "ANALYTICS" ? (
            <div className="flex min-h-0 flex-1 overflow-hidden">
              <CorbelDashboard
                embedded
                storeName="ShilpVani Studio"
                ownerName={OWNER_NAME_BY_ROLE[state.session?.role ?? "SALESPERSON"]}
                palette={palette}
                theme={theme}
                onThemeChange={setTheme}
                onPaletteChange={setPalette}
                onOpenLegal={(tabKey) => setLegalTab(tabKey)}
                workshopData={{
                  orders: state.orders,
                  slabs: state.slabs,
                  session: state.session,
                  health: state.health,
                  lastLatencyMs: state.lastLatencyMs,
                  acousticTelemetry: state.acousticTelemetry,
                  onSelectOrder: (order) => void handleSelectOrder(order),
                }}
              />
            </div>
          ) : rightTab === "INVENTORY" ? (
            <SlabInventoryTable
              slabs={state.slabs}
              loading={state.slabsLoading}
              searchQuery={searchQuery}
              highlightedSlabId={state.highlightedSlabId}
            />
          ) : (
            <KarigarStageBoard
              orders={state.orders}
              loading={state.ordersLoading}
              searchQuery={searchQuery}
              highlightedOrderId={state.highlightedOrderId}
              onSelectOrder={(order) => void handleSelectOrder(order)}
            />
          )}
        </section>
      </main>

      <footer
        aria-label="Legal and Business Information"
        className="sv-glass z-10 flex shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-border-subtle px-3 py-1.5 text-[11px] text-ink-muted sm:px-5"
      >
        <span className="font-medium text-ink-secondary">
          ShilpVani Marble Artistry Pvt. Ltd. &bull; Jaipur &amp; Makrana, Rajasthan, India
        </span>
        <nav aria-label="Compliance and Policy Links" className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <button
            type="button"
            onClick={() => setLegalTab("privacy")}
            className="font-medium underline-offset-2 hover:text-ink-primary hover:underline"
          >
            Privacy Policy
          </button>
          <button
            type="button"
            onClick={() => setLegalTab("terms")}
            className="font-medium underline-offset-2 hover:text-ink-primary hover:underline"
          >
            Terms of Service
          </button>
          <button
            type="button"
            onClick={() => setLegalTab("refunds")}
            className="font-medium underline-offset-2 hover:text-ink-primary hover:underline"
          >
            Refund Policy
          </button>
          <button
            type="button"
            onClick={() => setLegalTab("cookies")}
            className="font-medium underline-offset-2 hover:text-ink-primary hover:underline"
          >
            Cookie Settings
          </button>
          <button
            type="button"
            onClick={() => setLegalTab("business")}
            className="font-medium underline-offset-2 hover:text-ink-primary hover:underline"
          >
            Business &amp; SDKs
          </button>
          <button
            type="button"
            onClick={() => setLegalTab("delete")}
            className="font-semibold text-ink-primary underline-offset-2 hover:underline"
          >
            Delete My Data
          </button>
        </nav>
      </footer>

      <LegalComplianceModal
        isOpen={legalTab !== null}
        initialTab={legalTab ?? "privacy"}
        onClose={() => setLegalTab(null)}
        onOpenCookiePreferences={() => setCookieConsent("unset")}
        onClearLocalPreferences={handleClearLocalPreferences}
      />

      <CookieConsentBanner
        decision={cookieConsent}
        onDecide={handleCookieDecision}
        onOpenPolicy={() => setLegalTab("cookies")}
      />

      <OwnerApprovalModal
        gate={state.approvalGate}
        role={state.session?.role ?? "SALESPERSON"}
        onResolved={(payload) => {
          dispatch({ type: "APPLY_MANUAL_APPROVAL", ...payload });
          dispatch({
            type: "SET_FEEDBACK",
            tone: "success",
            message:
              payload.approval_status === "OWNER_APPROVED"
                ? "Discount approved by Shop Owner."
                : "Discount request rejected.",
          });
        }}
      />

      <StageAuditDrawer
        order={state.selectedOrderForAudit}
        logs={state.auditLogs}
        loading={state.auditLogsLoading}
        error={state.auditLogsError}
        onClose={() => dispatch({ type: "CLOSE_AUDIT_DRAWER" })}
      />
    </div>
  );
}

export function App() {
  const [pathname, setPathname] = useState<string>(() => window.location.pathname || "/");

  useEffect(() => {
    function handlePopState() {
      setPathname(window.location.pathname || "/");
    }
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  function navigateHome() {
    if (window.location.pathname !== "/") {
      window.history.pushState({}, "", "/");
    }
    setPathname("/");
  }

  return (
    <ErrorBoundary>
      <ConsoleProvider>
        <ShilpVaniConsole pathname={pathname} onNavigateHome={navigateHome} />
      </ConsoleProvider>
    </ErrorBoundary>
  );
}

export default App;
