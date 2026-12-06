/** Canonical shared API & domain types synchronized with docs/API.md and docs/Design.md. */

export type UserRole = "SALESPERSON" | "SUPERVISOR" | "SHOP_OWNER";
export type ConsoleMode = "SHOWROOM" | "WORKSHOP";
export type WhatsAppMode = "LIVE" | "SANDBOX";

export type SlabStatus = "AVAILABLE" | "RESERVED" | "CONSUMED";
export type ApprovalStatus =
  | "AUTO_APPROVED"
  | "PENDING_OWNER"
  | "OWNER_APPROVED"
  | "REJECTED";
export type CarvingStage =
  | "BLOCK_CUTTING"
  | "ROUGH_CARVING"
  | "FINE_DETAILING"
  | "POLISHING"
  | "DISPATCH_READY";
export type ReceiptStatus =
  | "NOT_SENT"
  | "DISPATCHING"
  | "SENT"
  | "MOCK_SENT"
  | "DELIVERY_FAILED";

export type ApprovalDecision = "APPROVE" | "REJECT";
export type PaymentTerms = "ADVANCE_ONLY" | "PARTIAL_ADVANCE" | "CREDIT_UDHAAR";

export interface AcousticTelemetry {
  snrDb: number;
  noiseFloorDbfs: number;
  suppressionDb: number;
  speechActive: boolean;
}
export type ToolRunStatus = "RUNNING" | "COMPLETED" | "BLOCKED" | "FAILED";
export type VoiceConnectionState =
  | "IDLE"
  | "CONNECTING"
  | "READY"
  | "RECONNECTING"
  | "DISCONNECTED"
  | "MIC_DENIED";
export type AudioActivityState = "IDLE" | "LISTENING" | "SPEAKING" | "INTERRUPTED";

export interface ErrorDetail {
  field: string;
  issue: string;
}

export interface ApiErrorEnvelope {
  error_code: string;
  message: string;
  details: ErrorDetail[];
  retryable: boolean;
  request_id?: string | null;
}

export interface HealthResponse {
  status: string;
  db: string;
  whatsapp_mode: WhatsAppMode;
  max_auto_discount_pct: number;
  app_env: string;
  metadata?: Record<string, unknown>;
}

export interface SessionInfoResponse {
  session_id: string;
  role: UserRole;
  mode: ConsoleMode;
  expires_at: string;
  owner_verified: boolean;
  session_token?: string | null;
}

export interface MarbleSlab {
  slab_id: string;
  marble_type: string;
  height_inches: number;
  width_inches: number;
  depth_inches: number;
  rate_per_sqft: number;
  status: SlabStatus;
}

export interface InventoryListResponse {
  items: MarbleSlab[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface MoortiOrder {
  order_id: string;
  slab_id: string | null;
  customer_name: string;
  customer_phone: string;
  deity_name: string;
  size_inches: number;
  marble_type: string;
  quoted_amount: number;
  discount_pct: number;
  is_custom_pricing?: boolean;
  payment_terms?: PaymentTerms;
  credit_days?: number;
  approval_reasons?: string[];
  approval_status: ApprovalStatus;
  current_stage: CarvingStage;
  assigned_karigar: string;
  receipt_status: ReceiptStatus;
  updated_at: string;
}

export interface OrderListResponse {
  items: MoortiOrder[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface ArtisanStageLog {
  log_id: string;
  order_id: string;
  karigar_name: string;
  from_stage: CarvingStage | null;
  to_stage: CarvingStage;
  voice_transcript: string;
  timestamp: string;
}

export interface StageLogListResponse {
  order_id: string;
  items: ArtisanStageLog[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface ApprovalResponse {
  target_id: string;
  approval_status: ApprovalStatus;
  resolved_at: string;
  order_committed: boolean;
}

export interface CustomerUpdateResponse {
  order_id: string;
  customer_name: string;
  customer_phone: string;
  updated_at: string;
}

export interface RetryReceiptResponse {
  order_id: string;
  receipt_status: ReceiptStatus;
  updated_at: string;
  preview_text?: string | null;
}

export interface ActiveQuoteState {
  draft_id: string;
  order_id: string | null;
  slab_id: string | null;
  deity_name: string;
  size_inches: number;
  marble_type: string;
  base_amount: number;
  discount_pct: number;
  quoted_amount: number;
  is_custom_pricing?: boolean;
  payment_terms?: PaymentTerms;
  credit_days?: number;
  approval_reasons?: string[];
  approval_status: ApprovalStatus;
  customer_name: string | null;
  customer_phone: string | null;
  receipt_status: ReceiptStatus;
  receipt_preview?: string | null;
  receipt_error?: string | null;
}

export interface ApprovalGateState {
  draft_id: string;
  deity_name: string;
  size_inches: number;
  marble_type: string;
  requested_discount_pct: number;
  max_auto_discount_pct: number;
  margin_impact_inr: number;
  quoted_amount: number;
  is_custom_pricing?: boolean;
  payment_terms?: PaymentTerms;
  credit_days?: number;
  approval_reasons?: string[];
  timeout_seconds: number;
  quote_hash?: string | null;
  reason?: string;
  opened_at_ms: number;
}

export type TranscriptItem =
  | {
      kind: "speech";
      id: string;
      turn_id: string;
      speaker: "USER" | "ASSISTANT";
      text: string;
      interrupted: boolean;
      isFinal: boolean;
      ts: string;
    }
  | {
      kind: "tool";
      id: string;
      tool_name: string;
      status: ToolRunStatus;
      summary: string;
      ts: string;
    };

export interface WsEnvelope {
  type: string;
  payload: Record<string, unknown>;
  ts: string;
}

export interface DataDeletionRequestPayload {
  requester_name: string;
  contact: string;
  order_id?: string;
  reason?: string;
  consent_confirmed: boolean;
}

export interface DataDeletionResponse {
  request_id: string;
  status: "RECEIVED";
  sla_days: number;
  recorded_at: string;
  message: string;
}
