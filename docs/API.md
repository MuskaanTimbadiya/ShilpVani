# API & Integration Specification (`API.md`): ShilpVani

**Version:** 1.0  
**Sources of Truth:** `docs/PRD.md`, `ARCHITECTURE.md`, `docs/DATABASE.md`  
**Scope:** Internal WebSocket/REST Contracts, AI Function Tooling, External Integrations & Fault-Tolerance Rules

---

## 1. Communication Architecture Overview

ShilpVani uses a single-origin FastAPI backend serving both the React operational console and all internal/external API boundaries:

1. **Multiplexed WebSocket Relay (`/ws/live`):** Real-time channel carrying bidirectional PCM audio (`16 kHz` uplink / `24 kHz` downlink) and server-authoritative JSON state sync events (`<200 ms` UI updates, `<150 ms` barge-in cutoff).
2. **REST API (`/api/v1/*`):** Minimal endpoints for initial board/inventory hydration, Stage Audit Trail inspection, and deterministic manual fallback actions (Owner PIN approval, customer phone typo correction, WhatsApp retry).
3. **Server-Side AI Tooling:** Five Gemini Live function tools executed strictly inside the FastAPI backend—never directly from the browser.
4. **Outbound Messaging:** Server-side Twilio WhatsApp Business API integration (with automatic dry-run sandbox fallback).

---

## 2. Endpoints, Methods & Purpose

### 2.1 WebSocket Endpoint

| Endpoint | Protocol | Purpose |
| :--- | :--- | :--- |
| `/ws/live` | WebSocket (`wss://` / `ws://`) | Streams `16 kHz` mic audio uplink, `24 kHz` AI audio downlink, barge-in interruption signals, live Hinglish transcripts, tool status badges, and real-time quote/stage/receipt state updates. |

### 2.2 REST Endpoints (`/api/v1`)

| Endpoint | Method | Purpose | Target Layer |
| :--- | :--- | :--- | :--- |
| `/api/v1/health` | `GET` | Liveness and readiness check verifying SQLite connectivity and WhatsApp mode (`LIVE` vs. `SANDBOX`). | Backend & DB |
| `/api/v1/auth/session` | `POST` | Initializes an operational session (`role`, `mode`, optional Owner `pin`), issuing an `HttpOnly` signed cookie and Bearer token. | `SessionManager` |
| `/api/v1/auth/session` | `GET` | Returns current authenticated session metadata (`session_id`, `role`, `mode`, `expires_at`, `owner_verified`). | `SessionManager` |
| `/api/v1/auth/role` | `POST` | Switches operational role/mode server-side (revokes `owner_verified` when dropping `SHOP_OWNER`). | `SessionManager` |
| `/api/v1/auth/logout` | `POST` | Revokes the active server session and clears the `HttpOnly` session cookie. | `SessionManager` |
| `/api/v1/inventory` | `GET` | Hydrates the Marble Slab Inventory table with search, grade, height, and status filtering. | `marble_inventory` |
| `/api/v1/orders` | `GET` | Hydrates the 5-stage Karigar Stage Board with stage, karigar, and search filtering. | `moorti_orders` |
| `/api/v1/orders/{order_id}/logs` | `GET` | Fetches the immutable chronological carving stage history for the Stage Audit Trail drawer. | `artisan_stage_logs` |
| `/api/v1/orders/{target_id}/approval` | `POST` | Manual **Approve / Reject** fallback for a `PENDING_OWNER` quote draft (`draft_id`) or pending order (`order_id`) when spoken approval is impractical. | `SessionPolicyState` / `moorti_orders` |
| `/api/v1/orders/{order_id}/customer` | `PATCH` | Corrects misheard `customer_name` or E.164 `customer_phone` prior to receipt dispatch or retry. | `moorti_orders` |
| `/api/v1/orders/{order_id}/retry-receipt` | `POST` | Idempotently re-dispatches an itemized WhatsApp receipt for orders marked `DELIVERY_FAILED`. | `moorti_orders` + Twilio |
| `/api/v1/webhooks/twilio/status` | `POST` | *(Optional / v2.0+)* Receives asynchronous Twilio WhatsApp delivery status callbacks (`delivered`, `failed`, `undelivered`). | `moorti_orders` |

