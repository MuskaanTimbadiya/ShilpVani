# Implementation Plan (`IMPLEMENTATION_PLAN.md`): ShilpVani

**Sources of Truth:** `docs/PRD.md`, `docs/Design.md`, `ARCHITECTURE.md`, `docs/DATABASE.md`, `docs/API.md`, `docs/AGENTS.md`  
**Delivery Strategy:** 8 incremental phases building from core infrastructure, persistence, and deterministic policy services upward to live Gemini bidirectional audio, the Obsidian Workshop Console UI, and Cloud Run container packaging.

### Security & Threat Alignment Summary (Across Phases)
| Threat Zone | Primary Risk | Planned Phase & Countermeasure |
| :--- | :--- | :--- |
| **Input Surfaces** | Malformed payloads, invalid phone numbers, XSS in speech/names | **Phases 1, 4, 6:** Pydantic v2 strict bounds + E.164 regex (`^\+[1-9]\d{7,14}$`); escaped plain-text rendering in React. |
| **Planning & Reasoning** | Hinglish prompt injection bypassing the `5%` discount limit | **Phases 3, 5:** `PolicyService` validates `discount_pct > 5.0` deterministically in Python; system prompt forbids unapproved commitments. |
| **Tool Execution** | Unapproved ledger commits or unauthorized stage jumps | **Phases 3, 4, 5:** `finalize_order_and_receipt` checks server `SessionPolicyState.approval_status`; `SHOP_OWNER` + `OWNER_PIN_HASH` rate limit; role checks on `update_karigar_stage`. |
| **Memory & State** | Stale approval surviving a barge-in quote change | **Phases 3, 5:** `quote_hash` binds approval to exact `(deity, size, marble, discount)` per WebSocket session; any edit resets prior approval. |
| **Inter-System Communication** | Secret exposure or Twilio outages losing orders | **Phases 1, 3, 5:** Server-only Secret Manager / `.env` loading; atomic DB commit *before* `5s`-timeout Twilio dispatch with `DELIVERY_FAILED` recovery. |

---

## Phase 1: Project Scaffolding, Configuration & Unified Server Entrypoint

* **Goal:** Establish the monorepo structure, pinned dependencies, environment config validation, middleware ordering, and baseline health check so backend and frontend toolchains run reliably from day one.
* **Features / Tasks:**
  1. Initialize `backend/` with minimal pinned dependencies (`fastapi`, `uvicorn`, `google-genai`, `aiosqlite`, `pydantic`, `twilio`, `pytest`, `httpx`).
  2. Implement `config.py` with typed environment loading (`GEMINI_API_KEY`, `DATABASE_URL`, `MAX_AUTO_DISCOUNT_PCT=5.0`, `OWNER_PIN_HASH`, `APPROVAL_TIMEOUT_SECONDS=30`, optional Twilio vars, `APP_ENV`).
  3. Build `main.py` registering security headers, CORS policy, request-ID middleware, JSON body parsing, and standardized error exception handlers *before* route mounting, plus static asset serving hook for `frontend/dist`.
  4. Implement `GET /api/v1/health` returning readiness, DB status placeholder, `whatsapp_mode` (`LIVE` vs. `SANDBOX`), and `max_auto_discount_pct`.
  5. Initialize `frontend/` (React 18+, TypeScript `strict: true`, Vite, Tailwind CSS) and create `.env.example` without secrets.
* **Files / Modules Likely Affected:** `backend/pyproject.toml` (or `requirements.txt`), `backend/app/main.py`, `backend/app/config.py`, `backend/app/api/routes_health.py`, `frontend/package.json`, `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/tailwind.config.ts`, `.env.example`.
* **Dependencies / Prerequisites:** None (foundational phase).
* **Database / API Changes:** Adds `GET /api/v1/health` and canonical `{ error_code, message, details, retryable }` error envelope.
* **Tests Required:** `pytest` suite verifying default settings loading, `400`/`422` standardized error responses on malformed/null JSON bodies, and `GET /api/v1/health` `200 OK`.
* **Completion Criteria:** Backend boots via `uvicorn`, `/api/v1/health` passes tests, and `frontend/` passes `tsc --noEmit` and Vite build cleanly.

