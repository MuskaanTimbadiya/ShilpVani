# Product Requirements Document (PRD): ShilpVani

**Version:** 1.0 (Source of Truth for Implementation)

**Product Name:** ShilpVani

**Domain:** Custom Marble Moorti Retail Showroom & Carving Workshop Operations

**Core Architecture:** Gemini Live API (Bidirectional Audio), Python/FastAPI WebSocket Relay, React (TypeScript), Cloud Firestore / SQLite

---

## 1. Problem, Value Proposition & Target Users

### 1.1 Problem Statement

Custom marble moorti (idol) retail showrooms and carving workshops operate in high-noise, hands-busy environments where customer price negotiations, raw marble block checks, and multi-stage artisan tracking happen concurrently. Existing screen-first POS and inventory software fails on the showroom and workshop floor because:

* **Quoting Delays:** Calculating custom quotes based on marble grade, block dimensions, carving intricacy, and ad-hoc discounts interrupts customer rapport.
* **Margin Leakage & Approval Bottlenecks:** Floor staff must interrupt the shop owner verbally or by phone whenever a customer requests a discount above standard limits, creating friction and untracked verbal agreements.
* **Opaque Workshop Tracking:** Tracking a custom moorti across sequential carving stages (*Block Cutting* through *Dispatch*) relies on memory or dust-covered paper job cards, making status lookups slow and error-prone.

### 1.2 Value Proposition

**ShilpVani** is a real-time, voice-first AI workshop co-pilot powered by the **Gemini Live API**. It enables showroom staff, workshop leads, and the shop owner to check marble slab inventory, calculate and recalculate dynamic quotes mid-conversation (supporting natural barge-in interruptions), enforce spoken owner approval for policy-exception discounts, log ledger entries, update artisan job cards, and send WhatsApp receipts—entirely hands-free using natural Hindi-English (*Hinglish*) speech.

### 1.3 Target Users

1. **Shop Owner:** Manages pricing margins, approves out-of-policy discounts, monitors daily ledger entries, and oversees high-value custom orders.
2. **Showroom Salesperson:** Engages customers on the retail floor, checks slab availability, generates price quotes, and triggers receipt delivery.
3. **Workshop Supervisor / Karigar Lead:** Tracks custom moortis across carving stages in the dusty workshop area and assigns or updates artisan (*karigar*) job cards.

---

## 2. Core User Journeys & User Stories

### Journey A: Showroom Quoting with Mid-Sentence Barge-In & Owner Override

1. **Customer Inquiry:** A customer asks for a 24-inch *Makrana Albeta* Radha-Krishna moorti.
2. **Live Inventory & Quote:** The salesperson asks ShilpVani in Hinglish. ShilpVani checks slab stock without pausing conversation and speaks the base quote.
3. **Barge-In Pivot:** Mid-sentence, the customer changes the requirement (*"Nahi, 30-inch mein batao, aur 10% discount laga ke"*). ShilpVani immediately stops speaking, flushes queued audio, and recalculates for 30 inches with a 10% discount.
4. **Policy Gate:** Because 10% exceeds the 5% standard threshold, ShilpVani pauses order finalization and asks the Shop Owner for spoken approval.
5. **Approval & Receipt:** The Shop Owner speaks confirmation. ShilpVani commits the quote to the ledger and dispatches an itemized WhatsApp receipt to the customer.

### Journey B: Hands-Free Artisan (Karigar) Stage Tracking

1. **Status Check:** The Workshop Supervisor asks which karigar is currently working on a specific Ganesha order and what stage it is in.
2. **Stage Advancement:** Without removing gloves or touching a screen, the supervisor instructs ShilpVani to move the order from `FINE_DETAILING` to `POLISHING` under a specific artisan.
3. **Audit & Dashboard Sync:** ShilpVani confirms the update verbally, writes an immutable stage log, and updates the live workshop board.

### User Stories

* **US-01 (Salesperson):** As a salesperson, I want to ask for marble slab availability and moorti pricing in natural Hinglish so I can answer customers without leaving them to check a register.
* **US-02 (Salesperson):** As a salesperson, I want to interrupt the AI mid-response when a customer changes idol size or asks for a discount so the conversation stays natural and fast.
* **US-03 (Shop Owner):** As the shop owner, I want discounts above 5% to require my explicit spoken approval before a quote is finalized or sent so I maintain control over shop margins.
* **US-04 (Workshop Supervisor):** As a workshop supervisor, I want to query and update an order's carving stage and assigned karigar by voice so my dusty hands never have to touch a keyboard.
* **US-05 (Shop Owner):** As the shop owner, I want every finalized quote and stage transition reflected immediately on a live dashboard and sent via WhatsApp to the customer so records stay accurate automatically.