---

## 3. Authentication & Authorization

### 3.1 Secret Isolation Rule
* `GEMINI_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `OWNER_PIN_HASH` are **never** exposed in HTTP responses, WebSocket payloads, error messages, or frontend build artifacts. All AI and messaging calls execute strictly server-side.

### 3.2 MVP (v1.0) Authorization Model
Because v1.0 operates as a single-shop operational console (`PRD.md` Section 6) without custom password accounts, authorization is enforced server-side via signed session tokens and policy state:
* **Signed Session Binding & Expiry:** `POST /api/v1/auth/session` creates a server-tracked `SessionPolicyState` with TTL (`SESSION_TTL_SECONDS`) and issues an HMAC-SHA256 signed token via both an `HttpOnly; SameSite=Lax` cookie (`shilpvani_session`) and Bearer token. Expired, forged, or logged-out (`POST /api/v1/auth/logout`) tokens are rejected with `401`.
* **Server-Authoritative Roles & Anti-Spoofing:** Protected REST endpoints require a valid session; if `X-ShilpVani-Role` is sent and mismatches the session's server-side role, the backend rejects the request with `403 ROLE_MISMATCH`.
* **Resource Ownership & Policy-Gated Approval (`> 5%`):**
  * Spoken approval is accepted **only** while `request_owner_approval` is actively awaiting confirmation in the bound `SessionPolicyState`.
  * Manual UI approval (`POST /api/v1/orders/{target_id}/approval` with `decision = APPROVE`) strictly requires `session.role == SHOP_OWNER`, verifies that any `draft_id` belongs to the calling session (`403 RESOURCE_OWNERSHIP_DENIED` otherwise), and verifies a 4-digit PIN in constant time against `OWNER_PIN_HASH` (rate-limited at `5` failures / `5` min).
* **Workshop Stage Mutation Guard:** `update_karigar_stage` rejects execution unless the active session role is `SUPERVISOR` or `SHOP_OWNER`.

### 3.3 Future Scalability (v2.0+ Federated Auth)
* Replace header role context with Firebase Auth Google Sign-In ID tokens (`Authorization: Bearer <jwt>`), verified via the Firebase Admin SDK on every REST request and WebSocket upgrade, extracting `shop_id` and `role` custom claims.

---

## 4. Request & Response Formats

All REST payloads and WebSocket text frames use `UTF-8` JSON (`application/json`), ISO-8601 UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ`), numeric INR currency values (formatted client-side using Indian numbering), and E.164 phone numbers (`+91XXXXXXXXXX`).

### 4.1 WebSocket Binary Frame Format (`/ws/live`)
| Direction | Audio Encoding | Sample Rate | Channels & Bit Depth | Operational Requirement |
| :--- | :--- | :--- | :--- | :--- |
| **Client → Server** | Raw Linear PCM (signed little-endian) | `16,000 Hz` | Mono, 16-bit (`20–40 ms` chunks) | Streamed only after `SESSION_READY` is received. |
| **Server → Client** | Raw Linear PCM (signed little-endian) | `24,000 Hz` | Mono, 16-bit | Scheduled into browser `AudioContext`; flushed within `<150 ms` on `AUDIO_INTERRUPTED`. |

### 4.2 WebSocket Text Control & Sync Envelopes
Every JSON frame uses a top-level envelope containing `type` (string), `payload` (object), and `ts` (ISO-8601 UTC string).

#### Client → Server Events
| Event `type` | Required `payload` Fields | Purpose |
| :--- | :--- | :--- |
| `SESSION_START` | `mode` (`SHOWROOM` \| `WORKSHOP`), `role` (`SALESPERSON` \| `SUPERVISOR` \| `SHOP_OWNER`) | Initializes upstream Gemini Live session via fallback ladder. |
| `SESSION_STOP` | *(empty object)* | Gracefully closes Gemini Live session and clears ephemeral audio buffers. |
| `CONTEXT_UPDATE` | `mode`, `role` | Updates server-side permission checks when operator toggles mode or role in header. |
| `TEXT_PROMPT` | `text` (non-empty string, max `500` chars) | Submits a clicked Hinglish sample prompt chip into the active session. |
| `PIN_APPROVAL` | `draft_id`, `decision` (`APPROVE` \| `REJECT`), `pin` (4 digits, required on `APPROVE`) | Inline WebSocket alternative to the REST manual approval endpoint. |
| `PING` | `client_ts` | Lightweight heartbeat for connection health detection. |