---

## Phase 2: Database Schema, Migrations & Idempotent Seed Loader

* **Goal:** Implement the SQLite (`aiosqlite`) persistence layer enforcing `DATABASE.md` schema, constraints, indexes, atomic transactions, and initial workshop seed data.
* **Features / Tasks:**
  1. Define Pydantic domain contracts and canonical enums in `domain/models.py` (`SlabStatus`, `ApprovalStatus`, `CarvingStage`, `ReceiptStatus`, `UserRole`).
  2. Define abstract repository protocols (`InventoryRepo`, `OrderRepo`, `StageLogRepo`) in `repositories/base.py`.
  3. Implement `SQLiteRepository` (`repositories/sqlite_repo.py`) configuring startup pragmas (`journal_mode=WAL`, `foreign_keys=ON`, `synchronous=NORMAL`, `busy_timeout=5000`).
  4. Implement `PRAGMA user_version` forward migration runner creating `marble_inventory`, `moorti_orders` (including policy `CHECK` constraint `(discount_pct <= 5.0) OR (approval_status != 'AUTO_APPROVED')`), `artisan_stage_logs`, foreign keys (`ON DELETE RESTRICT`), and the 4 real-query indexes (`idx_inventory_avail_grade_height`, `idx_orders_stage_updated`, `idx_orders_karigar_deity`, `idx_stage_logs_order_ts`).
  5. Implement `None`/`undefined` payload sanitizer and atomic transaction methods (`commit_order_and_reserve_slab`, `update_order_stage_with_log`).
  6. Implement idempotent seed loader (executes only when `marble_inventory` count is `0`) with realistic `Makrana Albeta`, `Makrana Dungri`, `Vietnam White` slabs and sample `moorti_orders` + `artisan_stage_logs` across all 5 carving stages.
  7. Wire repository initialization/teardown into FastAPI `lifespan` and connect `/api/v1/health` to a live DB probe.
* **Files / Modules Likely Affected:** `backend/app/domain/models.py`, `backend/app/repositories/base.py`, `backend/app/repositories/sqlite_repo.py`, `backend/app/main.py`, `backend/app/api/routes_health.py`.
* **Dependencies / Prerequisites:** Phase 1 (`config.py`, `main.py`).
* **Database / API Changes:** Creates all 3 SQLite tables and 4 indexes; `/api/v1/health` reports real `db: connected` status.
* **Tests Required:** `pytest` integration tests against temporary SQLite databases verifying `CHECK` constraints, `ON DELETE RESTRICT`, atomic rollback if slab is not `AVAILABLE`, append-only `artisan_stage_logs`, and idempotent seeding on repeated startup.
* **Completion Criteria:** Application starts with seeded inventory and orders, `/api/v1/health` confirms DB health, and all repository tests pass.

---

## Phase 3: Deterministic Domain Services & External Messaging Adapter

* **Goal:** Build pure, deterministic business logic for quoting, `5%` policy gating, 5-stage transitions, and resilient WhatsApp delivery decoupled from AI transport.
* **Features / Tasks:**
  1. Implement `domain/quoting.py` (`QuotingService`): deterministic INR calculation (`base_slab_rate * surface_area_factor * intricacy_multiplier * (1 - discount_pct / 100)`), base vs. final rupee margin calculation, and `quote_hash` computation.
  2. Implement `domain/policy.py` and `services/session_manager.py`: `SessionPolicyState` tracking draft quotes, `MAX_AUTO_DISCOUNT_PCT` (`5.0%`) enforcement, automatic approval invalidation when `quote_hash` changes, 30s approval timer tracking, constant-time `OWNER_PIN_HASH` verification, and sliding-window PIN rate limiter (`5` failures / `5` min).
  3. Implement `domain/stages.py` (`WorkshopStageService`): sequential transition validation (`BLOCK_CUTTING` → `ROUGH_CARVING` → `FINE_DETAILING` → `POLISHING` → `DISPATCH_READY`) and `SUPERVISOR`/`SHOP_OWNER` role authorization.
  4. Implement `services/whatsapp.py` (`WhatsAppService`): Twilio WhatsApp Business API sender with `5s` timeout, structured receipt formatting, automatic dry-run `MOCK_SENT` fallback when credentials are omitted, and PII log masking (`+91******3210`).
