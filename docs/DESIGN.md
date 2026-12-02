# Design System & UX Specification (`DESIGN.md`): ShilpVani

**Version:** 1.0  
**Product Source of Truth:** `docs/PRD.md`  
**Target Surface:** Single-Page Dark-Tech Operational Console (Showroom Counter, Tablet Stand, Workshop Floor)

---

## 1. Visual Direction & Design Principles

### 1.1 Aesthetic Direction: Obsidian Workshop Console
ShilpVani operates inside two demanding physical environments simultaneously: a busy marble moorti retail showroom where staff negotiate custom prices face-to-face with customers, and a noisy, dust-prone carving workshop where supervisors track *karigar* progress with busy or gloved hands.

The visual direction is **high-contrast dark-tech precision** ("Obsidian Workshop Console"):
* **Surfaces:** Deep matte obsidian and slate surfaces minimize screen glare under showroom spotlights and make high-priority numeric quotes and policy alerts readable from 1 to 1.5 meters away.
* **Accents:** Functional, domain-grounded restraint—warm *Makrana Ivory* for primary text, *Telemetry Cyan* for live voice activity, *Marigold Amber* for policy gates requiring Shop Owner attention, *Jade Emerald* for ledger commits and WhatsApp delivery, and *Signal Crimson* for disconnects, rejections, or delivery failures.
* **Anti-SaaS Discipline:** Avoid decorative glassmorphism, ambient background gradients, floating hero illustrations, marketing-style shadows, oversized rounded pills, or ornamental AI "sparkles." Every visual element must communicate live operational state, pricing accuracy, or workflow progress.

### 1.2 Core Design Principles
1. **Voice-First, Glance-Ready:** Users should never need to hunt through menus or read dense paragraphs while talking to a customer or inspecting marble blocks. Key numbers (INR total, height in inches, discount percentage, carving stage) must be legible at arm's length.
2. **Latency & Audio Honesty:** Real-time bidirectional voice requires immediate visual confirmation. Waveform movement, listening states, tool-execution indicators, and barge-in cutoffs (`<150 ms`) must reflect actual microphone/server state—never fake looping animations.
3. **Unmistakable Policy Gates:** A standard quote (`≤ 5%` discount) and an out-of-policy quote (`> 5%` discount) must look fundamentally different in visual hierarchy. Policy blocks must halt downstream actions visibly until resolved by the Shop Owner.
4. **Spatial & Layout Stability:** Real-time updates (`<200 ms`) must never cause jarring layout jumps. Empty Kanban columns, loading skeletons, and incoming tool badges must reserve predictable geometry.
5. **Audio-Visual Parity:** Workshop chiseling and showroom chatter can mask spoken responses. Every voice action—inventory checks, price recalculations, approval requests, stage transitions, and WhatsApp dispatch—must mirror immediately as structured visual state.

---

## 2. Colors & Typography

### 2.1 Color System
All colors are defined as semantic design tokens. Never apply raw hex values directly to components outside token mappings.

#### Surface & Border Tokens
| Token | Hex | Role & Usage |
| :--- | :--- | :--- |
| `surface-canvas` | `#0B0D11` | Primary application viewport background |
| `surface-panel` | `#12151C` | Left and Right workspace panels, header bar |
| `surface-elevated` | `#191D26` | Quote summary card, Kanban order cards, table headers |
| `surface-inset` | `#0E1117` | Transcript scroll well, input fields, table zebra rows |
| `surface-overlay` | `#1E232E` | Blocking Owner Approval modal, slide-over audit drawer |
| `backdrop-scrim` | `rgba(7, 9, 12, 0.78)` | Scrim behind blocking overlays |
| `border-subtle` | `#232834` | Default panel dividers, card outlines, table row borders |
| `border-strong` | `#343B4D` | Interactive control borders, hovered cards, active inputs |
| `border-focus` | `#38BDF8` | Keyboard focus ring (`2px` solid + `2px` offset) |