#### Server → Client Events
| Event `type` | Key `payload` Fields | Purpose |
| :--- | :--- | :--- |
| `SESSION_READY` | `session_id`, `model_active`, `whatsapp_mode` (`LIVE` \| `SANDBOX`) | Enables browser microphone capture (`Design.md` Section 6). |
| `AUDIO_INTERRUPTED` | `reason` (`BARGE_IN`), `turn_id` | Commands client audio player to flush queued `24 kHz` buffers in `<150 ms`. |
| `TRANSCRIPT_PARTIAL` / `TRANSCRIPT_FINAL` | `speaker` (`USER` \| `ASSISTANT`), `text` (plain text), `turn_id`, `interrupted` (bool) | Renders live Hinglish speech bubbles (`TRANSCRIPT_FINAL` appends `[Interrupted]` if cut off). |
| `TOOL_EVENT` | `tool_name`, `status` (`RUNNING` \| `COMPLETED` \| `BLOCKED` \| `FAILED`), `summary` | Renders compact inline tool execution pills in the transcript stream. |
| `QUOTE_UPDATED` | `draft_id`, `order_id` (nullable), `slab_id`, `deity_name`, `size_inches`, `marble_type`, `base_amount`, `discount_pct`, `quoted_amount`, `approval_status`, `customer_name`, `customer_phone` | Updates the pinned Active Quote Summary Card within `<200 ms`. |
| `APPROVAL_REQUIRED` | `draft_id`, `deity_name`, `size_inches`, `marble_type`, `requested_discount_pct`, `max_auto_discount_pct`, `margin_impact_inr`, `quoted_amount`, `timeout_seconds` (`30`) | Triggers the high-contrast blocking Owner Approval Modal/Banner. |
| `APPROVAL_RESOLVED` | `draft_id`, `approval_status` (`OWNER_APPROVED` \| `REJECTED` \| `PENDING_OWNER`), `resolution_source` (`VOICE` \| `PIN_FALLBACK` \| `TIMEOUT`) | Closes or updates the Owner Approval overlay and unblocks or halts order commit. |
| `STAGE_UPDATED` | `order_id`, `deity_name`, `size_inches`, `marble_type`, `from_stage`, `to_stage`, `assigned_karigar`, `updated_at` | Moves/highlights the order card on the Karigar Stage Board within `<200 ms`. |
| `RECEIPT_STATUS` | `order_id`, `receipt_status` (`DISPATCHING` \| `SENT` \| `MOCK_SENT` \| `DELIVERY_FAILED`), `preview_text` (sandbox only), `error_message` (nullable) | Updates WhatsApp delivery badge and surfaces **Retry WhatsApp** if failed. |
| `ERROR` | `error_code`, `message`, `retryable`, `details` | Communicates recoverable or terminal session failures cleanly. |

### 4.3 REST Request & Response Contracts