---

## 3. Features & Functional Requirements

### 3.1 Real-Time Voice & Audio Engine

* **FR-01 Bidirectional Audio Stream:** Capture 16 kHz PCM audio from the client microphone via Web Audio API and stream over WebSockets to the backend relay and Gemini Live API; play back 24 kHz PCM audio responses.
* **FR-02 Code-Switched Hinglish Understanding:** Configure system instructions with marble moorti domain vocabulary (*Makrana Albeta, Dungri, Vietnam White, moorti, karigar, khata*) to transcribe and comprehend mixed Hindi-English speech accurately.
* **FR-03 Barge-In Interruption Handling:** Listen for the Gemini Live API `interrupted` server event; upon receipt, immediately clear the client-side audio playback queue and accept the new user utterance.

### 3.2 Showroom Quoting & Policy Engine

* **FR-04 Non-Blocking Slab Lookup (`check_slab_inventory`):** Query available slabs by marble grade and minimum height while allowing the voice model to continue conversing naturally.
* **FR-05 Dynamic Quote Calculation (`calculate_moorti_quote`):** Compute total price from slab rate per sq. ft., idol height multiplier, carving intricacy tier, and requested discount percentage.
* **FR-06 Policy-Gated Owner Approval (`request_owner_approval` — `BLOCKING`):** Automatically flag any quote where `discount_pct > 5%`. Block ledger write and receipt dispatch until the owner provides explicit verbal approval (or triggers the UI approval fallback).

### 3.3 Ledger & Receipt Automation

* **FR-07 Ledger Commit (`finalize_order_and_receipt` — `BLOCKING`):** Persist confirmed order details into `moorti_orders` only after policy checks pass.
* **FR-08 WhatsApp Receipt Dispatch:** Trigger a formatted WhatsApp message via Twilio/Meta WhatsApp API containing deity name, marble type, dimensions, final price, discount applied, and order ID.

### 3.4 Workshop Stage Tracking

* **FR-09 Canonical Stage Management (`update_karigar_stage` — `BLOCKING`):** Enforce sequential tracking across five states: `BLOCK_CUTTING` $\rightarrow$ `ROUGH_CARVING` $\rightarrow$ `FINE_DETAILING` $\rightarrow$ `POLISHING` $\rightarrow$ `DISPATCH_READY`.
* **FR-10 Stage Audit Trail:** Record every stage change with order ID, artisan name, timestamp, and triggering voice transcript in `artisan_stage_logs`.

---

## 4. Non-Functional Requirements

* **NFR-01 Voice Latency:** End-to-end voice turn response latency must remain under **900 ms** under standard broadband/4G conditions.
* **NFR-02 Interruption Cutoff:** Barge-in audio queue flushing must halt speaker playback within **150 ms** of an `interrupted` event.
* **NFR-03 Real-Time UI Synchronization:** Any database mutation triggered by a voice tool call must update the connected frontend dashboard within **200 ms**.
* **NFR-04 Ambient Noise Resilience:** Voice Activity Detection (VAD) and system prompting must avoid false triggers from background workshop chiseling or ambient showroom chatter.
* **NFR-05 Transaction Integrity:** No WhatsApp receipt or confirmed ledger entry may be emitted if `discount_pct > 5%` without an active session state verifying owner approval.

---

## 5. Pages & Screens

To avoid over-engineering for a hands-busy environment, the web application consists of **one unified single-page operational console** with three responsive panels and one modal overlay:

1. **Top Control & Live Voice Header:**
* Start/Stop Live Session toggle button, live audio waveform visualizer, connection status badge (WebSocket + Gemini Live), and active mode indicator (*Showroom Mode* / *Workshop Mode*).


2. **Left Panel — Live Conversation & Active Quote Card:**
* Real-time scrolling transcript of user speech, ShilpVani responses, and tool execution badges (e.g., *Checking Makrana Albeta stock...*).
* Active Quote Summary Card showing current deity, size, marble grade, base price, discount %, approval status badge, and WhatsApp dispatch status.


3. **Right Panel — Tabbed Workshop & Inventory Board:**
* **Tab 1: Karigar Stage Board (Kanban/List):** Displays active moorti orders grouped across the 5 carving stages with assigned artisan names and last updated timestamps.
* **Tab 2: Marble Slab Inventory:** Live table of available blocks, dimensions, grade, rate per sq. ft., and reservation status.


4. **Overlay — Owner Approval Banner / Modal:**
* High-contrast alert banner that appears automatically when `request_owner_approval` fires, displaying the requested discount, margin impact, and listening indicator for spoken confirmation (plus a manual **Approve / Reject** button fallback).