#### Text Tokens
| Token | Hex | Role & Usage |
| :--- | :--- | :--- |
| `text-primary` | `#F4F1EA` | Warm Makrana Ivory; primary headings, INR totals, deity names, speech text |
| `text-secondary` | `#A8B0C0` | Labels, metadata, karigar names, slab dimensions |
| `text-muted` | `#6E778A` | Timestamps, empty column placeholders, disabled labels |
| `text-inverse` | `#0B0D11` | High-contrast dark text on solid amber/emerald/cyan primary buttons |

#### Operational & Semantic Accent Tokens
| Token | Hex | Tint Surface (12% opacity) | Usage |
| :--- | :--- | :--- | :--- |
| `voice-live` | `#22D3EE` | `rgba(34, 211, 238, 0.12)` | Active listening, live mic RMS waveform, WebSocket connected, `SYNC` flash |
| `voice-ai` | `#818CF8` | `rgba(129, 140, 248, 0.12)` | Gemini Live speaking state, AI transcript bubble accent, inline tool running |
| `status-success` | `#34D399` | `rgba(52, 211, 153, 0.12)` | `AUTO_APPROVED`, `OWNER_APPROVED`, `AVAILABLE`, `DISPATCH_READY`, WhatsApp `SENT` |
| `status-warning` | `#F59E0B` | `rgba(245, 158, 11, 0.14)` | `PENDING_OWNER` (`> 5%` discount gate), `RESERVED`, reconnecting state |
| `status-danger` | `#F87171` | `rgba(248, 113, 113, 0.14)` | `REJECTED`, `DELIVERY_FAILED`, mic permission denied, connection lost |
| `status-neutral` | `#94A3B8` | `rgba(148, 163, 184, 0.12)` | `CONSUMED` slab, offline/idle session, archived log entries |

#### Carving Stage Color Mapping (Left-Border Indicators Only)
To avoid turning the Kanban board into a rainbow, all 5 stage columns share `surface-elevated` cards with a `3px` left accent strip:
* `BLOCK_CUTTING`: `#94A3B8` (Slate)
* `ROUGH_CARVING`: `#60A5FA` (Steel Blue)
* `FINE_DETAILING`: `#A78BFA` (Violet)
* `POLISHING`: `#F59E0B` (Amber)
* `DISPATCH_READY`: `#34D399` (Emerald)

### 2.2 Typography System

#### Font Families
* **UI & Bilingual Hinglish Copy (`font-sans`):** `Inter`, with `Noto Sans Devanagari`, `-apple-system`, `BlinkMacSystemFont`, `sans-serif` fallback. Ensures mixed Latin Hinglish and optional Devanagari characters share balanced x-height and stroke weight.
* **Numbers, Currency & Operational IDs (`font-mono`):** `JetBrains Mono`, with `IBM Plex Mono`, `ui-monospace`, `monospace` fallback. Must enforce `tabular-nums` (`font-variant-numeric: tabular-nums`) on all prices, percentages, dimensions, timestamps, and IDs so live quote recalculations never jitter horizontally.

#### Type Scale
| Token | Size / Line-Height | Weight | Tracking | Usage |
| :--- | :--- | :--- | :--- | :--- |
| `type-hero-metric` | `32px` / `38px` (`2rem`) | `700` | `-0.02em` | Final quoted INR total (`₹1,45,000`) on Active Quote Card |
| `type-panel-title` | `18px` / `24px` (`1.125rem`) | `600` | `-0.01em` | Top header app title, Owner Approval headline, modal titles |
| `type-section-head` | `14px` / `20px` (`0.875rem`) | `600` | `+0.02em` | Panel headers, Kanban stage titles, tab labels |
| `type-body` | `14px` / `22px` (`0.875rem`) | `400` | `0em` | Spoken transcript turns (user & AI), order details, error recovery copy |
| `type-body-strong` | `14px` / `20px` (`0.875rem`) | `600` | `0em` | Deity name, customer name, karigar name, primary button labels |
| `type-data-cell` | `13px` / `18px` (`0.8125rem`) | `500` | `0em` | Slab table cells, dimensions, rates, inline tool pills |
| `type-micro` | `11px` / `16px` (`0.6875rem`) | `600` | `+0.04em` | Uppercase status badges, timestamps, column counts, keyboard hints |

