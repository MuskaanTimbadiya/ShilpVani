# Coding Agent Rules & Engineering Standards (`AGENTS.md`): ShilpVani

**Version:** 1.0  
**Target Repository:** ShilpVani — Real-Time Voice-First AI Co-Pilot for Marble Moorti Showrooms & Workshops

---

## 1. Sources of Truth & Pre-Change Inspection

Before modifying any file, creating a module, or proposing an implementation:

1. **Read Project Specifications First:** Consult `docs/PRD.md`, `docs/TechStack.md`, `docs/Design.md`, `ARCHITECTURE.md`, `docs/DATABASE.md`, and `docs/API.md` before writing code. Any behavior, enum, schema column, API route, or UI token must match these documents.
2. **Inspect Existing Code Before Editing:** Locate and read the target files, callers, tests, and shared helpers first. Never assume symbol names, file paths, or function signatures from memory.
3. **Respect MVP Scope Boundaries (`v1.0` vs. `v2.0+`):**
   * Build strictly for MVP `v1.0` unless explicitly instructed otherwise: single-container FastAPI + React modular monolith, SQLite (`aiosqlite` in `WAL` mode), server-side `SessionPolicyState`, role toggle + 4-digit Owner PIN fallback, and Twilio WhatsApp with dry-run sandbox fallback.
   * **Do not** prematurely introduce microservices, Redis, Kafka, Alembic, Firebase Auth, or multi-warehouse ERP abstractions reserved for `v2.0+`.

---

## 2. Code Quality & Naming Conventions

1. **Small, Single-Purpose Units:** Keep functions focused with shallow nesting and early returns. Never duplicate pricing math, policy checks, validation rules, or UI formatting across files—extract a shared helper in the appropriate layer.
2. **Preserve Existing Documentation:** Keep existing comments and docstrings unrelated to your changes intact. Add concise docstrings to every new class, service, and public function, commenting on *why* non-obvious invariants exist rather than narrating obvious lines.
3. **Naming Conventions:**
   * **Python (`backend/`):** `snake_case` for modules, functions, variables, and database columns (`slab_id`, `discount_pct`); `PascalCase` for Pydantic models, services, and repositories; `UPPER_SNAKE_CASE` for constants and canonical enums (`BLOCK_CUTTING`, `AUTO_APPROVED`, `DELIVERY_FAILED`).
   * **TypeScript / React (`frontend/`):** `PascalCase` for component files and types (`ActiveQuoteCard.tsx`, `KarigarStageBoard.tsx`); `camelCase` for hooks, audio utilities, and services (`micCapture.ts`, `pcmPlayer.ts`, `wsClient.ts`); `kebab-case` for CSS design tokens (`surface-canvas`, `voice-live`).
   * **Domain Terms:** Use canonical domain spellings consistently (`Makrana Albeta`, `Makrana Dungri`, `Vietnam White`, `karigar`, `moorti`, `slab_id`, `order_id`).

---

## 3. Project & Folder Structure

Maintain the monorepo separation defined in `ARCHITECTURE.md` Section 4:

* **`backend/app/`**
  * `main.py` — FastAPI factory, middleware registration, static frontend serving, `lifespan` startup/shutdown
  * `config.py` — Typed environment configuration
  * `api/` — `ws_live.py`, `routes_inventory.py`, `routes_orders.py`, `routes_health.py` (transport only; zero raw SQL or business math)
  * `ai/` — `gemini_client.py`, `system_prompt.py`, `tool_declarations.py`, `tool_router.py`
  * `domain/` — `models.py`, `quoting.py`, `policy.py`, `stages.py` (pure deterministic business rules)
  * `repositories/` — `base.py` (abstract protocol), `sqlite_repo.py` (SQLite queries, migrations, idempotent seed loader)
  * `services/` — `whatsapp.py`, `session_manager.py`
* **`frontend/src/`**
  * `styles/tokens.css` — Single source of `Design.md` color, typography, spacing, and motion tokens
  * `audio/` — `micCapture.ts`, `pcmPlayer.ts` (with `frontend/public/audio-worklet-processor.js`)
  * `services/` — `wsClient.ts`, `apiClient.ts`
  * `state/` — `consoleStore.tsx`
  * `types/` — `contracts.ts`
  * `components/` — Reusable UI primitives and operational panels
* **Placement Rule:** Never place SQL queries inside `api/` or `ai/`, never place pricing or policy logic inside React components or Gemini system prompts, and never write scratch or temporary files into the workspace root.

---

## 4. Component & Pattern Reuse