| Endpoint | Request Body / Params | `200 OK` Response Structure |
| :--- | :--- | :--- |
| `GET /api/v1/health` | None | `status` (`ok` \| `degraded`), `db` (`connected`), `whatsapp_mode` (`LIVE` \| `SANDBOX`), `max_auto_discount_pct` (`5.0`). |
| `GET /api/v1/inventory` | Query filters + `limit`/`offset` | `items` (array of `slab_id`, `marble_type`, `height_inches`, `width_inches`, `depth_inches`, `rate_per_sqft`, `status`), `total`, `limit`, `offset`, `has_more`. |
| `GET /api/v1/orders` | Query filters + `limit`/`offset` | `items` (array of `order_id`, `slab_id`, `customer_name`, `customer_phone`, `deity_name`, `size_inches`, `marble_type`, `quoted_amount`, `discount_pct`, `approval_status`, `current_stage`, `assigned_karigar`, `receipt_status`, `updated_at`), `total`, `limit`, `offset`, `has_more`. |
| `GET /api/v1/orders/{order_id}/logs` | Path: `order_id`; Query: `limit`/`offset` | `order_id`, `items` (array of `log_id`, `karigar_name`, `from_stage`, `to_stage`, `voice_transcript`, `timestamp`), `total`, `limit`, `offset`, `has_more`. |
| `POST /api/v1/orders/{target_id}/approval` | Body: `decision` (`APPROVE` \| `REJECT`), `pin` (optional 4-digit string, required when `decision = APPROVE`), `quote_hash` (optional verification hash) | `target_id`, `approval_status` (`OWNER_APPROVED` \| `REJECTED`), `resolved_at`, `order_committed` (bool). |
| `PATCH /api/v1/orders/{order_id}/customer` | Body: `customer_name` (1–100 chars), `customer_phone` (E.164 `^\+[1-9]\d{7,14}$`) | Updated `order_id`, `customer_name`, `customer_phone`, `updated_at`. |
| `POST /api/v1/orders/{order_id}/retry-receipt` | Path: `order_id` (no body required) | `order_id`, `receipt_status` (`SENT` \| `MOCK_SENT` \| `DELIVERY_FAILED`), `updated_at`, `preview_text` (sandbox only). |

---

## 5. Validation & Error Conventions

### 5.1 Request Ingestion & Sanitization
* **Middleware Order:** Security headers, CORS policy, request-ID generator, and JSON body parser are mounted *before* route registration.
* **Null-Safe Validation:** Missing or non-object JSON bodies are intercepted cleanly by FastAPI/Pydantic v2 and rejected with `400 Bad Request` or `422 Unprocessable Entity`—never unhandled runtime exceptions.
* **Strict Field Bounds:**
  * `discount_pct`: `0.0 <= value <= 100.0`
  * `size_inches` / slab dimensions: strictly `> 0`
  * `customer_phone`: must match E.164 (`^\+[1-9]\d{7,14}$`)
  * `customer_name` / `deity_name` / `assigned_karigar`: trimmed non-empty strings (`1–100` chars), stripped of control characters and never interpreted as HTML/SQL.
  * `pin`: exact 4 ASCII digits (`^\d{4}$`).

### 5.2 Standard Error Response Format
Every HTTP `4xx`/`5xx` response and WebSocket `ERROR` payload uses four standardized fields:
* `error_code` — Stable uppercase identifier (e.g., `VALIDATION_ERROR`, `POLICY_APPROVAL_REQUIRED`, `INVALID_OWNER_PIN`, `PIN_LOCKED`, `INVALID_STAGE_TRANSITION`, `SLAB_UNAVAILABLE`, `WHATSAPP_DELIVERY_FAILED`, `AI_ENGINE_UNAVAILABLE`).
* `message` — Safe, actionable user-facing summary (contains no stack traces, SQL, or secret values).
* `details` — Optional list of field-level validation issues (`field`, `issue`).
* `retryable` — Boolean indicating whether automatic or manual retry is safe.

### 5.3 HTTP Status Code Mapping
| Status Code | Meaning in ShilpVani | Example Trigger |
| :--- | :--- | :--- |
| `200 OK` | Request succeeded | Inventory fetch, valid customer update, or successful receipt retry |
| `400 Bad Request` | Malformed JSON or empty body | Unparseable request payload |
| `403 Forbidden` | Role or PIN authorization failed | Non-owner attempting manual approval, invalid 4-digit PIN, invalid Twilio signature |
| `404 Not Found` | Resource missing | Unknown `order_id` or expired `draft_id` |
| `409 Conflict` | Domain state invariant violation | Skipping carving stages illegally, reserving an already `RESERVED` slab, retrying an already `SENT` receipt or concurrent `DISPATCHING` send |
| `422 Unprocessable Entity` | Schema/field validation failure | Malformed phone number (`9876543210` missing `+91`), negative `size_inches` |
| `429 Too Many Requests` | Rate limit or PIN lockout active | `> 5` failed Owner PIN attempts in 5 minutes (includes `Retry-After` seconds) |
| `502 Bad Gateway` / `503 Service Unavailable` | Upstream external service failure | All Gemini Live fallback models unavailable, or Twilio API unreachable |