---

## 6. Roles & Permissions

| Capability | Showroom Salesperson | Workshop Supervisor | Shop Owner |
| --- | --- | --- | --- |
| Start / Stop Voice Co-Pilot Session | Yes | Yes | Yes |
| Query Marble Slab Inventory | Yes | Yes | Yes |
| Generate Standard Quotes ($\le 5\%$ Discount) | Yes | No | Yes |
| Request Out-of-Policy Quote ($> 5\%$ Discount) | Yes | No | Yes |
| Approve Out-of-Policy Discounts | **No** | **No** | **Yes** |
| Finalize Order & Send WhatsApp Receipt | Yes (after approval) | No | Yes |
| Query & Update Karigar Carving Stages | Yes (view only) | Yes | Yes |

*(Note: For v1.0, role context is selected via a quick role toggle on the console header, with Owner Approval gated behind explicit verbal confirmation and an optional 4-digit Owner PIN on the UI fallback button.)*

---

## 7. Data Requirements

### 7.1 `marble_inventory`

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `slab_id` | String | Primary Key (e.g., `SLB-MAK-012`) |
| `marble_type` | String | e.g., `Makrana Albeta`, `Makrana Dungri`, `Vietnam White` |
| `height_inches` | Number | Available block height |
| `width_inches` | Number | Available block width |
| `depth_inches` | Number | Available block depth |
| `rate_per_sqft` | Number | Base rate in INR |
| `status` | Enum | `AVAILABLE`, `RESERVED`, `CONSUMED` |

### 7.2 `moorti_orders`

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `order_id` | String | Primary Key (e.g., `ORD-2026-104`) |
| `customer_name` | String | Optional at quote stage; required at order commit |
| `customer_phone` | String | E.164 format (e.g., `+91XXXXXXXXXX`) for WhatsApp |
| `deity_name` | String | e.g., `Radha-Krishna`, `Ganesha`, `Shiv Parivar` |
| `size_inches` | Number | Target idol height |
| `marble_type` | String | Matched inventory grade |
| `quoted_amount` | Number | Final INR amount post-discount |
| `discount_pct` | Number | Applied discount percentage |
| `approval_status` | Enum | `AUTO_APPROVED`, `PENDING_OWNER`, `OWNER_APPROVED`, `REJECTED` |
| `current_stage` | Enum | `BLOCK_CUTTING`, `ROUGH_CARVING`, `FINE_DETAILING`, `POLISHING`, `DISPATCH_READY` |
| `assigned_karigar` | String | Name or ID of currently assigned artisan |
| `updated_at` | Timestamp | ISO-8601 UTC |

### 7.3 `artisan_stage_logs`

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `log_id` | String | Primary Key |
| `order_id` | String | Foreign Key $\rightarrow$ `moorti_orders.order_id` |
| `karigar_name` | String | Artisan assigned to the new stage |
| `from_stage` | Enum | Previous stage (nullable on order creation) |
| `to_stage` | Enum | New stage |
| `voice_transcript` | String | Spoken command that triggered the update |
| `timestamp` | Timestamp | ISO-8601 UTC |

---

## 8. Integrations

1. **Gemini Live API (`google-genai` SDK):**
* **Protocol:** Server-side bidirectional WebSocket session.
* **Tools Registered:** `check_slab_inventory` (`NON_BLOCKING`), `calculate_moorti_quote` (`NON_BLOCKING`), `request_owner_approval` (`BLOCKING`), `finalize_order_and_receipt` (`BLOCKING`), `update_karigar_stage` (`BLOCKING`).


2. **Database Layer (Cloud Firestore / Local SQLite):**
* Real-time state persistence and live UI updates via WebSocket push events whenever backend tool handlers mutate records.


3. **WhatsApp Messaging (Twilio WhatsApp Business API / Meta Cloud API):**
* Outbound template/session message triggered strictly inside `finalize_order_and_receipt` to send the itemized quote/order receipt.
* Includes a graceful mock/sandbox log fallback if external WhatsApp sandbox credentials are offline during local testing.



---

## 9. Loading, Empty & Error States

* **Loading States:**
* *Session Initialization:* Disable microphone capture button and display *"Connecting to ShilpVani Voice Engine..."* until both client WebSocket and upstream Gemini Live session confirm readiness.
* *Tool Execution:* Display subtle non-intrusive inline pills in the transcript (e.g., *"Checking Makrana inventory..."*) while `NON_BLOCKING` or `BLOCKING` tools execute.