#### Formatting Rules
* **Indian Numbering & Currency:** Format all INR values using the Indian numbering system (`₹1,45,000`, `₹12,500`), never Western millions/thousands grouping.
* **Dimensions & Units:** Always pair numeric dimensions with unit indicators (`24"`, `30" × 18" × 14"`, `₹1,850/sq.ft`) in `font-mono`.

---

## 3. Spacing & Layout System

### 3.1 Spacing Scale (`4px` Base Grid)
| Token | Value | Standard Application |
| :--- | :--- | :--- |
| `space-1` | `4px` | Icon-to-label gap inside badges, stacked tight metadata lines |
| `space-2` | `8px` | Between inline filter chips, Kanban card internal row gaps, button icon gap |
| `space-3` | `12px` | Transcript bubble padding, Kanban card padding, table cell vertical padding |
| `space-4` | `16px` | Standard panel padding, gap between cards, form field vertical spacing |
| `space-5` | `20px` | Quote card padding, modal header/footer padding |
| `space-6` | `24px` | Major section separation inside overlays, drawer padding |
| `space-8` | `32px` | Empty state container vertical breathing room |

### 3.2 Border Radius & Elevation
* **Radius Scale:** `4px` (status badges, inputs, tool pills), `6px` (buttons, table row highlights, sample prompt chips), `8px` (Quote Summary Card, Kanban Order Cards, panel containers), `12px` (Owner Approval Modal, slide-over drawer). Reserve full pills (`9999px`) strictly for live connection indicator dots and segmented toggle tracks.
* **Elevation:** Rely on `1px solid border-subtle` and tonal surface steps (`surface-canvas` → `surface-panel` → `surface-elevated`) instead of drop shadows. Reserve soft shadow (`0 20px 48px rgba(0, 0, 0, 0.65)`) strictly for the blocking Owner Approval Modal and floating drawers.

### 3.3 Workspace Grid Architecture
* **Viewport Lock (Desktop/Tablet Landscape):** Constrain outer shell to `100dvh` with `overflow: hidden` so the top voice controls never scroll off-screen. All scrolling occurs inside dedicated sub-containers (Transcript Stream, Karigar Stage Board, Slab Inventory Table).
* **Header Height:** Fixed `64px` full-width bar.
* **Two-Column Operational Split (`>= 1024px`):**
  * **Left Panel (Voice & Commercial):** `40%` width (`min-width: 380px`, `max-width: 520px`). Split vertically into a pinned **Active Quote Summary Card** at the top and a flexible, auto-scrolling **Live Conversation Transcript** below.
  * **Right Panel (Workshop & Inventory):** `60%` width (`flex: 1`). Houses the 2-tab switcher (`Karigar Stage Board` | `Marble Slab Inventory`), contextual filter bar, and active workspace view.
* **Z-Index Hierarchy:**
  1. `z-0`: Base panels and cards
  2. `z-10`: Sticky table headers, pinned Active Quote Card, column headers
  3. `z-20`: Slide-over Order Audit Drawer & transient toast notifications
  4. `z-30`: Persistent network/disconnect banner
  5. `z-40`: Blocking Owner Approval Modal / Banner (`request_owner_approval`)

---

## 4. Reusable Components

### 4.1 Live Session Control & Audio Visualizer
* **Anatomy:**
  * Primary Action Button: **Start Live Session** (`surface-elevated` with `voice-live` border when idle) / **Stop Session** (crimson-tinted active state when live). Minimum `44px` height, clear mic icon + crisp label.
  * Live Audio Waveform Meter: Compact horizontal bar (`120px–160px` wide × `32px` tall) displaying real-time amplitude bars.
    * *Listening (16 kHz uplink):* `voice-live` (`#22D3EE`) bars driven by real browser mic RMS.
    * *Speaking (24 kHz downlink):* `voice-ai` (`#818CF8`) bars driven by playback buffer output.
    * *Interrupted (`<150 ms` barge-in):* Instant visual collapse to baseline with a `100 ms` cyan pulse.
  * Connection Health Pill: Dual-indicator badge showing `WS` (Backend Relay) + `Gemini Live` status (`READY`, `CONNECTING`, `RECONNECTING`, `OFFLINE`).