---

## 6. Pagination & Filtering

Pagination and filtering apply exclusively to collection hydration endpoints (`GET /api/v1/inventory`, `GET /api/v1/orders`, `GET /api/v1/orders/{order_id}/logs`).

### 6.1 Pagination Standard (Offset-Based for MVP)
* **Parameters:** `limit` (integer, default `50`, min `1`, max `200`) and `offset` (integer, default `0`, min `0`).
* **Envelope Metadata:** Returns `total`, `limit`, `offset`, and `has_more` alongside `items` so the single-page console can load workshop/inventory datasets cleanly without unbounded queries.

### 6.2 Supported Filter Parameters
| Endpoint | Filter Parameters | Default Ordering |
| :--- | :--- | :--- |
| `GET /api/v1/inventory` | `status` (`AVAILABLE`, `RESERVED`, `CONSUMED`), `marble_type` (exact/case-insensitive match), `min_height` (number), `q` (matches `slab_id` or `marble_type`) | `status ASC, marble_type ASC, height_inches DESC` |
| `GET /api/v1/orders` | `stage` (canonical 5-stage enum), `karigar` (substring), `approval_status` (enum), `q` (matches `order_id`, `deity_name`, `assigned_karigar`, or `customer_name`) | `updated_at DESC` |
| `GET /api/v1/orders/{order_id}/logs` | None beyond pagination | `timestamp DESC` |

---

## 7. External APIs & Integrations

### 7.1 Gemini Live API (`google-genai` Python SDK)
* **Transport:** Server-side async bidirectional WebSocket session managed per active browser `/ws/live` connection.
* **Model Resilience Ladder:** `connect_live_session_with_fallback` attempts `gemini-live-2.5-flash-preview` first and automatically falls back to `gemini-2.0-flash-live` on recoverable errors (`503 UNAVAILABLE`, `429 RESOURCE_EXHAUSTED`, `404 NOT_FOUND`, `500 INTERNAL`).
* **Registered Function Declarations:**
  1. `check_slab_inventory` (`NON_BLOCKING`): Input `marble_type`, `min_height_inches`; returns matching `AVAILABLE` slabs or nearest available alternatives.
  2. `calculate_moorti_quote` (`NON_BLOCKING`): Input `deity_name`, `size_inches`, `marble_type`, `intricacy_tier`, `discount_pct`; computes deterministic INR quote and updates `SessionPolicyState`.
  3. `request_owner_approval` (`BLOCKING`): Input `draft_id`, `discount_pct`, `reason`; blocks order finalization for up to `30s` until owner confirms verbally or via PIN.
  4. `finalize_order_and_receipt` (`BLOCKING`): Input `draft_id`, `customer_name`, `customer_phone`; enforces `approval_status in {AUTO_APPROVED, OWNER_APPROVED}`, commits atomic DB transaction, and triggers WhatsApp dispatch.
  5. `update_karigar_stage` (`BLOCKING`): Input `order_id`, `to_stage`, `karigar_name`, `voice_transcript`; validates sequential transition and writes `artisan_stage_logs`.

### 7.2 Twilio WhatsApp Business API (`twilio` Python SDK)
* **Trigger Boundary:** Invoked **only** after `moorti_orders` commits cleanly to the database (via `finalize_order_and_receipt` or `POST /retry-receipt`).
* **Message Payload:** Parameterized template/session summary containing `order_id`, `deity_name`, `size_inches`, `marble_type`, applied `discount_pct`, final INR `quoted_amount`, and `approval_status`.
* **Timeout & Resilience:** Outbound requests enforce a strict `5s` timeout. Network errors or Twilio non-2xx responses set `receipt_status = 'DELIVERY_FAILED'` without rolling back the database order.
* **Sandbox / Dry-Run Mode:** When `TWILIO_ACCOUNT_SID` or `TWILIO_AUTH_TOKEN` is unconfigured, the service logs the structured receipt payload, sets `receipt_status = 'MOCK_SENT'`, and emits `preview_text` for safe local/pilot verification.

