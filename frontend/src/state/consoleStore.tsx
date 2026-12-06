import { createContext, useContext, useReducer, type Dispatch, type ReactNode } from "react";
import type {
  AcousticTelemetry,
  ActiveQuoteState,
  ApprovalGateState,
  ApprovalStatus,
  ArtisanStageLog,
  AudioActivityState,
  CarvingStage,
  HealthResponse,
  MarbleSlab,
  MoortiOrder,
  PaymentTerms,
  ReceiptStatus,
  SessionInfoResponse,
  ToolRunStatus,
  TranscriptItem,
  VoiceConnectionState,
  WsEnvelope,
} from "../types/contracts";

export interface ConsoleState {
  health: HealthResponse | null;
  session: SessionInfoResponse | null;
  isInitializing: boolean;
  authError: string | null;

  slabs: MarbleSlab[];
  slabsLoading: boolean;
  orders: MoortiOrder[];
  ordersLoading: boolean;
  hydrateError: string | null;

  activeQuote: ActiveQuoteState | null;
  approvalGate: ApprovalGateState | null;
  transcript: TranscriptItem[];

  voiceStatus: VoiceConnectionState;
  audioActivity: AudioActivityState;
  micRms: number;
  aiRms: number;
  lastLatencyMs: number | null;
  acousticTelemetry: AcousticTelemetry | null;
  voiceModelActive: string | null;
  reconnectAttempt: number;
  voiceError: string | null;

  selectedOrderForAudit: MoortiOrder | null;
  auditLogs: ArtisanStageLog[];
  auditLogsLoading: boolean;
  auditLogsError: string | null;

  feedbackBanner: { tone: "success" | "danger"; message: string } | null;

  quotePulseTick: number;
  highlightedOrderId: string | null;
  highlightedSlabId: string | null;
}

export const initialConsoleState: ConsoleState = {
  health: null,
  session: null,
  isInitializing: true,
  authError: null,

  slabs: [],
  slabsLoading: false,
  orders: [],
  ordersLoading: false,
  hydrateError: null,

  activeQuote: null,
  approvalGate: null,
  transcript: [],

  voiceStatus: "IDLE",
  audioActivity: "IDLE",
  micRms: 0,
  aiRms: 0,
  lastLatencyMs: null,
  acousticTelemetry: null,
  voiceModelActive: null,
  reconnectAttempt: 0,
  voiceError: null,

  selectedOrderForAudit: null,
  auditLogs: [],
  auditLogsLoading: false,
  auditLogsError: null,

  feedbackBanner: null,

  quotePulseTick: 0,
  highlightedOrderId: null,
  highlightedSlabId: null,
};

export type ConsoleAction =
  | { type: "INIT_START" }
  | { type: "INIT_SUCCESS"; health: HealthResponse; session: SessionInfoResponse }
  | { type: "INIT_ERROR"; message: string }
  | { type: "SESSION_UPDATED"; session: SessionInfoResponse | null }
  | { type: "HYDRATE_LOADING" }
  | { type: "HYDRATE_DATA"; slabs: MarbleSlab[]; orders: MoortiOrder[] }
  | { type: "HYDRATE_ERROR"; message?: string }
  | { type: "SET_VOICE_STATUS"; status: VoiceConnectionState; reconnectAttempt?: number }
  | { type: "SET_AUDIO_ACTIVITY"; activity: AudioActivityState }
  | { type: "SET_MIC_RMS"; rms: number }
  | { type: "SET_AI_RMS"; rms: number }
  | { type: "SET_ACOUSTIC_TELEMETRY"; telemetry: AcousticTelemetry | null }
  | { type: "SET_VOICE_ERROR"; message: string | null }
  | { type: "OPEN_AUDIT_DRAWER"; order: MoortiOrder }
  | { type: "SET_AUDIT_LOGS"; logs: ArtisanStageLog[] }
  | { type: "SET_AUDIT_ERROR"; message: string }
  | { type: "CLOSE_AUDIT_DRAWER" }
  | { type: "SET_FEEDBACK"; tone: "success" | "danger"; message: string }
  | { type: "CLEAR_FEEDBACK" }
  | { type: "APPLY_CUSTOMER_UPDATE"; order_id: string; customer_name: string; customer_phone: string; updated_at: string }
  | { type: "APPLY_RECEIPT_UPDATE"; order_id: string; receipt_status: ReceiptStatus; preview_text?: string | null; error_message?: string | null }
  | { type: "APPLY_MANUAL_APPROVAL"; target_id: string; approval_status: ApprovalStatus }
  | { type: "CLEAR_HIGHLIGHTS" }
  | { type: "WS_EVENT"; envelope: WsEnvelope };