### 4.2 Mode & Role Context Switcher
* **Active Mode Indicator (`Showroom Mode` / `Workshop Mode`):** A 2-option segmented toggle in the header.
  * *Showroom Mode:* Auto-focuses or highlights the Active Quote Card and defaults the Right Panel view toward `Marble Slab Inventory` when starting fresh.
  * *Workshop Mode:* Defaults the Right Panel to `Karigar Stage Board` and elevates stage-change tool badges.
  * *Rule:* Switching modes adjusts visual emphasis and default tab selection without destroying active conversation state or hiding the other tab.
* **Role Toggle (`Showroom Salesperson` | `Workshop Supervisor` | `Shop Owner`):** Compact header dropdown/segmented selector with role icon.
  * Enforces PRD Section 6 capability cues in the UI: e.g., when set to `Showroom Salesperson` or `Workshop Supervisor`, the **Owner Approve** fallback control displays a lock badge requiring `Shop Owner` role + optional 4-digit PIN.

### 4.3 Conversation Transcript & Inline Tool Execution Pills
* **User Turn Bubble (Hinglish):** Right-aligned or left-aligned with distinct `User / Role` micro-header (`border-left: 2px solid voice-live`, `surface-elevated`). Renders spoken Hinglish cleanly as plain text (never parsed as HTML/Markdown to prevent injection).
* **ShilpVani AI Turn Bubble:** Left-aligned (`border-left: 2px solid voice-ai`, `surface-inset`). Displays `ShilpVani` label + timestamp. If truncated by user barge-in, appends a subtle muted tag `[Interrupted]`.
* **Inline Tool Execution Pill:** Compact horizontal strip rendered directly between conversation turns whenever backend tools fire:
  * **States:** `RUNNING` (subtle spinner + muted cyan/violet border, e.g., *"Checking Makrana Albeta stock..."*), `COMPLETED` (checkmark + muted border, e.g., *"Matched 3 slabs in Makrana Albeta"*), `BLOCKING / PAUSED` (amber pulse, e.g., *"Waiting for Owner Approval (10% discount)..."*), `FAILED` (crimson indicator + brief reason).
  * **Rule:** Tool pills are compact (`28px–32px` height), single-line truncated with expandable detail on click so they never drown out the spoken dialogue.

### 4.4 Active Quote Summary Card
Pinned in the Left Panel so pricing is always visible during customer negotiation.
* **Header Row:** Order/Draft ID (`ORD-2026-104` or `DRAFT QUOTE`) + Approval Status Badge (`AUTO_APPROVED`, `PENDING_OWNER`, `OWNER_APPROVED`, `REJECTED`).
* **Specification Grid (2×2 compact):**
  * Deity Name (`Radha-Krishna`)
  * Dimensions (`30" Height`)
  * Marble Grade (`Makrana Albeta`)
  * Matched Slab (`SLB-MAK-012`)
* **Pricing Breakdown:**
  * Base Price & Discount % row (highlights in `status-warning` if `discount_pct > 5%`).
  * **Final Quoted Amount** in `type-hero-metric` (`₹1,45,000`).
* **Customer & WhatsApp Footer:**
  * Displays Customer Name + Phone (`+91XXXXXXXXXX`) once captured, plus an inline **Edit** trigger for manual typo correction.
  * **WhatsApp Receipt Status Pill:** `NOT_SENT`, `DISPATCHING`, `SENT` (with timestamp / sandbox dry-run tag), or `DELIVERY_FAILED` paired with a high-visibility **Retry WhatsApp** button.

### 4.5 Owner Approval Banner / Modal Overlay (`request_owner_approval`)
Triggered automatically when `discount_pct > 5%`.
* **Visual Treatment:** High-contrast `surface-overlay` panel framed with a `2px solid status-warning` (`#F59E0B`) border.
* **Required Content:**
  1. Alert Header: **"Owner Approval Required — Out-of-Policy Discount"**
  2. Policy Comparison Strip: Requested Discount (`10%`) vs. Standard Threshold (`5%`), showing Rupee margin difference (e.g., `-₹8,500 above standard limit`).
  3. Order Summary: Deity, size, marble type, and proposed final INR total.
  4. **Live Spoken Approval Indicator:** Active listening bar with 30-second countdown indicator (*"Speak approval to ShilpVani, e.g. 'Haan, 10% approve kar do'..."*).
  5. **Manual Fallback Footer:** Optional 4-digit Owner PIN field + separated **Approve Discount** (`status-success` solid button) and **Reject** (`status-danger` outline button) controls, spaced at least `12px` apart to prevent accidental taps.