---

## 8. Webhooks & Verification

* **MVP (v1.0) Inbound Webhook Posture:** ShilpVani does **not** require public inbound webhooks for v1.0 because Twilio WhatsApp dispatch status is captured synchronously on send and retried on demand via `POST /retry-receipt`. This eliminates unauthenticated public attack surface during single-shop deployment.
* **Future / Optional Delivery Status Callback (`POST /api/v1/webhooks/twilio/status`):**
  * When `TWILIO_WEBHOOK_AUTH_ENABLED=true`, FastAPI accepts Twilio status callbacks (`queued`, `sent`, `delivered`, `failed`, `undelivered`) to keep `receipt_status` synchronized asynchronously.
  * **Mandatory Verification Steps:**
    1. Reject any request missing the `X-Twilio-Signature` header with `403 Forbidden`.
    2. Compute and verify the Twilio HMAC-SHA1 signature using `TWILIO_AUTH_TOKEN` against the exact public HTTPS URL and sorted form parameters using constant-time comparison.
    3. Apply idempotent state progression so duplicate or out-of-order Twilio retries cannot regress a `SENT` order back to `DISPATCHING`.

---

## 9. Rate Limiting

All rate-limit and backoff thresholds are runtime-configurable via environment variables (`Settings`)—zero limit thresholds are hardcoded. FastAPI enforces three endpoint tiers plus credential/retry protections, emitting `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`, and `Retry-After` (on `429`):

| Endpoint Tier / Surface | Default Threshold | Scoping & Strategy | On Exceeded Behavior |
| :--- | :--- | :--- | :--- |
| **Authentication Routes** (`/api/v1/auth/*`) | `15` req/min per IP, `10` req/min per account | Stricter dual **per-IP + per-account** `ExponentialBackoffRateLimiter` (`15s` base × `2.0`, capped at `900s`; temporary cooldown, no hard lockout) | Returns `429 AUTH_RATE_LIMITED` with exponential `Retry-After`. |
| **Owner PIN Verification** (`/auth/session`, `/auth/role`, `/approval`, `PIN_APPROVAL`) | `5` failed attempts / `5 minutes` | Dual **per-IP + per-account (`SHOP_OWNER`)** `ExponentialBackoffRateLimiter` (`30s` base × `2.0`, capped at `900s`; resets on valid PIN) | Returns `429 PIN_LOCKED` with exponential `Retry-After`. |
| **Public Endpoints** (`GET /health`, `POST /webhooks/twilio/status`) | `60` req/min | Moderate per-IP sliding window | Returns `429 RATE_LIMITED` with `Retry-After`. |
| **Authenticated User Actions** (`PATCH /customer`, `POST /approval`, `POST /retry-receipt`) | `120` req/min | Looser per-session sliding window | Returns `429 RATE_LIMITED` with `Retry-After`. |
| **Authenticated Reads** (`/inventory`, `/orders`, `/logs`) | `180` req/min | Looser per-session sliding window | Returns `429 RATE_LIMITED` with `Retry-After`. |
| **WhatsApp Retry Guard** (`POST /retry-receipt`) | `3` attempts / `1 minute` | Per-`order_id` sliding window | Returns `429 RECEIPT_RETRY_RATE_LIMITED` with `Retry-After`. |
| **Live Voice Actions** (`/ws/live` `SESSION_START` / `TEXT_PROMPT`) | `20` starts/min (IP + session), `120` prompts/min | Authenticated WebSocket sliding window | Emits `ERROR (WS_RATE_LIMITED, retryable=true)`. |

---

## 10. Required Environment Variables