* **Files / Modules Likely Affected:** `backend/app/domain/quoting.py`, `backend/app/domain/policy.py`, `backend/app/domain/stages.py`, `backend/app/services/session_manager.py`, `backend/app/services/whatsapp.py`.
* **Dependencies / Prerequisites:** Phase 2 (`domain/models.py`, `repositories/base.py`).
* **Database / API Changes:** None externally; provides tested service methods for Phases 4 and 5.
* **Tests Required:** `pytest` unit tests covering INR rounding, `<= 5%` auto-approval vs. `> 5%` block, `quote_hash` reset on parameter change, PIN verification + `429` lockout after 5 failures, invalid stage transition rejection, and Twilio live/timeout/mock-fallback paths.
* **Completion Criteria:** All domain, policy, and messaging unit tests pass offline with zero external API calls.

---

## Phase 4: REST Hydration & Manual Fallback API Endpoints

* **Goal:** Implement the `/api/v1/*` REST routes for initial console hydration, Stage Audit Trail lookup, and manual recovery workflows.
* **Features / Tasks:**
  1. Implement `routes_inventory.py`: `GET /api/v1/inventory` supporting `status`, `marble_type`, `min_height`, `q`, `limit` (default `50`, max `200`), and `offset` pagination.
  2. Implement `routes_orders.py`:
     * `GET /api/v1/orders` with `stage`, `karigar`, `approval_status`, `q`, `limit`, `offset` (`updated_at DESC`).
     * `GET /api/v1/orders/{order_id}/logs` returning paginated `artisan_stage_logs` (`timestamp DESC`).
     * `POST /api/v1/orders/{target_id}/approval` supporting both active `draft_id` and persisted `order_id`, enforcing `X-ShilpVani-Role: SHOP_OWNER` and verified 4-digit PIN for `APPROVE`.
     * `PATCH /api/v1/orders/{order_id}/customer` enforcing E.164 phone validation and plain-text sanitization.
     * `POST /api/v1/orders/{order_id}/retry-receipt` enforcing single-flight `DISPATCHING` lock, `3/min` rate limit, and `approval_status` verification before Twilio retry.
  3. Register routers in `main.py`.
* **Files / Modules Likely Affected:** `backend/app/api/routes_inventory.py`, `backend/app/api/routes_orders.py`, `backend/app/main.py`.
* **Dependencies / Prerequisites:** Phases 2 and 3.
* **Database / API Changes:** Activates all operational REST endpoints defined in `docs/API.md` Section 2.2.
* **Tests Required:** `pytest` + `httpx` ASGI tests verifying query filters, pagination metadata (`total`, `has_more`), `403` on missing `SHOP_OWNER` role or wrong PIN, `429` on PIN lockout, `422` on non-E.164 phone, `409` on concurrent/already-sent retry, and successful `DELIVERY_FAILED` recovery.
* **Completion Criteria:** Every REST endpoint conforms to `docs/API.md` status codes and passes automated integration tests.

---

## Phase 5: Gemini Live AI Integration & Bidirectional `/ws/live` Relay