### 4.6 Karigar Stage Board (5-Stage Kanban & Compact List)
* **5 Canonical Columns (Fixed Left-to-Right Order):**
  1. `BLOCK_CUTTING` (*Block Cutting*)
  2. `ROUGH_CARVING` (*Rough Carving*)
  3. `FINE_DETAILING` (*Fine Detailing*)
  4. `POLISHING` (*Polishing*)
  5. `DISPATCH_READY` (*Dispatch Ready*)
* **Column Header:** Stage name, live order count pill, and `3px` stage accent bar.
* **Order Card Anatomy (Compact, Max 4 Data Lines):**
  * Line 1: `order_id` (`font-mono`) + relative time (`2m ago`)
  * Line 2: `deity_name` (`type-body-strong`) + `size_inches` (`24"`)
  * Line 3: `marble_type` (`text-secondary`)
  * Line 4: Assigned Karigar pill (`assigned_karigar` with artisan icon)
* **Interaction:** Clicking an Order Card opens the slide-over **Stage Audit Trail Drawer** displaying immutable `artisan_stage_logs` (`from_stage` → `to_stage`, karigar, timestamp, and triggering `voice_transcript`).

### 4.7 Marble Slab Inventory Table
* **Columns:** `Slab ID` (`font-mono`), `Marble Grade`, `Dimensions (H × W × D in)`, `Rate / Sq. Ft. (₹)`, and `Status` badge (`AVAILABLE`, `RESERVED`, `CONSUMED`).
* **Row Rules:** `44px` minimum row height for touch/click clarity; `CONSUMED` rows render at `55%` opacity so `AVAILABLE` stock stands out immediately. When a slab is matched by `check_slab_inventory` during conversation, highlight the matching row with a subtle `voice-live` tint for `1.5s`.

### 4.8 Status Badges & Sample Prompt Chips
* **Status Badges:** Compact `22px` height, `4px` radius, `12%` semantic tint background, `1px` matching border (`30%` opacity), uppercase `11px` bold label + leading `6px` dot or `12px` icon. Never communicate state by color alone.
* **Sample Prompt Chips:** Interactive outlined cards (`surface-elevated`, `border-strong` on hover) displaying a mic icon + spoken Hinglish phrase. Clicking populates/triggers the query or guides the user on what to say.

---

## 5. Navigation & Forms

### 5.1 Navigation Architecture
* **Zero Multi-Page Routing:** Strictly one operational console (PRD Section 5). No left navigation rail, breadcrumbs, or nested settings pages.
* **Primary Navigation Controls:**
  1. **Header Controls:** Live Session toggle, Showroom/Workshop mode toggle, Role switcher.
  2. **Right Panel Tab Bar:** `Karigar Stage Board` (with total active order count) and `Marble Slab Inventory` (with available slab count). Uses standard `tablist` ARIA semantics with horizontal underline indicator (`2px solid voice-live`).
  3. **Contextual Inspection Drawer:** Right-edge slide-over (`400px` wide) for viewing an order's `artisan_stage_logs` audit history without navigating away from the live console.

### 5.2 Forms & Manual Fallback Inputs
ShilpVani is voice-first; forms exist strictly as fast correction and policy-fallback tools:
* **Customer Receipt Edit Form (Inline inside Active Quote Card):**
  * Fields: `Customer Name` (text), `WhatsApp Number` (E.164 `+91` prefixed numeric input).
  * Validation: Validate `+91` + 10 digits inline before enabling manual **Send / Retry WhatsApp**; display crisp inline error beneath the field without shifting card width.
  * Persistence Rule: Never clear user-typed fields if a backend save or WhatsApp dispatch fails.