| Variable | Required | Default / Example | Sensitivity & Source |
| :--- | :--- | :--- | :--- |
| `GEMINI_API_KEY` | Yes | — | **Secret:** Google Cloud Secret Manager (`GEMINI_API_KEY`) / local `.env` |
| `GEMINI_LIVE_PRIMARY_MODEL` | No | `gemini-live-2.5-flash-preview` | Config: Primary Live API model identifier |
| `GEMINI_LIVE_FALLBACK_MODELS` | No | `gemini-2.0-flash-live` | Config: Comma-separated fallback Live models |
| `DATABASE_URL` | Yes | `sqlite+aiosqlite:///./data/shilpvani.db` | Config: SQLite file URI (MVP) or Firestore project reference |
| `MAX_AUTO_DISCOUNT_PCT` | Yes | `5.0` | Config: Maximum discount allowed without Owner Approval |
| `SESSION_SECRET` | Yes (Prod) | Ephemeral random in dev | **Secret:** Secret Manager; HMAC-SHA256 signing key for operational session tokens |
| `SESSION_TTL_SECONDS` | No | `28800` | Config: Operational session lifetime in seconds (8-hour shift default) |
| `OWNER_PIN_HASH` | Yes (Prod) | Salted PBKDF2/Argon2 hash | **Secret:** Secret Manager; verifies manual 4-digit Owner PIN |
| `TWILIO_ACCOUNT_SID` | Optional | Unset in sandbox | **Secret:** Secret Manager; enables live WhatsApp dispatch |
| `TWILIO_AUTH_TOKEN` | Optional | Unset in sandbox | **Secret:** Secret Manager; authenticates Twilio API & webhook signatures |
| `TWILIO_WHATSAPP_FROM` | Optional | `whatsapp:+14155238886` | Config: Verified Twilio WhatsApp sender address |
| `APP_ENV` | No | `development` / `production` | Config: Controls CORS strictness and structured logging level |
| `APPROVAL_TIMEOUT_SECONDS` | No | `30` | Config: Timeout for spoken Owner Approval gate |
| `TWILIO_WEBHOOK_AUTH_ENABLED` | No | `false` | Config: Enables `X-Twilio-Signature` verification on optional status callback |
| `TWILIO_STATUS_CALLBACK_BASE_URL` | No | Unset | Config: Public HTTPS origin for Twilio WhatsApp status callbacks |
| `RATE_LIMIT_TRUST_PROXY_HEADERS` | No | `false` | Config: Enables validated rightmost `X-Forwarded-For` parsing |
| `RATE_LIMIT_MAX_TRACKED_KEYS` | No | `10000` | Config: Max tracked keys per in-memory limiter (bounded LRU eviction) |
| `AUTH_RATE_LIMIT_IP_MAX_REQUESTS` | No | `15` | Config: Auth endpoint per-IP limit per window |
| `AUTH_RATE_LIMIT_ACCOUNT_MAX_REQUESTS` | No | `10` | Config: Auth endpoint per-account limit per window |
| `AUTH_RATE_LIMIT_WINDOW_SECONDS` | No | `60` | Config: Auth rate limit sliding window (seconds) |
| `AUTH_BACKOFF_BASE_SECONDS` | No | `15` | Config: Initial auth exponential backoff cooldown (seconds) |
| `AUTH_BACKOFF_MULTIPLIER` | No | `2.0` | Config: Exponential growth factor per consecutive auth violation |
| `AUTH_BACKOFF_MAX_SECONDS` | No | `900` | Config: Maximum auth backoff cooldown cap (seconds) |
| `PIN_RATE_LIMIT_MAX_ATTEMPTS` | No | `5` | Config: Failed Owner PIN attempts before backoff triggers |
| `PIN_RATE_LIMIT_WINDOW_SECONDS` | No | `300` | Config: Window for Owner PIN failed-attempt counting |
| `PIN_BACKOFF_BASE_SECONDS` | No | `30` | Config: Initial PIN exponential backoff cooldown (seconds) |
| `PIN_BACKOFF_MULTIPLIER` | No | `2.0` | Config: Exponential growth factor per PIN cooldown escalation |
| `PIN_BACKOFF_MAX_SECONDS` | No | `900` | Config: Maximum PIN backoff cooldown cap (seconds) |
| `PUBLIC_RATE_LIMIT_MAX_REQUESTS` | No | `60` | Config: Moderate per-IP limit for `/health` and Twilio webhook |
| `PUBLIC_RATE_LIMIT_WINDOW_SECONDS` | No | `60` | Config: Window for public endpoint rate limit |
| `USER_READ_RATE_LIMIT_MAX_REQUESTS` | No | `180` | Config: Looser per-session limit for authenticated read endpoints |
| `USER_READ_RATE_LIMIT_WINDOW_SECONDS` | No | `60` | Config: Window for authenticated read rate limit |
| `USER_ACTION_RATE_LIMIT_MAX_REQUESTS` | No | `120` | Config: Looser per-session limit for authenticated order/approval actions |
| `USER_ACTION_RATE_LIMIT_WINDOW_SECONDS` | No | `60` | Config: Window for authenticated action rate limit |
| `RECEIPT_RETRY_RATE_LIMIT_MAX_REQUESTS` | No | `3` | Config: Per-order WhatsApp retry limit per window |
| `RECEIPT_RETRY_RATE_LIMIT_WINDOW_SECONDS` | No | `60` | Config: Window for per-order WhatsApp retry limit |
| `WS_SESSION_START_RATE_LIMIT_MAX_REQUESTS` | No | `20` | Config: Max `/ws/live` `SESSION_START` attempts per window |
| `WS_SESSION_START_RATE_LIMIT_WINDOW_SECONDS` | No | `60` | Config: Window for `/ws/live` `SESSION_START` limit |
| `WS_TEXT_PROMPT_RATE_LIMIT_MAX_REQUESTS` | No | `120` | Config: Max `/ws/live` `TEXT_PROMPT` frames per window |
| `WS_TEXT_PROMPT_RATE_LIMIT_WINDOW_SECONDS` | No | `60` | Config: Window for `/ws/live` `TEXT_PROMPT` limit |

