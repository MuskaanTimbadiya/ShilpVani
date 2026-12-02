# Technology Stack Specification (`techstack.md`): ShilpVani

**Version:** 1.0

**Product:** ShilpVani — Real-Time Voice-First AI Co-Pilot for Marble Moorti Showrooms & Workshops

**Architecture Pattern:** Event-Driven Bidirectional Audio Streaming + Server-Side Tool Execution

---

## 1. Stack Overview

| Layer | Technology | Role in ShilpVani |
| --- | --- | --- |
| **Voice AI** | Gemini Live API + `google-genai` | Bidirectional audio, Hinglish comprehension, tool calling |
| **Backend** | Python, FastAPI, Uvicorn | WebSocket proxy, tool execution, owner approval state |
| **Frontend** | React (TS), Web Audio API, Tailwind | Mic capture, buffer flush on barge-in, live karigar board |
| **Database** | Cloud Firestore / SQLite | Millisecond inventory lookups and stage log updates |
| **Messaging** | Twilio WhatsApp API | Automated customer quote and receipt dispatch |
| **Deployment** | Docker + Google Cloud Run | Containerized deployment with WebSocket support |

---

## 2. Layer-by-Layer Architecture & Responsibilities

### 2.1 Voice AI Layer

* **Core Engine:** Gemini Live API (`gemini-live-2.5-flash-preview` / `gemini-2.0-flash-live`)
* **SDK:** `google-genai` (Python async client)
* **Key Responsibilities:**
* **Bidirectional Audio Transport:** Processes raw 16 kHz 16-bit PCM mono audio uplink from the browser and streams 24 kHz PCM voice responses downlink.
* **Code-Switched Speech Comprehension:** Natively interprets noisy Hindi-English (*Hinglish*) mixed with marble trade terminology (*Makrana Albeta, Dungri, Vietnam White, moorti, karigar, khata*) without intermediate STT/TTS hops.
* **Voice Activity Detection (VAD) & Barge-In:** Emits real-time `interrupted` server events whenever user speech overlaps agent playback, enabling immediate client buffer flushing.
* **Structured Function Calling:**
* `NON_BLOCKING` tools (`check_slab_inventory`, `calculate_moorti_quote`) execute asynchronously while preserving natural conversational flow.
* `BLOCKING` tools (`request_owner_approval`, `finalize_order_and_receipt`, `update_karigar_stage`) pause model confirmation until state mutations and policy gates resolve.





### 2.2 Backend & Orchestration Layer

* **Runtime & Framework:** Python 3.11+, FastAPI, Uvicorn (ASGI)
* **Key Responsibilities:**
* **WebSocket Relay Proxy:** Bridges the browser client WebSocket to the upstream Gemini Live API session, keeping `GEMINI_API_KEY` and service credentials strictly server-side.
* **Policy & State Machine Enforcement:** Tracks active quote drafts and enforces the owner approval gate (`discount_pct > 5%`) in server memory/session state so ledger commits and WhatsApp dispatches cannot fire without explicit approval.
* **UI Event Broadcasting:** Pushes structured JSON state events (`QUOTE_UPDATED`, `APPROVAL_REQUIRED`, `STAGE_UPDATED`, `RECEIPT_SENT`) over the active WebSocket connection whenever a tool call mutates application data.



### 2.3 Frontend Layer

* **Framework & Styling:** React 18+, TypeScript, Vite, Tailwind CSS
* **Audio Pipeline:** Browser Web Audio API (`AudioContext` + `AudioWorklet`)
* **Key Responsibilities:**
* **Low-Latency PCM Capture:** Downsamples microphone input to 16 kHz PCM chunks and streams binary frames over WebSockets.
* **Zero-Lag Barge-In Buffer Flush:** Maintains a scheduled playback queue for incoming 24 kHz PCM audio chunks and clears the queue within `<150 ms` upon receiving a server `interrupted` signal.
* **Live Operational Console:** Renders real-time conversation transcripts, inline tool execution badges, the active quote card, an owner approval modal overlay, and a live Karigar Stage Board synchronized via WebSocket events.



### 2.4 Database & Persistence Layer

* **Primary / Pilot Option:** Cloud Firestore (Native Mode) or SQLite (`aiosqlite` for zero-config local execution and single-container portability)
* **Key Responsibilities:**
* **Low-Latency Lookups:** Resolves `marble_inventory` queries (`slab_id`, `marble_type`, dimensions, `rate_per_sqft`, `status`) in `<50 ms` during live speech turns.
* **Transactional Order & Stage Logs:** Persists confirmed `moorti_orders` and append-only `artisan_stage_logs` (`BLOCK_CUTTING` $\rightarrow$ `ROUGH_CARVING` $\rightarrow$ `FINE_DETAILING` $\rightarrow$ `POLISHING` $\rightarrow$ `DISPATCH_READY`).



### 2.5 Messaging & Receipt Delivery Layer

* **Provider:** Twilio WhatsApp Business API (`twilio` Python SDK)
* **Key Responsibilities:**
* **Post-Approval Receipt Dispatch:** Sends itemized quote and booking receipts (deity, dimensions, marble grade, approved discount, final INR total, order ID) to the customer's WhatsApp number immediately after `finalize_order_and_receipt` succeeds.
* **Sandbox / Offline Resilience:** Supports a structured dry-run/mock preview mode when external Twilio sandbox credentials are omitted, preventing receipt failures from blocking ledger commits.



### 2.6 Infrastructure & Deployment Layer

* **Containerization & Hosting:** Docker + Google Cloud Run
* **Key Responsibilities:**
* **Unified Container Build:** Packages the compiled React/Vite static bundle and the FastAPI/Uvicorn server into a single multi-stage Docker image.
* **WebSocket Session Affinity:** Configured on Cloud Run with session affinity enabled and extended request timeouts (`300s+`) to sustain uninterrupted bidirectional audio sessions.
* **Secret Management:** Injects `GEMINI_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and database configuration via environment variables / Google Secret Manager.



---

## 3. End-to-End Data & Audio Flow

```text
[Showroom Mic (16kHz PCM)]
       │
       ▼  (WebSocket Binary Frames)
[React + Web Audio Worklet] ◄─── Flushes Audio Queue on "interrupted"
       │
       ▼  (Bidirectional WebSocket)
[FastAPI + Uvicorn Relay] ──────► [SQLite / Cloud Firestore]
       │                                │ (State Sync Events)
       ├──► [Gemini Live API] ◄─────────┘
       │       └── Tool Calls (BLOCKING / NON_BLOCKING)
       │
       └──► [Twilio WhatsApp API] ──► [Customer WhatsApp Receipt]

```

---

## 4. Environment & Configuration Requirements

| Variable | Required | Description |
| --- | --- | --- |
| `GEMINI_API_KEY` | Yes | Google AI Studio / Vertex AI credential for Gemini Live API |
| `DATABASE_URL` | Yes | `sqlite+aiosqlite:///./shilpvani.db` or Firestore project ID |
| `MAX_AUTO_DISCOUNT_PCT` | Yes | Policy threshold before owner approval triggers (default: `5.0`) |
| `TWILIO_ACCOUNT_SID` | Optional | Twilio account SID for live WhatsApp receipt dispatch |
| `TWILIO_AUTH_TOKEN` | Optional | Twilio auth token (falls back to UI receipt preview if unset) |
| `TWILIO_WHATSAPP_FROM` | Optional | Sender WhatsApp-enabled number (`whatsapp:+14155238886`) |