* **Owner PIN Fallback Input (Inside Owner Approval Modal):**
  * 4-digit numeric input (`inputmode="numeric"`, masked dots with optional brief reveal toggle) paired with **Approve Discount**. Submitting an invalid PIN shows an inline `status-danger` message (*"Incorrect Owner PIN — discount remains pending"*) and keeps the modal open.
* **Inventory & Board Search/Filter Strip:**
  * Single compact search box (*"Filter by deity, karigar, slab ID..."*) + quick toggle chips (`Available Only`, `Makrana Albeta`, `Dungri`, `Vietnam White`). Filters apply instantaneously client-side with zero page reload.

### 5.3 UI Trust, Security & Role-Gating Controls
| Risk Zone | Operational Threat | UI / UX Countermeasure |
| :--- | :--- | :--- |
| **Input Surfaces (Speech & Customer Fields)** | Untrusted Hinglish transcripts or customer names containing script/markup | Render all `voice_transcript`, `customer_name`, and `deity_name` values strictly as escaped plain text; enforce strict E.164 pattern validation on `customer_phone`. |
| **Policy & Approval Gate** | Salesperson bypassing `> 5%` discount limit via UI manipulation | Lock manual **Approve** behind `Shop Owner` role context and optional 4-digit PIN; display authoritative server `approval_status` rather than optimistic client state. |
| **Ledger & WhatsApp Integrity** | Silent save failures or duplicate receipt sends on retry | Disable **Retry WhatsApp** while request is in-flight; keep ledger status (`Saved`) visually distinct from WhatsApp delivery status (`DELIVERY_FAILED`). |
| **Role Context Visibility** | Accidental admin action in shared showroom terminal | Keep active role badge persistently visible in the top header; clearly label owner-gated actions with a lock indicator when viewed as Salesperson or Supervisor. |

---

## 6. Loading, Empty & Error States

Every asynchronous boundary defined in PRD Section 9 has a prescribed visual behavior:

| State Category | Scenario | Prescribed Visual & Behavioral Treatment |
| :--- | :--- | :--- |
| **Loading** | **Session Initialization** | Disable Start/Stop mic button; display spinning indicator inside button + status label *"Connecting to ShilpVani Voice Engine..."* until both WebSocket and Gemini Live confirm ready. |
| **Loading** | **Tool Execution (`NON_BLOCKING` / `BLOCKING`)** | Insert an inline shimmer pill inside the transcript stream (e.g., *"Checking Makrana inventory..."*). Never block reading the board or quote card for `NON_BLOCKING` tools. |
| **Loading** | **Initial Board / Inventory Load** | Render fixed-geometry skeleton placeholders matching Kanban card (`96px` height) and table row (`44px` height) dimensions to eliminate layout shift. |
| **Empty** | **No Active Conversation** | Show centered welcome strip inside transcript well with **3 clickable Hinglish sample voice prompts** covering quoting, inventory check, and karigar stage update. |
| **Empty** | **No Active Quote** | Render muted dashed/subtle placeholder in Active Quote Card slot: *"No active quote — ask ShilpVani for a moorti rate to begin."* |
| **Empty** | **Empty Karigar Stage Column** | Preserve full column width and header; display centered muted label *"No idols in this stage"* inside the column body. |
| **Empty** | **Zero Matching Slabs** | Display *"No exact slab match in inventory"* inside the table container alongside a suggested fallback strip showing nearest available grade/size returned by the agent. |
| **Error** | **Microphone Permission Denied** | Disable live voice capture cleanly; show a persistent `status-danger` inline alert in the header/transcript with concise browser permission recovery steps. Board and inventory remain fully usable. |
| **Error** | **WebSocket / Gemini Live Disconnect** | Flush hung audio playback immediately (`<150 ms`); show persistent `status-warning` top strip *"Reconnecting voice link (Attempt X of 3)..."* during exponential backoff. After 3 failed attempts, transition to `status-danger` with a manual **Reconnect Voice** button. |
| **Error** | **WhatsApp API Failure** | Confirm ledger save visually (`Saved to Ledger` green badge) so data loss anxiety is avoided; set WhatsApp badge to `DELIVERY_FAILED` (`status-danger`) and display a **Retry WhatsApp** button directly on the Active Quote Card. |
| **Error** | **Owner Approval Timeout (30s) or Rejection** | Transition Quote Card and Overlay cleanly to `REJECTED` or `PENDING_OWNER`; block receipt dispatch; prompt salesperson verbally and visually (*"Approval declined or timed out — revise discount to 5% or below"*). |