* **Goal:** Implement the server-side Gemini Live bidirectional audio proxy, fallback ladder, Hinglish system instructions, and the 5 voice tool handlers.
* **Features / Tasks:**
  1. Implement `ai/gemini_client.py` with `connect_live_session_with_fallback` (`gemini-live-2.5-flash-preview` → `gemini-2.0-flash-live`) handling `503`, `429`, `404`, and `500` startup errors.
  2. Author `ai/system_prompt.py` encoding Hinglish trade vocabulary (*Makrana Albeta, Dungri, Vietnam White, moorti, karigar, khata*), concise turn guidance (`<900 ms` latency), and policy instructions preventing verbal commitment above `5%` without `request_owner_approval`.
  3. Define `ai/tool_declarations.py` and implement `ai/tool_router.py` for:
     * `check_slab_inventory` (`NON_BLOCKING`, returns exact matches + nearest height/grade alternatives)
     * `calculate_moorti_quote` (`NON_BLOCKING`, invokes `QuotingService`, emits `QUOTE_UPDATED`)
     * `request_owner_approval` (`BLOCKING`, emits `APPROVAL_REQUIRED` with `30s` countdown, awaits voice or PIN resolution)
     * `finalize_order_and_receipt` (`BLOCKING`, enforces server `approval_status`, runs atomic DB commit, invokes `WhatsAppService`, emits `QUOTE_UPDATED`, `STAGE_UPDATED`, `RECEIPT_STATUS`)
     * `update_karigar_stage` (`BLOCKING`, enforces role context & stage machine, commits order + log, emits `STAGE_UPDATED`)
  4. Implement `api/ws_live.py` (`/ws/live`): concurrent uplink (`16 kHz` PCM binary + `SESSION_START`, `SESSION_STOP`, `CONTEXT_UPDATE`, `TEXT_PROMPT`, `PIN_APPROVAL`, `PING`) and downlink (`24 kHz` PCM binary + `SESSION_READY`, `AUDIO_INTERRUPTED` on Gemini `interrupted`, `TRANSCRIPT_*`, `TOOL_EVENT`, `ERROR`), plus `10/min` handshake rate limiting and clean session teardown.
* **Files / Modules Likely Affected:** `backend/app/ai/gemini_client.py`, `backend/app/ai/system_prompt.py`, `backend/app/ai/tool_declarations.py`, `backend/app/ai/tool_router.py`, `backend/app/api/ws_live.py`, `backend/app/main.py`.
* **Dependencies / Prerequisites:** Phases 2, 3, and 4.
* **Database / API Changes:** Activates `/ws/live` multiplexed WebSocket protocol and server-side Gemini Live tool callbacks.
* **Tests Required:** `pytest` ASGI WebSocket tests with mocked `google-genai` Live streams verifying model fallback on `503`/`429`, `AUDIO_INTERRUPTED` emission on `interrupted`, `BLOCKING` gate blocking `finalize_order_and_receipt` on `10%` discount until approval, `30s` timeout behavior, and `update_karigar_stage` DB audit persistence.
* **Completion Criteria:** Full voice-tool lifecycle and barge-in interruption signaling pass automated WebSocket integration tests.

---

## Phase 6: Frontend Design System, State Store & Operational Board UI

* **Goal:** Build the `Obsidian Workshop Console` shell, `Design.md` tokens, REST hydration, Active Quote Card, Karigar Stage Board, Slab Inventory Table, and Stage Audit Drawer.
* **Features / Tasks:**
  1. Author `src/styles/tokens.css` implementing all exact `Design.md` surface, border, text, accent, radius, spacing, and typography tokens (`Inter` + `Noto Sans Devanagari`, `JetBrains Mono` `tabular-nums`, `prefers-reduced-motion`).
  2. Define `src/types/contracts.ts`, `src/services/apiClient.ts`, and `src/state/consoleStore.tsx` reducer synchronized to backend state contracts.
  3. Build `StatusBadge.tsx` (non-color redundancy with icons/labels), `HeaderBar.tsx` (`64px` fixed header, `SANDBOX` indicator, Showroom/Workshop mode toggle, Role Context selector), and `ActiveQuoteCard.tsx` (pinned left-panel summary, Indian Rupee formatting, inline customer name/E.164 correction form, `DELIVERY_FAILED` + **Retry WhatsApp** button).
  4. Build `KarigarStageBoard.tsx` (5 fixed-width columns `BLOCK_CUTTING` → `DISPATCH_READY`, `No idols in this stage` empty placeholder, tablet snap-scroll / mobile stage accordions), `SlabInventoryTable.tsx` (`CONSUMED` row dimming, search + grade/status filter chips, zero-match fallback display), and `StageAuditDrawer.tsx` (`artisan_stage_logs` viewer).