function upsertSpeechTurn(
  transcript: TranscriptItem[],
  params: {
    speaker: "USER" | "ASSISTANT";
    text: string;
    turn_id: string;
    interrupted: boolean;
    isFinal: boolean;
    ts: string;
  }
): TranscriptItem[] {
  const existingIndex = [...transcript]
    .reverse()
    .findIndex(
      (item) =>
        item.kind === "speech" &&
        item.turn_id === params.turn_id &&
        item.speaker === params.speaker
    );

  if (existingIndex === -1) {
    return [
      ...transcript,
      {
        kind: "speech",
        id: `${params.turn_id}:${params.speaker}:${transcript.length}`,
        turn_id: params.turn_id,
        speaker: params.speaker,
        text: params.text,
        interrupted: params.interrupted,
        isFinal: params.isFinal,
        ts: params.ts,
      },
    ];
  }

  const realIdx = transcript.length - 1 - existingIndex;
  const current = transcript[realIdx];
  if (current.kind !== "speech") {
    return transcript;
  }
  const next = [...transcript];
  next[realIdx] = {
    ...current,
    text: params.text,
    interrupted: current.interrupted || params.interrupted,
    isFinal: current.isFinal || params.isFinal,
    ts: params.ts,
  };
  return next;
}

function upsertToolEntry(
  transcript: TranscriptItem[],
  params: { tool_name: string; status: ToolRunStatus; summary: string; ts: string }
): TranscriptItem[] {
  const last = transcript[transcript.length - 1];
  if (last && last.kind === "tool" && last.tool_name === params.tool_name && last.status === "RUNNING") {
    const next = [...transcript];
    next[next.length - 1] = { ...last, status: params.status, summary: params.summary, ts: params.ts };
    return next;
  }
  return [
    ...transcript,
    {
      kind: "tool",
      id: `tool:${params.tool_name}:${transcript.length}`,
      tool_name: params.tool_name,
      status: params.status,
      summary: params.summary,
      ts: params.ts,
    },
  ];
}