---

## 7. Interactions & Animations

Motion in ShilpVani is strictly diagnostic and feedback-oriented—never ornamental.

* **Barge-In Interruption Cutoff (`<150 ms`):**
  * Upon receiving the server `interrupted` event, AI playback waveform bars snap to `0%` height within `100 ms` (`ease-out`) and switch tint from `voice-ai` (`#818CF8`) to `voice-live` (`#22D3EE`) to confirm the user now holds the floor.
* **Real-Time Data Synchronization (`<200 ms`):**
  * When `QUOTE_UPDATED`, `STAGE_UPDATED`, or `RECEIPT_SENT` arrives over WebSocket, the modified Active Quote Card or transitioned Karigar Order Card triggers a single `600 ms` border-highlight pulse (`voice-live` or `status-success` fading smoothly back to `border-subtle`).
* **Standard Timing Tokens:**
  * `duration-instant`: `100ms` (barge-in snap, button press feedback)
  * `duration-fast`: `150ms` (hover borders, tab underline slide, badge swap)
  * `duration-normal`: `220ms` (Owner Approval modal open, Audit Drawer slide-in)
  * Easing: `cubic-bezier(0.16, 1, 0.3, 1)` for entrances; `ease-out` for exits.
* **Reduced Motion (`prefers-reduced-motion: reduce`):**
  * Disable sliding transitions, border pulse animations, and multi-bar waveform oscillation. Replace waveform motion with a steady illuminated indicator ring/bar showing `LISTENING` vs. `SPEAKING` state, and use instant opacity fades (`0ms–100ms`) for modals and drawers.

---

## 8. Responsive Behavior

| Breakpoint | Hardware Context | Layout & Component Adaptation |
| :--- | :--- | :--- |
| **`>= 1280px` (Desktop / Showroom Counter)** | Countertop monitor or laptop | Locked `100dvh` 2-column split (`40%` Left Voice/Quote, `60%` Right Board/Inventory). All 5 Karigar Stage columns visible simultaneously side-by-side without horizontal scrolling. |
| **`1024px – 1279px` (Tablet Landscape / Workshop Stand)** | iPad/Android tablet mounted on workshop stand | Locked `100dvh` `42% / 58%` split. The 5-column Karigar Board enables horizontal snap-scrolling (`min-width: 220px` per column) or an optional **Compact Stage List** toggle so card text never squishes below `13px`. |
| **`< 1024px` (Tablet Portrait / Handheld Mobile)** | Handheld floor device | Single-column flow with sticky `64px` Top Voice Header and a sticky 3-tab mobile view switcher (`Voice & Quote` \| `Karigar Board` \| `Slabs`). Karigar Board stacks vertically as collapsible stage accordions (`BLOCK_CUTTING` → `DISPATCH_READY`) with active item counts. |

### Touch & Workshop Ergonomics
* **Minimum Target Size:** `44 × 44px` on desktop; `48 × 48px` on `< 1280px` touch devices for Start/Stop Mic, Tab buttons, Approve/Reject buttons, and Retry WhatsApp.
* **Safe Destructive Spacing:** Maintain at least `12px` separation between **Approve** and **Reject** controls in the Owner Approval Overlay to prevent mis-taps with dusty or hurried fingers.

---

## 9. Accessibility Requirements

* **Contrast Compliance (WCAG 2.1 AA+):**
  * Primary and secondary text tokens (`#F4F1EA` and `#A8B0C0`) against `#0B0D11`–`#191D26` maintain `>= 7:1` and `>= 4.5:1` contrast respectively.
  * Muted text (`#6E778A`) is restricted to non-critical metadata and timestamps (`>= 4.5:1` on `surface-canvas` / `surface-panel` or elevated to `#838D9F` where needed for small labels).
  * Interactive graphics, focus rings, and borders meet `>= 3:1` contrast.