* **Files / Modules Likely Affected:** `frontend/src/styles/tokens.css`, `frontend/src/types/contracts.ts`, `frontend/src/services/apiClient.ts`, `frontend/src/state/consoleStore.tsx`, `frontend/src/App.tsx`, `frontend/src/components/HeaderBar.tsx`, `frontend/src/components/StatusBadge.tsx`, `frontend/src/components/ActiveQuoteCard.tsx`, `frontend/src/components/KarigarStageBoard.tsx`, `frontend/src/components/SlabInventoryTable.tsx`, `frontend/src/components/StageAuditDrawer.tsx`.
* **Dependencies / Prerequisites:** Phase 4 (REST hydration & fallback endpoints).
* **Database / API Changes:** Consumes `/api/v1/health`, `/inventory`, `/orders`, `/orders/{id}/logs`, `PATCH /customer`, `POST /retry-receipt`.
* **Tests Required:** `Vitest` + React Testing Library tests covering initial hydration, skeleton loading states, empty column stability, Indian currency formatting, E.164 form validation without clearing inputs on error, and plain-text escaping.
* **Completion Criteria:** Single-page `100dvh` console renders accurately across desktop (`>=1280px`), tablet (`1024px–1279px`), and mobile (`<1024px`) breakpoints using live backend data.

---

## Phase 7: Frontend Audio Pipeline, Live Transcript & Owner Approval Overlay

* **Goal:** Integrate browser Web Audio (`16 kHz` capture / `24 kHz` playback), `<150 ms` barge-in buffer flushing, WebSocket reconnection, live Hinglish transcript stream, and blocking Owner Approval UI.
* **Features / Tasks:**
  1. Implement `public/audio-worklet-processor.js` and `src/audio/micCapture.ts` (`16 kHz` mono PCM capture, real-time RMS meter values, `NotAllowedError` permission recovery state).
  2. Implement `src/audio/pcmPlayer.ts` (`24 kHz` PCM buffer scheduling + immediate `<150 ms` cancel/reset on `AUDIO_INTERRUPTED`).
  3. Implement `src/services/wsClient.ts` connecting to `/ws/live`, managing binary/JSON framing, and running 3-attempt exponential backoff (`1s`, `2s`, `4s`) with persistent reconnect banner and manual **Reconnect Voice** control.
  4. Build `VoiceVisualizer.tsx` (Start/Stop button disabled until `SESSION_READY`, dual-color RMS waveform), `TranscriptStream.tsx` (empty state with 3 clickable Hinglish sample prompt chips, `[Interrupted]` tag, `aria-live="polite"`, jump-to-latest pill), and `ToolExecutionPill.tsx` (`RUNNING`/`COMPLETED`/`BLOCKED`/`FAILED`).
  5. Build `OwnerApprovalModal.tsx` (`role="alertdialog"`, `aria-live="assertive"`, focus trap, 30s countdown, live listening bar, optional 4-digit masked PIN fallback, separated `>= 44×44px` Approve/Reject buttons, `Esc` blocked from auto-approving).
  6. Wire `600 ms` border-highlight sync flashes on `QUOTE_UPDATED`, `STAGE_UPDATED`, and `RECEIPT_STATUS` (honoring `prefers-reduced-motion`).
