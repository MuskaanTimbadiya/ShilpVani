import type {
  ApiErrorEnvelope,
  ConsoleMode,
  HealthResponse,
  SessionInfoResponse,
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

async function parseErrorEnvelope(response: Response): Promise<ApiErrorEnvelope> {
  try {
    const raw = (await response.json()) as Partial<ApiErrorEnvelope>;
    return {
      error_code: raw.error_code ?? `HTTP_${response.status}`,
      message: raw.message ?? "Request failed.",
      details: Array.isArray(raw.details) ? raw.details : [],
      retryable: Boolean(raw.retryable),
      request_id: raw.request_id ?? null,
    };
  } catch {
    return {
      error_code: `HTTP_${response.status}`,
      message: response.statusText || "Unexpected server error.",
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

export async function createOperationalSession(params: {
  role?: UserRole;
  mode?: ConsoleMode;
  pin?: string;
} = {}): Promise<SessionInfoResponse> {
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