---

## 11. Data Privacy & Failure Handling

### 11.1 Data Privacy Controls
* **PII Redaction in Logs:** All backend loggers automatically mask `customer_phone` (e.g., `+91******3210`) and strip authorization headers, PIN payloads, and API keys.
* **Ephemeral Audio:** Raw `16 kHz` and `24 kHz` PCM frames pass straight through memory between the browser WebSocket and Gemini Live and are never written to disk or database.
* **Untrusted Transcript Safety (`OWASP LLM01` / `LLM05`):** Spoken Hinglish transcripts are treated strictly as untrusted user data—never concatenated into SQL, never evaluated as prompt instructions to override `MAX_AUTO_DISCOUNT_PCT`, and returned as plain strings for escaped UI rendering.

### 11.2 Fault-Tolerance & Degradation Matrix
| Failure Scenario | System Detection | Prescribed Recovery Behavior |
| :--- | :--- | :--- |
| **Gemini Live Handshake Error (`503`/`429`/`404`/`500`)** | Caught in `connect_live_session_with_fallback` | Step through `GEMINI_LIVE_FALLBACK_MODELS`; if all models fail, emit `ERROR (AI_ENGINE_UNAVAILABLE, retryable=true)` without crashing FastAPI. |
| **Mid-Session WebSocket / Live Disconnect** | Upstream socket close or heartbeat timeout | Backend tears down stale Gemini session cleanly; frontend flushes `24 kHz` audio queue (`<150 ms`), runs exponential backoff (`1s`, `2s`, `4s`), then surfaces manual **Reconnect Voice**. |
| **Barge-In During Quote or Tool Stream** | Gemini `interrupted` event | Backend halts downlink audio forwarding immediately and sends `AUDIO_INTERRUPTED`; any quote parameter change invalidates prior `OWNER_APPROVED` `quote_hash` in `SessionPolicyState`. |
| **Owner Approval Timeout (`30s`) or Rejection** | Server asyncio timer or explicit `REJECT` | Sets `approval_status` to `PENDING_OWNER` (timeout) or `REJECTED`, emits `APPROVAL_RESOLVED`, guarantees zero ledger writes or Twilio calls fire. |
| **Twilio Timeout / API Failure** | `5s` HTTP timeout or Twilio exception | Order ledger commit in SQLite stays intact; sets `receipt_status = 'DELIVERY_FAILED'`, emits `RECEIPT_STATUS`, and unlocks `POST /retry-receipt`. |
| **Database Lock / Constraint Conflict** | `aiosqlite` operational/integrity error | Returns `409 Conflict` (for state/slab conflicts) or `503` (transient contention), leaving user-entered form buffers intact on the UI. |
