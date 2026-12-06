import type {
  ApiErrorEnvelope,
  ApprovalDecision,
  ApprovalResponse,
  ApprovalStatus,
  CarvingStage,
  ConsoleMode,
  CustomerUpdateResponse,
  DataDeletionRequestPayload,
  DataDeletionResponse,
  HealthResponse,
  InventoryListResponse,
  OrderListResponse,
  RetryReceiptResponse,
  SessionInfoResponse,
  SlabStatus,
  StageLogListResponse,
  UserRole,
} from "../types/contracts";

export class ApiClientError extends Error {
  readonly status: number;
  readonly envelope: ApiErrorEnvelope;

  constructor(status: number, envelope: ApiErrorEnvelope) {
    super(envelope.message);
    this.status = status;
    this.envelope = envelope;
  }
}

let inMemorySessionToken: string | null = null;

export function setSessionToken(token: string | null): void {
  inMemorySessionToken = token;
}

export function getSessionToken(): string | null {
  return inMemorySessionToken;
}

const UNSAFE_ERROR_PATTERNS =
  /(Traceback \(most recent call|\bFile "[^"]+"|\bsqlite3?\b|\bOperationalError\b|\bIntegrityError\b|\/Users\/|\/app\/|SELECT\s+.+\s+FROM)/i;

export function toSafeUserErrorMessage(rawMessage: unknown, fallback: string): string {
  if (typeof rawMessage !== "string") {
    return fallback;
  }
  const trimmed = rawMessage.trim();
  if (!trimmed || UNSAFE_ERROR_PATTERNS.test(trimmed)) {
    return fallback;
  }
  return trimmed;
}

async function parseErrorEnvelope(response: Response): Promise<ApiErrorEnvelope> {
  const genericFallback =
    response.status >= 500
      ? "Service temporarily unavailable. Please try again."
      : "Request failed.";
  try {
    const raw = (await response.json()) as Partial<ApiErrorEnvelope>;
    return {
      error_code: raw.error_code ?? `HTTP_${response.status}`,
      message: toSafeUserErrorMessage(raw.message, genericFallback),
      details: Array.isArray(raw.details) ? raw.details : [],
      retryable: Boolean(raw.retryable),
      request_id: raw.request_id ?? null,
    };
  } catch {
    return {
      error_code: `HTTP_${response.status}`,
      message: genericFallback,
      details: [],
      retryable: response.status >= 500,
    };
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const authHeader: Record<string, string> = inMemorySessionToken
    ? { Authorization: `Bearer ${inMemorySessionToken}` }
    : {};

  const response = await fetch(path, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...authHeader,
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    throw new ApiClientError(response.status, await parseErrorEnvelope(response));
  }

  return (await response.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>("/api/v1/health");
}

export async function createOperationalSession(
  params: {
    role?: UserRole;
    mode?: ConsoleMode;
    pin?: string;
  } = {}
): Promise<SessionInfoResponse> {
  const session = await apiRequest<SessionInfoResponse>("/api/v1/auth/session", {
    method: "POST",
    body: JSON.stringify(params),
  });
  setSessionToken(session.session_token ?? null);
  return session;
}

export function fetchCurrentSession(): Promise<SessionInfoResponse> {
  return apiRequest<SessionInfoResponse>("/api/v1/auth/session");
}

export function switchOperationalRole(params: {
  role: UserRole;
  mode?: ConsoleMode;
  pin?: string;
}): Promise<SessionInfoResponse> {
  return apiRequest<SessionInfoResponse>("/api/v1/auth/role", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export async function logoutOperationalSession(): Promise<void> {
  try {
    await apiRequest<{ status: string }>("/api/v1/auth/logout", {
      method: "POST",
    });
  } finally {
    setSessionToken(null);
  }
}

export function fetchInventory(params?: {
  status?: SlabStatus;
  marble_type?: string;
  min_height?: number;
  q?: string;
  limit?: number;
  offset?: number;
}): Promise<InventoryListResponse> {
  const query = new URLSearchParams();
  if (params?.status) query.set("status", params.status);
  if (params?.marble_type) query.set("marble_type", params.marble_type);
  if (params?.min_height !== undefined) query.set("min_height", String(params.min_height));
  if (params?.q) query.set("q", params.q);
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  if (params?.offset !== undefined) query.set("offset", String(params.offset));
  const qs = query.toString();
  return apiRequest<InventoryListResponse>(`/api/v1/inventory${qs ? `?${qs}` : ""}`);
}

export function fetchOrders(params?: {
  stage?: CarvingStage;
  karigar?: string;
  approval_status?: ApprovalStatus;
  q?: string;
  limit?: number;
  offset?: number;
}): Promise<OrderListResponse> {
  const query = new URLSearchParams();
  if (params?.stage) query.set("stage", params.stage);
  if (params?.karigar) query.set("karigar", params.karigar);
  if (params?.approval_status) query.set("approval_status", params.approval_status);
  if (params?.q) query.set("q", params.q);
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  if (params?.offset !== undefined) query.set("offset", String(params.offset));
  const qs = query.toString();
  return apiRequest<OrderListResponse>(`/api/v1/orders${qs ? `?${qs}` : ""}`);
}

export function fetchOrderLogs(orderId: string): Promise<StageLogListResponse> {
  return apiRequest<StageLogListResponse>(
    `/api/v1/orders/${encodeURIComponent(orderId)}/logs`
  );
}

export function submitManualApproval(
  targetId: string,
  body: { decision: ApprovalDecision; pin?: string; quote_hash?: string | null }
): Promise<ApprovalResponse> {
  return apiRequest<ApprovalResponse>(
    `/api/v1/orders/${encodeURIComponent(targetId)}/approval`,
    {
      method: "POST",
      body: JSON.stringify(body),
    }
  );
}

export function updateOrderCustomer(
  orderId: string,
  body: { customer_name: string; customer_phone: string }
): Promise<CustomerUpdateResponse> {
  return apiRequest<CustomerUpdateResponse>(
    `/api/v1/orders/${encodeURIComponent(orderId)}/customer`,
    {
      method: "PATCH",
      body: JSON.stringify(body),
    }
  );
}

export function retryOrderReceipt(orderId: string): Promise<RetryReceiptResponse> {
  return apiRequest<RetryReceiptResponse>(
    `/api/v1/orders/${encodeURIComponent(orderId)}/retry-receipt`,
    {
      method: "POST",
    }
  );
}

export function submitDataDeletionRequest(
  body: DataDeletionRequestPayload
): Promise<DataDeletionResponse> {
  const sanitizedPayload: Record<string, unknown> = {
    requester_name: body.requester_name.trim(),
    contact: body.contact.trim(),
    consent_confirmed: Boolean(body.consent_confirmed),
  };
  const trimmedOrderId = body.order_id?.trim();
  if (trimmedOrderId) {
    sanitizedPayload.order_id = trimmedOrderId;
  }
  const trimmedReason = body.reason?.trim();
  if (trimmedReason) {
    sanitizedPayload.reason = trimmedReason;
  }

  return apiRequest<DataDeletionResponse>("/api/v1/privacy/deletion-request", {
    method: "POST",
    body: JSON.stringify(sanitizedPayload),
  });
}
