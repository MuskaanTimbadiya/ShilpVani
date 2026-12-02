/** Canonical shared API & domain types synchronized with docs/API.md. */

export type UserRole = "SALESPERSON" | "SUPERVISOR" | "SHOP_OWNER";
export type ConsoleMode = "SHOWROOM" | "WORKSHOP";
export type WhatsAppMode = "LIVE" | "SANDBOX";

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