* **Non-Color State Redundancy:** Every status (`AVAILABLE`, `RESERVED`, `CONSUMED`, `AUTO_APPROVED`, `PENDING_OWNER`, `DELIVERY_FAILED`, and all 5 carving stages) must combine color with explicit text labels and distinct iconography.
* **Screen Readers & ARIA Live Regions:**
  * Transcript container uses `aria-live="polite"` and `aria-relevant="additions"` so new spoken turns and completed tool results announce naturally without interrupting ongoing speech.
  * WebSocket disconnect banners and the blocking Owner Approval Modal use `aria-live="assertive"` (`role="alertdialog"` with `aria-modal="true"` and strict focus trapping when open).
* **Keyboard Accessibility:**
  * Logical `Tab` flow: Header Session Toggle → Mode/Role Controls → Sample Prompts / Transcript → Quote Card Actions → Right Panel Tabs → Filter Controls → Board/Table Items.
  * Visible `2px` `border-focus` ring on all focusable elements via `:focus-visible`.
  * `Escape` closes the non-blocking Order Audit Drawer; `Escape` must **never** auto-approve or silently dismiss an active `PENDING_OWNER` policy gate without explicit Reject/Cancel action.

---

## 10. Page-Level Layout Guidance

Because ShilpVani is intentionally designed as **one unified single-page operational console**, every screen state maps onto the same stable spatial structure:

### 10.1 Top Control & Live Voice Header (`64px` Fixed)
* **Left Cluster:** ShilpVani wordmark + subtle operational subtitle/environment badge (e.g., `SANDBOX` badge if WhatsApp mock mode is active).
* **Center Cluster (Primary Voice Anchor):** **Start / Stop Live Session** button + real-time audio waveform meter + dual connection badge (`WS` + `Gemini Live`). Positioned centrally so both showroom staff and workshop leads locate voice readiness immediately.
* **Right Cluster:** **Showroom / Workshop Mode** segmented toggle + **Role Context Selector** (`Salesperson` | `Supervisor` | `Shop Owner`).

### 10.2 Left Panel: Voice & Commercial Engine (`40%` Width)
* **Top Zone (Pinned, Non-Scrolling):** **Active Quote Summary Card**. Always visible so live barge-in price changes (`24"` → `30"`, `0%` → `10%` discount) update in place directly beneath the user's primary gaze without scrolling. Contains the **Retry WhatsApp** fallback action and inline customer phone editor when needed.
* **Bottom Zone (`flex: 1`, Independent Scroll):** **Live Conversation Transcript**. Auto-scrolls smoothly to the newest utterance (with a *"Jump to latest"* pill if the operator manually scrolls up to inspect an earlier quote). When empty, displays the **3 clickable Hinglish sample prompt chips**.

### 10.3 Right Panel: Workshop & Inventory Operations (`60%` Width)
* **Panel Header:** 2-Tab Bar (`Karigar Stage Board` | `Marble Slab Inventory`) + inline search input and quick grade/status filter chips.
* **Tab 1 — Karigar Stage Board:** 5 equal-width vertical columns (`BLOCK_CUTTING` → `ROUGH_CARVING` → `FINE_DETAILING` → `POLISHING` → `DISPATCH_READY`). Empty columns maintain full width with *"No idols in this stage"*. Clicking any order card opens the right-edge **Stage Audit Trail Drawer** showing `artisan_stage_logs`.
* **Tab 2 — Marble Slab Inventory:** Full-height sticky-header data table displaying `slab_id`, `marble_type`, `H × W × D` inches, `rate_per_sqft` (`₹`), and `status`. Available slabs appear at full contrast; consumed slabs dim to `55%` opacity.

### 10.4 Blocking Overlay: Owner Approval Gate
* Appears anchored cleanly over the center workspace whenever `request_owner_approval` fires (`discount_pct > 5%`).
* **Crucial Layout Rule:** Keep the Top Header's live voice waveform visible above or unblurred behind the overlay so the Shop Owner can visually verify that ShilpVani is actively listening for their spoken confirmation while the 30-second countdown runs. Provide the optional 4-digit Owner PIN + **Approve / Reject** fallback buttons at the bottom of the card.