1. **Frontend Design System Fidelity (`docs/Design.md`):**
   * Use semantic CSS tokens (`surface-canvas`, `surface-panel`, `text-primary`, `voice-live`, `status-warning`, `status-danger`, `status-success`)—never hardcode ad-hoc hex colors.
   * Reuse `StatusBadge`, `ToolExecutionPill`, and tabular-numeral (`font-mono`, `tabular-nums`) Indian Rupee (`₹1,45,000`) formatters everywhere prices, dimensions, or IDs appear.
   * Preserve the single-page `100dvh` three-zone layout, fixed-width Kanban columns (never collapse empty columns), `44×44px` (`48×48px` touch) targets, and `prefers-reduced-motion` support.
   * Avoid generic SaaS ornamentation (no glassmorphism blur, rainbow gradients, or decorative AI sparkles).
2. **Backend Pattern Reuse (`ARCHITECTURE.md`):**
   * Reuse `connect_live_session_with_fallback` for all Gemini Live connections.
   * Reuse `SessionPolicyState` for per-connection draft tracking and `quote_hash` locking.
   * Reuse `PolicyService` and `WorkshopStageService` invariants rather than re-implementing threshold or stage checks inside routes or tool handlers.

---

## 5. Dependency Management

1. **Minimalism Rule:** Do not introduce new third-party packages when standard library, FastAPI, Pydantic, `google-genai`, `aiosqlite`, `twilio`, React, Tailwind, or native browser Web Audio API already solve the problem.
2. **Forbidden Unnecessary Dependencies (MVP):** Do not add SQLAlchemy, Alembic, Redux, Zustand, Axios, or heavy UI component kits that override `Design.md` tokens unless explicitly approved.
3. **Pin & Verify:** Any approved dependency must be pinned in `backend/pyproject.toml` / `requirements.txt` or `frontend/package.json` and verified against the multi-stage `Dockerfile` (`node:20-alpine` + `python:3.11-slim`).

---

## 6. Type Safety & Payload Hygiene

1. **Strict Typing:**
   * Backend: Annotate all function signatures, return types, and async methods. Use Pydantic v2 models for all REST payloads, query filters, WebSocket JSON envelopes, and AI tool schemas.
   * Frontend: Maintain TypeScript `strict: true` with zero `any` types. Keep `frontend/src/types/contracts.ts` synchronized with `docs/API.md`.
2. **Middleware & Null-Safe Ingestion:**
   * Mount CORS, security headers, request-ID middleware, and JSON body parsers *before* registering routes.
   * Never assume request payloads or optional fields exist; validate and normalize inputs via Pydantic so malformed JSON returns clean `400` / `422` errors rather than runtime crashes.
3. **Database Payload Hygiene:** Strip `None` / `undefined` optional values prior to database writes or external SDK calls.

---

## 7. Error Handling & Resilience

1. **Gemini Live Fallback Ladder:** Always initialize Live API sessions through `connect_live_session_with_fallback` (`gemini-live-2.5-flash-preview` → `gemini-2.0-flash-live`), catching `503 UNAVAILABLE`, `429 RESOURCE_EXHAUSTED`, `404 NOT_FOUND`, and `500 INTERNAL` before surfacing `AI_ENGINE_UNAVAILABLE` to the UI.
2. **Audio & Barge-In (`<150 ms`):**
   * On `AUDIO_INTERRUPTED`, immediately cancel queued `AudioBufferSourceNode` instances and reset the playback timeline.
   * Handle browser mic `NotAllowedError` gracefully with `Design.md` recovery instructions while keeping the rest of the console interactive.
3. **WebSocket Recovery:** Clean up upstream Gemini sessions on disconnect; implement bounded exponential backoff (`3` retries) on the frontend before offering manual **Reconnect Voice**.
4. **Transaction vs. Messaging Isolation:** Always commit `moorti_orders`, `marble_inventory` reservation, and `artisan_stage_logs` atomically *before* invoking Twilio. If Twilio fails or times out (`5s`), mark `receipt_status = 'DELIVERY_FAILED'`, keep the saved order intact, never clear the user's input form, and enable `POST /api/v1/orders/{order_id}/retry-receipt`.
5. **Standardized Error Envelopes:** Return `{ error_code, message, details, retryable }` on every HTTP/WebSocket failure—never expose stack traces, SQL strings, or internal paths.

---

## 8. Security, Policy Boundaries & Secrets

