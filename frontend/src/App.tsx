import { useCallback, useEffect, useRef, useState } from "react";
import { MicCapture, MicPermissionDeniedError } from "./audio/micCapture";
import { PcmPlayer } from "./audio/pcmPlayer";
import { ActiveQuoteCard } from "./components/ActiveQuoteCard";
import { HeaderBar } from "./components/HeaderBar";
import { KarigarStageBoard } from "./components/KarigarStageBoard";
import { OwnerApprovalModal } from "./components/OwnerApprovalModal";
import { SlabInventoryTable } from "./components/SlabInventoryTable";
import { StageAuditDrawer } from "./components/StageAuditDrawer";
import { TranscriptStream } from "./components/TranscriptStream";
import {
  createOperationalSession,
  fetchHealth,
  fetchInventory,
  fetchOrderLogs,
  fetchOrders,
  logoutOperationalSession,
  switchOperationalRole,
} from "./services/apiClient";
import { LiveWsClient } from "./services/wsClient";
import { ConsoleProvider, useConsoleStore } from "./state/consoleStore";
import type { ConsoleMode, MoortiOrder, UserRole } from "./types/contracts";

type RightTab = "BOARD" | "INVENTORY";
type MobileTab = "VOICE" | "BOARD" | "SLABS";

function ShilpVaniConsole() {
  const { state, dispatch } = useConsoleStore();
  const [rightTab, setRightTab] = useState<RightTab>("BOARD");
  const [mobileTab, setMobileTab] = useState<MobileTab>("VOICE");
  const [searchQuery, setSearchQuery] = useState("");

  const wsRef = useRef<LiveWsClient | null>(null);
  const micRef = useRef<MicCapture | null>(null);
  const playerRef = useRef<PcmPlayer | null>(null);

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
        setRightTab(sessionData.mode === "WORKSHOP" ? "BOARD" : "INVENTORY");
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
    dispatch({ type: "SET_VOICE_ERROR", message: null });
    dispatch({ type: "SET_VOICE_STATUS", status: "CONNECTING", reconnectAttempt: 0 });

    const player = new PcmPlayer({
      onPlaybackStateChange: (isSpeaking, rms) => {
        dispatch({ type: "SET_AI_RMS", rms });
        dispatch({ type: "SET_AUDIO_ACTIVITY", activity: isSpeaking ? "SPEAKING" : "LISTENING" });
      },
    });
    playerRef.current = player;

    const mic = new MicCapture();
    micRef.current = mic;

    const ws = new LiveWsClient({
      onOpen: () => {
        ws.sendEvent("SESSION_START", {
          mode: state.session?.mode ?? "SHOWROOM",
          role: state.session?.role ?? "SALESPERSON",
        });
      },
      onServerEvent: (envelope) => {
        if (envelope.type === "AUDIO_INTERRUPTED") {
          player.flush();
        }
        dispatch({ type: "WS_EVENT", envelope });
        if (envelope.type === "SESSION_READY") {
          void mic
            .start({
              onAudioChunk: (pcm) => ws.sendAudio(pcm),
              onRms: (rms) => dispatch({ type: "SET_MIC_RMS", rms }),
            })
            .catch((err: unknown) => {
              if (err instanceof MicPermissionDeniedError) {
                dispatch({ type: "SET_VOICE_STATUS", status: "MIC_DENIED" });
                dispatch({ type: "SET_VOICE_ERROR", message: err.message });
              } else {
                dispatch({
                  type: "SET_VOICE_ERROR",
                  message: err instanceof Error ? err.message : "Microphone capture failed.",
                });
              }
            });
        }
      },
      onAudioData: (buffer) => {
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
    setRightTab(nextMode === "WORKSHOP" ? "BOARD" : "INVENTORY");
    try {
      const updated = await switchOperationalRole({ role: state.session.role, mode: nextMode });
      dispatch({ type: "SESSION_UPDATED", session: updated });
      wsRef.current?.sendEvent("CONTEXT_UPDATE", { role: updated.role, mode: nextMode });
    } catch (err: unknown) {
      dispatch({
        type: "INIT_ERROR",
        message: err instanceof Error ? err.message : "Unable to switch mode.",
      });
    }
  }

  async function handleLogout() {
    await stopVoicePipeline();
    await logoutOperationalSession();
    dispatch({ type: "SESSION_UPDATED", session: null });
  }

  async function handleStartSession() {
    dispatch({ type: "INIT_START" });
    try {
      const [healthData, sessionData] = await Promise.all([
        fetchHealth(),
        createOperationalSession(),
      ]);
      dispatch({ type: "INIT_SUCCESS", health: healthData, session: sessionData });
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
    } catch {
      dispatch({ type: "SET_AUDIT_LOGS", logs: [] });
    }
  }

  function handleSamplePrompt(promptText: string) {
    const sent = wsRef.current?.sendEvent("TEXT_PROMPT", { text: promptText });
    if (!sent) {
      dispatch({
        type: "SET_VOICE_ERROR",
        message: `Click "Start Live Session" to send or speak: "${promptText}"`,
      });
    }
  }

  const availableSlabCount = state.slabs.filter((s) => s.status === "AVAILABLE").length;

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-surface-canvas text-ink-primary">
      <HeaderBar
        health={state.health}
        session={state.session}
        isInitializing={state.isInitializing}
        error={state.authError}
        voiceStatus={state.voiceStatus}
        audioActivity={state.audioActivity}
        micRms={state.micRms}
        aiRms={state.aiRms}
        onStartVoice={() => void startVoicePipeline()}
        onStopVoice={() => void stopVoicePipeline()}
        onModeChange={(m) => void handleModeChange(m)}
        onRoleChange={(r) => void handleRoleChange(r)}
        onLogout={() => void handleLogout()}
        onStartSession={() => void handleStartSession()}
      />

      {/* Persistent Reconnect / Mic Permission / Error Strip (z-30) */}
      {state.voiceStatus === "RECONNECTING" ? (
        <div
          role="alert"
          className="z-30 flex items-center justify-between border-b border-status-warning/40 bg-[var(--status-warning-tint)] px-4 py-2 text-xs font-medium text-status-warning"
        >
          <span>Reconnecting voice link (Attempt {state.reconnectAttempt} of 3)...</span>
        </div>
      ) : null}

      {state.voiceStatus === "DISCONNECTED" || state.voiceStatus === "MIC_DENIED" || state.voiceError ? (
        <div
          role="alert"
          className="z-30 flex flex-wrap items-center justify-between gap-2 border-b border-status-danger/40 bg-[var(--status-danger-tint)] px-4 py-2 text-xs text-status-danger"
        >
          <span>
            {state.voiceStatus === "MIC_DENIED"
              ? "Microphone permission denied. Allow mic access in browser site settings and retry."
              : state.voiceError ?? "Voice connection lost."}
          </span>
          <button
            type="button"
            onClick={() => void startVoicePipeline()}
            className="rounded-control border border-status-danger bg-surface-panel px-2.5 py-1 text-xs font-semibold text-status-danger"
          >
            Reconnect Voice
          </button>
        </div>
      ) : null}

      {/* Mobile 3-Tab Switcher (< 1024px) */}
      <nav
        aria-label="Mobile Console Sections"
        className="grid grid-cols-3 border-b border-border-subtle bg-surface-panel lg:hidden"
      >
        {(
          [
            ["VOICE", "Voice & Quote"],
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
            }}
            className={`min-h-[44px] border-b-2 text-xs font-semibold ${
              mobileTab === tabKey
                ? "border-voice-live text-voice-live"
                : "border-transparent text-ink-secondary"
            }`}
          >
            {label}
          </button>
        ))}
      </nav>

      <main className="grid min-h-0 flex-1 grid-cols-1 overflow-y-auto lg:grid-cols-[minmax(380px,40%)_1fr] lg:overflow-hidden">
        {/* Left Panel: Voice & Commercial Engine */}
        <section
          aria-label="Voice and Quote Console"
          className={`${
            mobileTab === "VOICE" ? "flex" : "hidden lg:flex"
          } min-h-0 flex-col gap-4 border-b border-border-subtle bg-surface-panel p-4 lg:border-b-0 lg:border-r`}
        >
          {state.isInitializing ? (
            <div className="rounded-card border border-border-subtle bg-surface-elevated p-5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.04em] text-ink-muted">
                Active Quote Summary
              </p>
              <p className="mt-2 text-sm text-ink-secondary">Initializing operational session...</p>
            </div>
          ) : !state.session ? (
            <div className="rounded-card border border-border-subtle bg-surface-elevated p-5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.04em] text-ink-muted">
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
          />
        </section>

        {/* Right Panel: Workshop & Inventory Operations */}
        <section
          aria-label="Workshop and Slab Operations"
          className={`${
            mobileTab !== "VOICE" ? "flex" : "hidden lg:flex"
          } min-h-0 flex-col bg-surface-canvas p-4`}
        >
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div role="tablist" aria-label="Operations Board Tabs" className="hidden gap-4 lg:flex">
              <button
                type="button"
                role="tab"
                aria-selected={rightTab === "BOARD"}
                onClick={() => setRightTab("BOARD")}
                className={`border-b-2 pb-1.5 text-sm font-semibold transition-colors ${
                  rightTab === "BOARD"
                    ? "border-voice-live text-ink-primary"
                    : "border-transparent text-ink-secondary hover:text-ink-primary"
                }`}
              >
                Karigar Stage Board{" "}
                <span className="tabular-nums-mono ml-1 rounded-badge bg-surface-elevated px-1.5 py-0.5 text-[11px]">
                  {state.orders.length}
                </span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={rightTab === "INVENTORY"}
                onClick={() => setRightTab("INVENTORY")}
                className={`border-b-2 pb-1.5 text-sm font-semibold transition-colors ${
                  rightTab === "INVENTORY"
                    ? "border-voice-live text-ink-primary"
                    : "border-transparent text-ink-secondary hover:text-ink-primary"
                }`}
              >
                Marble Slab Inventory{" "}
                <span className="tabular-nums-mono ml-1 rounded-badge bg-surface-elevated px-1.5 py-0.5 text-[11px]">
                  {availableSlabCount}
                </span>
              </button>
            </div>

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
                className="h-9 w-full rounded-control border border-border-subtle bg-surface-panel px-3 text-xs text-ink-primary placeholder:text-ink-muted focus:border-border-strong"
              />
            </div>
          </div>

          {rightTab === "INVENTORY" ? (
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

      <OwnerApprovalModal
        gate={state.approvalGate}
        role={state.session?.role ?? "SALESPERSON"}
        onResolved={(payload) => dispatch({ type: "APPLY_MANUAL_APPROVAL", ...payload })}
      />

      <StageAuditDrawer
        order={state.selectedOrderForAudit}
        logs={state.auditLogs}
        loading={state.auditLogsLoading}
        onClose={() => dispatch({ type: "CLOSE_AUDIT_DRAWER" })}
      />
    </div>
  );
}

export function App() {
  return (
    <ConsoleProvider>
      <ShilpVaniConsole />
    </ConsoleProvider>
  );
}

export default App;