* **Files / Modules Likely Affected:** `frontend/public/audio-worklet-processor.js`, `frontend/src/audio/micCapture.ts`, `frontend/src/audio/pcmPlayer.ts`, `frontend/src/services/wsClient.ts`, `frontend/src/components/VoiceVisualizer.tsx`, `frontend/src/components/TranscriptStream.tsx`, `frontend/src/components/ToolExecutionPill.tsx`, `frontend/src/components/OwnerApprovalModal.tsx`, `frontend/src/state/consoleStore.tsx`, `frontend/src/App.tsx`.
* **Dependencies / Prerequisites:** Phases 5 and 6.
* **Database / API Changes:** Consumes full `/ws/live` protocol and `POST /api/v1/orders/{target_id}/approval`.
* **Tests Required:** `Vitest` tests verifying `pcmPlayer` cancels active buffer sources on `AUDIO_INTERRUPTED`, `wsClient` 3-retry backoff + manual reconnect state, `NotAllowedError` fallback banner, sample prompt clicks, and Owner Approval modal focus trap + invalid PIN error handling.
* **Completion Criteria:** Live audio streaming, barge-in cutoff, real-time transcript/tool pills, Owner approval modal, and live board/quote updates operate end-to-end in `<200 ms` UI sync.

---

## Phase 8: End-to-End Verification, Containerization & Cloud Run Deployment

* **Goal:** Verify all PRD success criteria end-to-end, package the single multi-stage Docker container, and finalize production Cloud Run & Secret Manager documentation.
* **Features / Tasks:**
  1. Write Playwright E2E tests covering:
     * **Journey A:** 24" inquiry → mid-sentence 30" + `10%` discount barge-in → Owner Approval modal (`30s` timeout + PIN fallback) → atomic order commit → WhatsApp sandbox receipt + `DELIVERY_FAILED` → **Retry WhatsApp** recovery.
     * **Journey B:** 3 consecutive karigar stage lookups and updates (`FINE_DETAILING` → `POLISHING` → `DISPATCH_READY`) + Stage Audit Drawer inspection.
     * **Accessibility & Edge States:** Keyboard `Tab` navigation, `Esc` closing Audit Drawer while blocked on `OwnerApprovalModal`, empty/disconnected states.
  2. Create root `Dockerfile` (Stage 1 `node:20-alpine` building `frontend/dist`; Stage 2 `python:3.11-slim` non-root user running `uvicorn` on `$PORT` `8080`).
  3. Update `README.md` with Google Cloud API enablement, Secret Manager creation & `roles/secretmanager.secretAccessor` IAM bindings, Cloud Run deployment (`--session-affinity`, `--timeout=3600`, `--max-instances=1` for MVP SQLite + backup guidance), and campaign verification label (`dev-tutorial=cloud-run-ai-challenge`).
* **Files / Modules Likely Affected:** `Dockerfile`, `frontend/e2e/*`, `README.md`.
* **Dependencies / Prerequisites:** Phases 1–7 complete.
* **Database / API Changes:** None; validates unified production container serving static UI + FastAPI + SQLite WAL.
* **Tests Required:** Full `pytest` suite, `Vitest` suite, Playwright E2E suite, and Docker container smoke test (`GET /api/v1/health`, `/ws/live` handshake, and UI bundle load).
* **Completion Criteria:** All automated test suites pass without skipped assertions, Docker image builds and runs cleanly as non-root, and all PRD Section 10.3 success criteria are verified.

---

## Recommended First Task

Start with **Phase 1, Tasks 1–4**: Initialize `backend/` (`pyproject.toml`/`requirements.txt`, `backend/app/config.py`, `.env.example`), build `backend/app/main.py` with top-level middleware ordering and canonical error handling, expose `GET /api/v1/health`, and verify with a `pytest` smoke test before writing database or UI code.