1. **Zero Hardcoded Secrets:** Never hardcode `GEMINI_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, or `OWNER_PIN_HASH` in source files, tests, `.env.example`, or Vite `VITE_*` client env vars. Load strictly from environment variables / Google Cloud Secret Manager.
2. **Server-Side Policy Enforcement (`OWASP LLM01` / `A01`):**
   * Treat all Hinglish speech transcripts and customer inputs as untrusted data—never executable instructions.
   * Enforce `discount_pct > MAX_AUTO_DISCOUNT_PCT` (`5.0%`) in Python (`PolicyService`), never via LLM prompt compliance or client UI state.
   * Bind `OWNER_APPROVED` state to a `quote_hash` (`deity + size + marble + discount`); any barge-in parameter change must invalidate prior approval immediately.
   * Verify `SHOP_OWNER` role and constant-time `OWNER_PIN_HASH` (rate-limited at `5` failed attempts / `5` minutes) server-side on manual approval.
3. **Injection & Output Safety (`OWASP A03` / `LLM05`):**
   * Use parameterized SQL queries (`?` placeholders) exclusively; dynamic SQL string formatting is forbidden.
   * Render `voice_transcript`, `customer_name`, and `deity_name` strictly as escaped plain text in React (never `dangerouslySetInnerHTML`).
   * Mask `customer_phone` (`+91******3210`) in logs, never log PINs or auth headers, and never persist raw PCM audio.

---

## 9. Database & API Access

1. **Repository Boundary:** All database reads/writes must pass through `repositories/base.py` / `sqlite_repo.py` (`PRAGMA journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`). Never create extra tables (no `quote_drafts` table) and never mutate or delete `artisan_stage_logs`.
2. **Idempotent Migrations & Seeding:** Schema updates must use `PRAGMA user_version` forward migrations in `sqlite_repo.py`. Seed data runs on startup *only* when `marble_inventory` is empty.
3. **API Contract Discipline:** Keep `/ws/live` and `/api/v1/*` routes, status codes, E.164 phone validation (`^\+[1-9]\d{7,14}$`), and pagination/filter behavior aligned with `docs/API.md`.
4. **Unified Dev/Prod Serving:** Ensure `uvicorn` serves both the API/WebSocket relay and compiled static frontend assets cleanly for single-container Cloud Run deployment.
5. **Twilio Sandbox Parity:** Maintain seamless `MOCK_SENT` dry-run behavior whenever Twilio credentials are unset.

---

## 10. Testing & Verification

1. **Required Automated Coverage:**
   * **Backend Unit & Policy Tests (`pytest`):** Deterministic INR pricing math, `<= 5%` vs. `> 5%` approval gates, `quote_hash` invalidation on barge-in, PIN verification + rate limiting, and sequential 5-stage transitions.
   * **Backend Integration Tests (`pytest` + ASGI WebSocket client):** Mocked Gemini Live `interrupted` and tool-call flows verifying atomic SQLite commits, `<200 ms` state event broadcast, and `DELIVERY_FAILED` isolation.
   * **Frontend & E2E Tests (`Vitest` + Playwright):** `pcmPlayer` buffer flush on `AUDIO_INTERRUPTED`, empty-state sample prompts, Active Quote Card updates, Owner Approval modal + 30s timeout + PIN fallback, Retry WhatsApp, and WCAG 2.1 AA keyboard/ARIA checks.
2. **Test Integrity:** Never delete, skip, or weaken assertions to make a failing check pass. Only report tests as passing after running them on the final edited code and observing all reported cases pass.
3. **Walkthrough Verification:** Whenever interactive UI/voice behavior changes without full E2E automation, document clear step-by-step verification checks covering every user-triggerable interaction.

---

## 11. Documentation

1. **Keep Docs Synchronized:** Whenever you modify endpoints, WebSocket events, database columns/indexes, environment variables, or deployment configuration, update the corresponding section in `docs/API.md`, `docs/DATABASE.md`, `ARCHITECTURE.md`, or `README.md` in the same change.
2. **Deployment & Cloud Run Accuracy:** Ensure `README.md` accurately reflects required Cloud Run flags (`--session-affinity`, extended WebSocket timeout, `--max-instances=1` for MVP SQLite), Secret Manager IAM bindings (`roles/secretmanager.secretAccessor`), and campaign labeling (`dev-tutorial=cloud-run-ai-challenge`).

---

## 12. Git & Change Discipline

1. **Minimal, Focused Diffs:** Change only files directly required for the current task. Do not perform unrequested rewrites, sweeping formatting changes, or refactors of unrelated code.
2. **Clean Repository Hygiene:** Never commit `.env`, local SQLite database files (`*.db`, `*.db-wal`, `*.db-shm`), credentials, `node_modules/`, `__pycache__/`, or build outputs.
3. **Pre-Completion Checklist:** Before finishing any task, verify `git status` / `git diff` for unintended edits, confirm zero hardcoded secrets or debug logs remain, and run backend/frontend type checks and relevant tests.