* **Empty States:**
* *No Active Conversation:* Show 3 clickable Hinglish sample voice prompts (e.g., *"24-inch Makrana Albeta Radha-Krishna ka rate batao"*) to help users start speaking immediately.
* *Empty Karigar Stage Column:* Display *"No idols in this stage"* cleanly inside the Kanban column without collapsing layout geometry.
* *Zero Matching Slabs:* ShilpVani verbally informs the user of zero exact matches and suggests the nearest available marble grade or size from inventory.


* **Error States:**
* *Microphone Permission Denied:* Display clear browser permission recovery instructions and disable voice streaming cleanly.
* *WebSocket / Gemini Live Disconnect:* Auto-attempt exponential backoff reconnection (up to 3 retries), flush any hung audio buffers, and show a *"Reconnecting voice link..."* status banner.
* *WhatsApp API Failure:* Complete the ledger save so order data is never lost, mark receipt status as `DELIVERY_FAILED`, verbally notify the user, and surface a manual **Retry WhatsApp** button on the quote card.
* *Owner Approval Timeout / Rejection:* If the owner verbally rejects or does not respond within 30 seconds, keep the order in `PENDING_OWNER` / `REJECTED` state, prevent receipt dispatch, and prompt the salesperson to revise the discount.



---

## 10. MVP Scope, Out-of-Scope & Success Criteria

### 10.1 MVP Scope (v1.0)

* Bidirectional Hinglish voice agent with <150 ms barge-in interruption buffer clearing.
* Real-time slab inventory check and dynamic moorti price calculator.
* Policy-enforced owner approval gate for discounts $> 5\%$ (voice confirmation + UI button fallback).
* Automated ledger persistence and WhatsApp receipt dispatch upon order confirmation.
* Voice-driven karigar stage lookup and 5-stage job card transitions with audit logging.
* Single-page dark-tech operational console with live transcript, quote card, and karigar stage board.

### 10.2 Out-of-Scope (v1.0)

* Biometric voiceprint speaker verification (v1.0 uses explicit spoken confirmation + optional UI PIN).
* GST e-way bill generation, multi-warehouse accounting, or full ERP tax filing.
* 3D CAD idol previews or automated CNC carving machine integration.
* Offline on-device speech recognition without internet connectivity.

### 10.3 Success Criteria

1. **End-to-End Quoting Speed:** Complete a custom moorti inquiry, mid-sentence size/discount barge-in recalculation, owner approval, ledger save, and WhatsApp receipt dispatch in **under 30 seconds**.
2. **Barge-In Reliability:** 100% of mid-sentence user interruptions cleanly stop stale audio output and pivot context without requiring session restart.
3. **Policy Enforcement:** Zero unauthorized receipts or confirmed ledger entries generated when discount exceeds 5% without owner approval.
4. **Hands-Free Workshop Updates:** Complete at least 3 consecutive karigar stage lookups and stage transitions purely by voice with real-time UI sync.

---

## 11. Assumptions & Decisions Requiring Your Approval

### Assumptions Made

* **A-01 Currency & Units:** All pricing is modeled in Indian Rupees (`INR`) and marble slab/moorti dimensions are standardized in `inches` and `square feet`, matching standard Indian marble workshop conventions.
* **A-02 Pricing Formula:** Quote calculation assumes a deterministic formula (`base_slab_rate * surface_area_factor * intricacy_multiplier - discount`) seeded with sample workshop rates so the coding agent does not invent arbitrary pricing logic.
* **A-03 WhatsApp Sandbox:** Assumes Twilio WhatsApp Sandbox (or a simulated webhook preview in the UI if credentials are omitted) is acceptable for hackathon/pilot demonstration without waiting for Meta business verification.

### Decisions Requiring Your Approval

1. **D-01 Discount Threshold:** Is **5%** the exact maximum discount a salesperson can offer without triggering the owner approval gate, or would you prefer a different percentage or rupee threshold?
2. **D-02 Owner Verification Mechanism:** For v1.0, is **explicit spoken confirmation** (e.g., *"Haan, 10% approve kar do"*) paired with a **4-digit UI PIN fallback** sufficient, or do you want a stricter confirmation phrase?
3. **D-03 Workshop Carving Stages:** Do the five canonical stages (`BLOCK_CUTTING`, `ROUGH_CARVING`, `FINE_DETAILING`, `POLISHING`, `DISPATCH_READY`) match your father's exact workshop workflow, or should any stage (such as *Packing/Crating* or *Painting/Gilding*) be added or renamed?
4. **D-04 Database Choice for Initial Build:** Should the coding agent target **SQLite** first for zero-config local execution and Cloud Run container portability, or **Cloud Firestore** directly?