export function consoleReducer(state: ConsoleState, action: ConsoleAction): ConsoleState {
  switch (action.type) {
    case "INIT_START":
      return { ...state, isInitializing: true, authError: null };
    case "INIT_SUCCESS":
      return {
        ...state,
        isInitializing: false,
        health: action.health,
        session: action.session,
        authError: null,
      };
    case "INIT_ERROR":
      return { ...state, isInitializing: false, authError: action.message };
    case "SESSION_UPDATED":
      return {
        ...state,
        session: action.session,
        authError: null,
        voiceStatus: action.session ? state.voiceStatus : "IDLE",
        audioActivity: action.session ? state.audioActivity : "IDLE",
      };
    case "HYDRATE_LOADING":
      return { ...state, slabsLoading: true, ordersLoading: true, hydrateError: null };
    case "HYDRATE_DATA":
      return {
        ...state,
        slabs: action.slabs,
        orders: action.orders,
        slabsLoading: false,
        ordersLoading: false,
        hydrateError: null,
      };
    case "HYDRATE_ERROR":
      return {
        ...state,
        slabsLoading: false,
        ordersLoading: false,
        hydrateError: action.message ?? "Unable to load workshop orders and slab inventory.",
      };
    case "SET_VOICE_STATUS":
      return {
        ...state,
        voiceStatus: action.status,
        reconnectAttempt: action.reconnectAttempt ?? state.reconnectAttempt,
      };
    case "SET_AUDIO_ACTIVITY":
      return { ...state, audioActivity: action.activity };
    case "SET_MIC_RMS":
      return { ...state, micRms: action.rms };
    case "SET_AI_RMS":
      return { ...state, aiRms: action.rms };
    case "SET_ACOUSTIC_TELEMETRY":
      return { ...state, acousticTelemetry: action.telemetry };
    case "SET_VOICE_ERROR":
      return { ...state, voiceError: action.message };
    case "OPEN_AUDIT_DRAWER":
      return {
        ...state,
        selectedOrderForAudit: action.order,
        auditLogs: [],
        auditLogsLoading: true,
        auditLogsError: null,
      };
    case "SET_AUDIT_LOGS":
      return {
        ...state,
        auditLogs: action.logs,
        auditLogsLoading: false,
        auditLogsError: null,
      };
    case "SET_AUDIT_ERROR":
      return {
        ...state,
        auditLogs: [],
        auditLogsLoading: false,
        auditLogsError: action.message,
      };
    case "CLOSE_AUDIT_DRAWER":
      return {
        ...state,
        selectedOrderForAudit: null,
        auditLogs: [],
        auditLogsLoading: false,
        auditLogsError: null,
      };
    case "SET_FEEDBACK":
      return {
        ...state,
        feedbackBanner: { tone: action.tone, message: action.message },
      };
    case "CLEAR_FEEDBACK":
      return { ...state, feedbackBanner: null };
    case "APPLY_CUSTOMER_UPDATE":
      return {
        ...state,
        orders: state.orders.map((o) =>
          o.order_id === action.order_id
            ? {
                ...o,
                customer_name: action.customer_name,
                customer_phone: action.customer_phone,
                updated_at: action.updated_at,
              }
            : o
        ),
        activeQuote:
          state.activeQuote?.order_id === action.order_id
            ? {
                ...state.activeQuote,
                customer_name: action.customer_name,
                customer_phone: action.customer_phone,
              }
            : state.activeQuote,
      };
    case "APPLY_RECEIPT_UPDATE":
      return {
        ...state,
        orders: state.orders.map((o) =>
          o.order_id === action.order_id ? { ...o, receipt_status: action.receipt_status } : o
        ),
        activeQuote:
          state.activeQuote?.order_id === action.order_id
            ? {
                ...state.activeQuote,
                receipt_status: action.receipt_status,
                receipt_preview: action.preview_text ?? state.activeQuote.receipt_preview,
                receipt_error: action.error_message ?? null,
              }
            : state.activeQuote,
        quotePulseTick: state.quotePulseTick + 1,
      };
    case "APPLY_MANUAL_APPROVAL":
      return {
        ...state,
        approvalGate:
          state.approvalGate?.draft_id === action.target_id ? null : state.approvalGate,
        activeQuote:
          state.activeQuote &&
          (state.activeQuote.draft_id === action.target_id ||
            state.activeQuote.order_id === action.target_id)
            ? { ...state.activeQuote, approval_status: action.approval_status }
            : state.activeQuote,
        quotePulseTick: state.quotePulseTick + 1,
      };
    case "CLEAR_HIGHLIGHTS":
      return { ...state, highlightedOrderId: null, highlightedSlabId: null };
    case "WS_EVENT": {
      const { type, payload, ts } = action.envelope;
      const measuredLatency =
        typeof payload.latency_ms === "number" && Number.isFinite(payload.latency_ms)
          ? payload.latency_ms
          : state.lastLatencyMs;
      switch (type) {
        case "ACOUSTIC_TELEMETRY":
          return {
            ...state,
            acousticTelemetry: {
              snrDb: Number(payload.snr_db ?? 0),
              noiseFloorDbfs: Number(payload.noise_floor_dbfs ?? -96),
              suppressionDb: Number(payload.rumble_rejection_db ?? 0),
              speechActive: Boolean(payload.speech_active),
            },
          };
        case "SESSION_READY":
          return {
            ...state,
            voiceStatus: "READY",
            audioActivity: "LISTENING",
            voiceModelActive: payload.model_active ? String(payload.model_active) : null,
            reconnectAttempt: 0,
            voiceError: null,
          };
        case "AUDIO_INTERRUPTED":
          return {
            ...state,
            audioActivity: "INTERRUPTED",
            aiRms: 0,
          };
        case "TRANSCRIPT_PARTIAL":
        case "TRANSCRIPT_FINAL":
          return {
            ...state,
            lastLatencyMs: measuredLatency,
            transcript: upsertSpeechTurn(state.transcript, {
              speaker: (payload.speaker === "USER" ? "USER" : "ASSISTANT"),
              text: String(payload.text ?? ""),
              turn_id: String(payload.turn_id ?? "turn"),
              interrupted: Boolean(payload.interrupted),
              isFinal: type === "TRANSCRIPT_FINAL",
              ts,
            }),
          };
        case "TOOL_EVENT":
          return {
            ...state,
            transcript: upsertToolEntry(state.transcript, {
              tool_name: String(payload.tool_name ?? "tool"),
              status: (payload.status as ToolRunStatus) ?? "RUNNING",
              summary: String(payload.summary ?? ""),
              ts,
            }),
          };
        case "QUOTE_UPDATED": {
          const slabId = payload.slab_id ? String(payload.slab_id) : null;
          return {
            ...state,
            activeQuote: {
              draft_id: String(payload.draft_id ?? ""),
              order_id: payload.order_id ? String(payload.order_id) : null,
              slab_id: slabId,
              deity_name: String(payload.deity_name ?? ""),
              size_inches: Number(payload.size_inches ?? 0),
              marble_type: String(payload.marble_type ?? ""),
              base_amount: Number(payload.base_amount ?? 0),
              discount_pct: Number(payload.discount_pct ?? 0),
              quoted_amount: Number(payload.quoted_amount ?? 0),
              is_custom_pricing: Boolean(payload.is_custom_pricing),
              payment_terms: (payload.payment_terms as PaymentTerms) ?? "ADVANCE_ONLY",
              credit_days: Number(payload.credit_days ?? 0),
              approval_reasons: Array.isArray(payload.approval_reasons)
                ? payload.approval_reasons.map(String)
                : [],
              approval_status: (payload.approval_status as ApprovalStatus) ?? "AUTO_APPROVED",
              customer_name: payload.customer_name ? String(payload.customer_name) : null,
              customer_phone: payload.customer_phone ? String(payload.customer_phone) : null,
              receipt_status: state.activeQuote?.receipt_status ?? "NOT_SENT",
              receipt_preview: state.activeQuote?.receipt_preview ?? null,
              receipt_error: null,
            },
            lastLatencyMs: measuredLatency,
            highlightedSlabId: slabId,
            quotePulseTick: state.quotePulseTick + 1,
          };
        }
        case "APPROVAL_REQUIRED":
          return {
            ...state,
            lastLatencyMs: measuredLatency,
            approvalGate: {
              draft_id: String(payload.draft_id ?? ""),
              deity_name: String(payload.deity_name ?? ""),
              size_inches: Number(payload.size_inches ?? 0),
              marble_type: String(payload.marble_type ?? ""),
              requested_discount_pct: Number(payload.requested_discount_pct ?? 0),
              max_auto_discount_pct: Number(payload.max_auto_discount_pct ?? 5),
              margin_impact_inr: Number(payload.margin_impact_inr ?? 0),
              quoted_amount: Number(payload.quoted_amount ?? 0),
              is_custom_pricing: Boolean(payload.is_custom_pricing),
              payment_terms: (payload.payment_terms as PaymentTerms) ?? "ADVANCE_ONLY",
              credit_days: Number(payload.credit_days ?? 0),
              approval_reasons: Array.isArray(payload.approval_reasons)
                ? payload.approval_reasons.map(String)
                : [],
              timeout_seconds: Number(payload.timeout_seconds ?? 30),
              quote_hash: payload.quote_hash ? String(payload.quote_hash) : null,
              reason: payload.reason ? String(payload.reason) : undefined,
              opened_at_ms: Date.now(),
            },
          };
        case "APPROVAL_RESOLVED": {
          const resolvedStatus = (payload.approval_status as ApprovalStatus) ?? "PENDING_OWNER";
          return {
            ...state,
            lastLatencyMs: measuredLatency,
            approvalGate: null,
            activeQuote: state.activeQuote
              ? { ...state.activeQuote, approval_status: resolvedStatus }
              : null,
            quotePulseTick: state.quotePulseTick + 1,
          };
        }
        case "STAGE_UPDATED": {
          const orderId = String(payload.order_id ?? "");
          const toStage = payload.to_stage as CarvingStage;
          const karigar = String(payload.assigned_karigar ?? "");
          const updatedAt = String(payload.updated_at ?? ts);
          const exists = state.orders.some((o) => o.order_id === orderId);
          const nextOrders: MoortiOrder[] = exists
            ? state.orders.map((o) =>
                o.order_id === orderId
                  ? { ...o, current_stage: toStage, assigned_karigar: karigar, updated_at: updatedAt }
                  : o
              )
            : [
                {
                  order_id: orderId,
                  slab_id: state.activeQuote?.slab_id ?? null,
                  customer_name: state.activeQuote?.customer_name ?? "Customer",
                  customer_phone: state.activeQuote?.customer_phone ?? "",
                  deity_name: String(payload.deity_name ?? state.activeQuote?.deity_name ?? ""),
                  size_inches: Number(payload.size_inches ?? state.activeQuote?.size_inches ?? 24),
                  marble_type: String(payload.marble_type ?? state.activeQuote?.marble_type ?? ""),
                  quoted_amount: state.activeQuote?.quoted_amount ?? 0,
                  discount_pct: state.activeQuote?.discount_pct ?? 0,
                  approval_status: state.activeQuote?.approval_status ?? "AUTO_APPROVED",
                  current_stage: toStage,
                  assigned_karigar: karigar,
                  receipt_status: "NOT_SENT",
                  updated_at: updatedAt,
                },
                ...state.orders,
              ];

          // Mark reserved slab if newly committed order used activeQuote.slab_id
          const usedSlabId = !exists ? state.activeQuote?.slab_id : null;
          const nextSlabs = usedSlabId
            ? state.slabs.map((s) => (s.slab_id === usedSlabId ? { ...s, status: "RESERVED" as const } : s))
            : state.slabs;

          return {
            ...state,
            orders: nextOrders,
            slabs: nextSlabs,
            highlightedOrderId: orderId,
          };
        }
        case "RECEIPT_STATUS": {
          const orderId = String(payload.order_id ?? "");
          const rStatus = (payload.receipt_status as ReceiptStatus) ?? "NOT_SENT";
          const preview = payload.preview_text ? String(payload.preview_text) : null;
          const errMsg = payload.error_message ? String(payload.error_message) : null;
          return {
            ...state,
            orders: state.orders.map((o) =>
              o.order_id === orderId ? { ...o, receipt_status: rStatus } : o
            ),
            activeQuote:
              state.activeQuote?.order_id === orderId || state.activeQuote?.order_id === null
                ? {
                    ...state.activeQuote,
                    order_id: state.activeQuote.order_id ?? orderId,
                    receipt_status: rStatus,
                    receipt_preview: preview ?? state.activeQuote.receipt_preview,
                    receipt_error: errMsg,
                  }
                : state.activeQuote,
            quotePulseTick: state.quotePulseTick + 1,
          };
        }
        case "ERROR":
          return {
            ...state,
            voiceError: String(payload.message ?? "Voice engine error."),
          };
        default:
          return state;
      }
    }
    default:
      return state;
  }
}

interface ConsoleContextValue {
  state: ConsoleState;
  dispatch: Dispatch<ConsoleAction>;
}

const ConsoleContext = createContext<ConsoleContextValue | null>(null);

export function ConsoleProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(consoleReducer, initialConsoleState);
  return (
    <ConsoleContext.Provider value={{ state, dispatch }}>
      {children}
    </ConsoleContext.Provider>
  );
}

export function useConsoleStore(): ConsoleContextValue {
  const ctx = useContext(ConsoleContext);
  if (!ctx) {
    throw new Error("useConsoleStore must be used inside ConsoleProvider.");
  }
  return ctx;
}
