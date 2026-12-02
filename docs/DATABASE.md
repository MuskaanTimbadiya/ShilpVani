# Database Specification (`DATABASE.md`): ShilpVani

**Version:** 1.0  
**Sources of Truth:** `docs/PRD.md`, `ARCHITECTURE.md`  
**Scope:** Minimalist, ACID-Compliant Data Model for Showroom Quoting, Policy Gating, Inventory & Workshop Tracking

---

## 1. Database Technology

### 1.1 MVP Engine (v1.0): SQLite 3 with `aiosqlite`
For the single-shop operational console (`--max-instances=1` on Google Cloud Run), ShilpVani uses **SQLite** accessed asynchronously via `aiosqlite` behind a repository abstraction (`SQLiteRepository`).
* **Why SQLite for MVP:** Zero-configuration deployment, sub-millisecond in-container I/O (`<50 ms` inventory lookups during live Hinglish voice turns), full ACID transactions for order-and-slab commits, and single-container portability.
* **Required Runtime Pragmas (Executed on Connection Startup):**
  * `journal_mode = WAL` (Write-Ahead Logging allows concurrent dashboard reads alongside voice tool writes without lock blocking)
  * `foreign_keys = ON` (enforces referential integrity between slabs, orders, and stage logs)
  * `synchronous = NORMAL` (balances durability with low-latency WAL writes)
  * `busy_timeout = 5000` (prevents transient write-lock failures under concurrent REST + WebSocket tool calls)

### 1.2 Scale-Out Engine (v2.0+): Google Cloud Firestore (Native Mode)
When scaling beyond a single Cloud Run instance or supporting multiple showroom branches, `SQLiteRepository` swaps cleanly to `FirestoreRepository` without changing domain or AI tool logic:
* `marble_inventory` → Top-level collection (or `/shops/{shopId}/marble_inventory`)
* `moorti_orders` → Top-level collection (or `/shops/{shopId}/moorti_orders`)
* `artisan_stage_logs` → Append-only subcollection under each order (`/moorti_orders/{orderId}/stage_logs`)

### 1.3 Ephemeral Data Exclusion Rule
In-progress conversational quote drafts (during mid-sentence size or discount barge-in) are **not** stored in the database. They live exclusively in server-side `SessionPolicyState` in memory and are persisted to `moorti_orders` only when `finalize_order_and_receipt` passes all policy checks. Raw PCM audio streams are likewise ephemeral and never stored.

---

## 2. Tables & Columns

Only the three domain-required tables are modeled, matching `PRD.md` Section 7 and `ARCHITECTURE.md` Section 5.2.

### 2.1 `marble_inventory`
Stores physical marble blocks/slabs available for custom moorti carving and real-time quoting.

| Column | SQLite Type | Nullable | Default | Description & Format |
| :--- | :--- | :--- | :--- | :--- |
| `slab_id` | `TEXT` | No | — | Primary Key; workshop block identifier (e.g., `SLB-MAK-012`) |
| `marble_type` | `TEXT` | No | — | Marble grade (e.g., `Makrana Albeta`, `Makrana Dungri`, `Vietnam White`) |
| `height_inches` | `REAL` | No | — | Usable block height in inches |
| `width_inches` | `REAL` | No | — | Usable block width in inches |
| `depth_inches` | `REAL` | No | — | Usable block depth in inches |
| `rate_per_sqft` | `REAL` | No | — | Base workshop rate in INR per square foot |
| `status` | `TEXT` | No | `'AVAILABLE'` | Lifecycle state: `AVAILABLE`, `RESERVED`, `CONSUMED` |

### 2.2 `moorti_orders`
Stores confirmed custom moorti orders, policy approval states, current workshop stage, and WhatsApp receipt status.

| Column | SQLite Type | Nullable | Default | Description & Format |
| :--- | :--- | :--- | :--- | :--- |
| `order_id` | `TEXT` | No | — | Primary Key; human-readable order ID (e.g., `ORD-2026-104`) |
| `slab_id` | `TEXT` | Yes | `NULL` | Foreign Key → `marble_inventory.slab_id`; matched reserved slab |
| `customer_name` | `TEXT` | No | — | Customer full name (required at order commit) |
| `customer_phone` | `TEXT` | No | — | Customer WhatsApp number in E.164 format (`+91XXXXXXXXXX`) |
| `deity_name` | `TEXT` | No | — | Idol subject (e.g., `Radha-Krishna`, `Ganesha`, `Shiv Parivar`) |
| `size_inches` | `REAL` | No | — | Target moorti height in inches |
| `marble_type` | `TEXT` | No | — | Matched marble grade at time of quote |
| `quoted_amount` | `REAL` | No | — | Final deterministic INR total post-discount |
| `discount_pct` | `REAL` | No | `0.0` | Applied discount percentage (`0.0`–`100.0`) |
| `approval_status` | `TEXT` | No | `'AUTO_APPROVED'` | Policy outcome: `AUTO_APPROVED`, `PENDING_OWNER`, `OWNER_APPROVED`, `REJECTED` |
| `current_stage` | `TEXT` | No | `'BLOCK_CUTTING'` | Canonical stage: `BLOCK_CUTTING`, `ROUGH_CARVING`, `FINE_DETAILING`, `POLISHING`, `DISPATCH_READY` |
| `assigned_karigar` | `TEXT` | No | — | Currently assigned artisan name or ID |
| `receipt_status` | `TEXT` | No | `'NOT_SENT'` | Delivery state: `NOT_SENT`, `DISPATCHING`, `SENT`, `MOCK_SENT`, `DELIVERY_FAILED` |
| `updated_at` | `TEXT` | No | — | ISO-8601 UTC timestamp of last order or stage mutation |

### 2.3 `artisan_stage_logs`
Append-only audit trail recording every carving stage assignment and transition triggered by voice or supervisor action.

| Column | SQLite Type | Nullable | Default | Description & Format |
| :--- | :--- | :--- | :--- | :--- |
| `log_id` | `TEXT` | No | — | Primary Key; unique log identifier (UUID/ULID) |
| `order_id` | `TEXT` | No | — | Foreign Key → `moorti_orders.order_id` |
| `karigar_name` | `TEXT` | No | — | Artisan assigned for the target stage |
| `from_stage` | `TEXT` | Yes | `NULL` | Previous carving stage (`NULL` on initial order creation) |
| `to_stage` | `TEXT` | No | — | New canonical carving stage |
| `voice_transcript` | `TEXT` | No | — | Verbatim Hinglish command or system fallback note triggering the change |
| `timestamp` | `TEXT` | No | — | ISO-8601 UTC timestamp when transition was committed |

---

## 3. Primary & Foreign Keys

| Table | Key Type | Column(s) | References | Referential Action & Rationale |
| :--- | :--- | :--- | :--- | :--- |
| `marble_inventory` | Primary Key | `slab_id` | — | Uniquely identifies each physical marble block. |
| `moorti_orders` | Primary Key | `order_id` | — | Uniquely identifies each committed custom moorti order. |
| `moorti_orders` | Foreign Key | `slab_id` | `marble_inventory(slab_id)` | `ON DELETE RESTRICT`, `ON UPDATE CASCADE` — prevents deleting a slab referenced by an active/historical order. |
| `artisan_stage_logs` | Primary Key | `log_id` | — | Uniquely identifies each immutable stage transition event. |
| `artisan_stage_logs` | Foreign Key | `order_id` | `moorti_orders(order_id)` | `ON DELETE RESTRICT`, `ON UPDATE CASCADE` — preserves audit trail integrity; orders with stage logs cannot be hard-deleted. |

---

## 4. Relationships & ER Diagram

### 4.1 Relationship Summary
* **`marble_inventory` (1) → (0..N) `moorti_orders`:** A marble slab may remain unassigned (`0` orders) while `AVAILABLE`, be reserved for a single custom moorti (`1` order), or—for very large blocks carved into smaller idols—be linked across orders while tracking remaining block status. `slab_id` on `moorti_orders` is nullable only if an order is committed against custom-sourced stone not yet cataloged.
* **`moorti_orders` (1) → (1..N) `artisan_stage_logs`:** Every committed order receives an initial audit log (`from_stage = NULL`, `to_stage = 'BLOCK_CUTTING'`) atomically at creation and gains one new immutable log row per stage advancement.

### 4.2 Entity-Relationship Diagram

```mermaid
erDiagram
    marble_inventory ||--o{ moorti_orders : "reserved_for"
    moorti_orders ||--|{ artisan_stage_logs : "audited_by"

    marble_inventory {
        TEXT slab_id PK
        TEXT marble_type
        REAL height_inches
        REAL width_inches
        REAL depth_inches
        REAL rate_per_sqft
        TEXT status
    }

    moorti_orders {
        TEXT order_id PK
        TEXT slab_id FK
        TEXT customer_name
        TEXT customer_phone
        TEXT deity_name
        REAL size_inches
        TEXT marble_type
        REAL quoted_amount
        REAL discount_pct
        TEXT approval_status
        TEXT current_stage
        TEXT assigned_karigar
        TEXT receipt_status
        TEXT updated_at
    }

    artisan_stage_logs {
        TEXT log_id PK
        TEXT order_id FK
        TEXT karigar_name
        TEXT from_stage
        TEXT to_stage
        TEXT voice_transcript
        TEXT timestamp
    }
```

---

## 5. Constraints & Validation

Validation is enforced in two synchronized layers: **Pydantic v2 domain models** (before database access) and **SQLite `CHECK` constraints** (as the final persistence backstop).

### 5.1 Field & Domain Constraints
| Table | Constraint Rule | Enforcement Rationale |
| :--- | :--- | :--- |
| `marble_inventory` | `height_inches > 0 AND width_inches > 0 AND depth_inches > 0 AND rate_per_sqft > 0` | Prevents zero/negative dimensions or pricing rates from corrupting quote math. |
| `marble_inventory` | `status IN ('AVAILABLE', 'RESERVED', 'CONSUMED')` | Guarantees inventory state machine integrity. |
| `moorti_orders` | `size_inches > 0 AND quoted_amount >= 0` | Ensures valid idol dimensions and non-negative final INR totals. |
| `moorti_orders` | `discount_pct >= 0.0 AND discount_pct <= 100.0` | Bounds discount percentages to valid range. |
| `moorti_orders` | `approval_status IN ('AUTO_APPROVED', 'PENDING_OWNER', 'OWNER_APPROVED', 'REJECTED')` | Matches canonical PRD approval lifecycle. |
| `moorti_orders` | `current_stage IN ('BLOCK_CUTTING', 'ROUGH_CARVING', 'FINE_DETAILING', 'POLISHING', 'DISPATCH_READY')` | Restricts workshop tracking strictly to the 5 canonical carving stages. |
| `moorti_orders` | `receipt_status IN ('NOT_SENT', 'DISPATCHING', 'SENT', 'MOCK_SENT', 'DELIVERY_FAILED')` | Enables clean decoupling of ledger save vs. WhatsApp delivery retries. |
| `moorti_orders` | `length(trim(customer_name)) > 0` and `customer_phone` matches E.164 (`^\+[1-9]\d{7,14}$`) | Ensures committed orders always carry deliverable WhatsApp contact details. |
| `artisan_stage_logs` | `to_stage IN (...)` and `(from_stage IS NULL OR (from_stage IN (...) AND from_stage != to_stage))` | Prevents no-op self-transitions and enforces canonical stage names. |

### 5.2 Database-Level Policy Guardrail
To prevent application bugs from silently bypassing the `5%` margin threshold (`PRD.md` NFR-05):
* Enforce a `CHECK` constraint on `moorti_orders`: `(discount_pct <= 5.0) OR (approval_status != 'AUTO_APPROVED')`.
* Enforce at the repository commit boundary that no order may be inserted or reach `receipt_status = 'SENT'` unless `approval_status IN ('AUTO_APPROVED', 'OWNER_APPROVED')`.

### 5.3 Transaction Atomicity Rules
1. **Order Commit (`finalize_order_and_receipt`):** Runs inside one explicit database transaction:
   * Re-verifies the matched `marble_inventory` row is still `AVAILABLE` (if `slab_id` is specified).
   * Updates `marble_inventory.status` to `'RESERVED'`.
   * Inserts the `moorti_orders` record (`receipt_status = 'NOT_SENT'` or `'DISPATCHING'`).
   * Inserts the initial `artisan_stage_logs` entry (`from_stage = NULL`, `to_stage = 'BLOCK_CUTTING'`).
   * Commits before invoking Twilio WhatsApp API so external messaging failures never roll back or lose confirmed ledger records.
2. **Stage Transition (`update_karigar_stage`):** Runs inside one explicit transaction updating `moorti_orders.current_stage`, `assigned_karigar`, and `updated_at`, while inserting the new `artisan_stage_logs` row.

---

## 6. Indexes Based on Real Queries

Every index corresponds directly to a real query path defined in `PRD.md`, `Design.md`, and `ARCHITECTURE.md`. Primary keys already create implicit unique B-tree indexes and are not duplicated.

| Index Name | Table | Columns | Query / UI Surface Served |
| :--- | :--- | :--- | :--- |
| `idx_inventory_avail_grade_height` | `marble_inventory` | `(status, marble_type, height_inches)` | `check_slab_inventory` live voice lookup (`WHERE status = 'AVAILABLE' AND marble_type = ? AND height_inches >= ?`) and Inventory tab `Available Only` + grade filters (`<50 ms`). |
| `idx_orders_stage_updated` | `moorti_orders` | `(current_stage, updated_at DESC)` | `GET /api/v1/orders` hydrating the 5-column Karigar Stage Board sorted with most recently moved idols first. |
| `idx_orders_karigar_deity` | `moorti_orders` | `(assigned_karigar, deity_name)` | Voice stage lookup queries (*"which karigar is working on Ganesha?"*) and the console search filter strip. |
| `idx_stage_logs_order_ts` | `artisan_stage_logs` | `(order_id, timestamp DESC)` | `GET /api/v1/orders/{order_id}/logs` populating the Stage Audit Trail slide-over drawer in reverse chronological order. |

---

## 7. Ownership & Authorization

All database operations execute strictly inside the FastAPI backend (`SQLiteRepository`); browsers have zero direct database access. Permissions map to `PRD.md` Section 6 roles:

| Table / Operation | Showroom Salesperson | Workshop Supervisor | Shop Owner | Enforcement Mechanism |
| :--- | :--- | :--- | :--- | :--- |
| `marble_inventory` — Read | Allowed | Allowed | Allowed | Open to authenticated/active console session. |
| `marble_inventory` — Reserve (`AVAILABLE` → `RESERVED`) | Conditional (`<= 5%` or `OWNER_APPROVED`) | Denied | Allowed | Executed solely inside `finalize_order_and_receipt` transaction after `PolicyService` check. |
| `moorti_orders` — Insert (`finalize_order_and_receipt`) | Conditional (`<= 5%` or `OWNER_APPROVED`) | Denied | Allowed | Blocked in `PolicyService` unless server `SessionPolicyState` confirms approval. |
| `moorti_orders` — Approve `> 5%` Discount | Denied | Denied | **Allowed** | Requires active-session spoken confirmation or `SHOP_OWNER` role + verified `OWNER_PIN_HASH`. |
| `moorti_orders` — Edit Customer Name/Phone or Retry Receipt | Allowed | Denied | Allowed | Validated via `PATCH /customer` and `POST /retry-receipt`. |
| `moorti_orders` — Advance `current_stage` & `assigned_karigar` | Denied (View Only) | **Allowed** | **Allowed** | `WorkshopStageService` checks role context and sequential stage rules. |
| `artisan_stage_logs` — Read | Allowed | Allowed | Allowed | Read-only via `GET /api/v1/orders/{order_id}/logs`. |
| `artisan_stage_logs` — Insert | Denied | **Allowed** | **Allowed** | Written exclusively inside `finalize_order_and_receipt` or `update_karigar_stage` transactions. |
| `artisan_stage_logs` — Update / Delete | **Denied** | **Denied** | **Denied** | Strictly append-only; no update or delete methods exist in the repository layer. |

---

## 8. Row-Level Security (RLS)

### 8.1 MVP (v1.0 SQLite)
SQLite does not provide native row-level security policies. Because v1.0 serves a single showroom/workshop database behind a single-tenant FastAPI service:
* Row-level invariants are enforced in Python domain services and repository queries (`PolicyService`, `WorkshopStageService`) using explicit server-side session state (`SessionPolicyState`), bound `quote_hash` checks, and `WHERE status = 'AVAILABLE'` guards during slab reservation.

### 8.2 Future Multi-Tenant Scale-Out (v2.0+ Cloud Firestore)
When migrating to Cloud Firestore for multi-showroom deployments (`ARCHITECTURE.md` Section 6.2):
* Scope all documents beneath `/shops/{shopId}/...` (or enforce a mandatory `shop_id` field on every document).
* Enable Firebase Auth with Google Sign-In and custom claims (`shop_id`, `role`).
* Enforce Firestore Security Rules with zero insecure defaults (`allow read, write: if true` strictly forbidden):
  * Require `request.auth != null && request.auth.token.shop_id == shopId` on every match block.
  * Restrict `approval_status` transitions to `request.auth.token.role == 'owner'`.
  * Restrict `current_stage` mutations to `request.auth.token.role in ['supervisor', 'owner']`.
  * Enforce `allow update, delete: if false` on `artisan_stage_logs` to guarantee immutability at the database engine layer.

---

## 9. Sensitive-Data Handling

### 9.1 Data Classification
| Data Element | Storage Location | Sensitivity | Handling & Protection Rule |
| :--- | :--- | :--- | :--- |
| `customer_name`, `customer_phone` | `moorti_orders` | **PII (Personal)** | Validate E.164 phone format; strip `None`/`undefined` before writes; mask phone numbers in application logs (e.g., `+91******3210`). |
| `voice_transcript` | `artisan_stage_logs` | **Operational / Potential PII** | Store verbatim plain text only; render strictly as escaped text in React (`OWASP LLM05`) to neutralize injection attempts. |
| `GEMINI_API_KEY`, `TWILIO_AUTH_TOKEN`, `OWNER_PIN_HASH` | Secret Manager / Env Only | **Critical Secrets** | Never stored in SQLite/Firestore or frontend bundles; injected at runtime via Cloud Run Secret Manager. |
| Raw Audio (`16 kHz` / `24 kHz` PCM) | Memory / WebSocket Stream Only | **Transient Biometric/Audio** | Streamed ephemerally and discarded immediately; never persisted to disk or database. |

### 9.2 Query & Encryption Hygiene
* **Injection Defense:** 100% parameterized queries (`?` placeholders); zero dynamic SQL concatenation (`OWASP A03`).
* **Encryption:** Protected in transit via Cloud Run TLS/WSS and at rest via Google Cloud persistent storage / Firestore `AES-256` managed encryption.

---

## 10. Migration & Seed Strategy

### 10.1 Schema Migration Strategy (Zero-Bloat Versioning)
Avoid heavy ORM migration frameworks (e.g., SQLAlchemy + Alembic) for a 3-table MVP:
* **Startup DDL & `PRAGMA user_version`:** During FastAPI `lifespan` startup, `SQLiteRepository` executes idempotent table/index creation (`IF NOT EXISTS`) and inspects `PRAGMA user_version`.
* **Sequential Forward Migrations:** Schema changes increment `user_version` (`1 → 2 → ...`) and run discrete, transactional SQL migration steps only when `current_version < target_version`.
* **Scale-Out Readiness:** Keeping migrations isolated inside `sqlite_repo.py` keeps the `domain/` and `services/` layers database-agnostic for a future `FirestoreRepository` swap.

### 10.2 Idempotent Seed Strategy
* **Empty-Database Detection:** On startup, check `SELECT COUNT(*) FROM marble_inventory`. Seed data runs **only** when the table is empty (`count == 0`), guaranteeing existing showroom orders and inventory mutations are never overwritten on container restart.
* **Seed Dataset Coverage (Aligned with `PRD.md` Journeys A & B):**
  * **Marble Slabs (`8–12` rows):** Realistic `Makrana Albeta`, `Makrana Dungri`, and `Vietnam White` blocks spanning `18"` to `48"` heights, primarily `AVAILABLE` with `1–2` `RESERVED` / `CONSUMED` examples for UI contrast testing.
  * **Sample Moorti Orders (`5–7` rows):** At least one active order in each of the 5 canonical stages (`BLOCK_CUTTING` through `DISPATCH_READY`), including a `Ganesha` order in `FINE_DETAILING` to support Journey B out of the box.
  * **Initial Stage Logs:** Seed matching `artisan_stage_logs` entries for every seeded order so the Stage Audit Trail Drawer works immediately upon clicking any card.

---

## 11. Backup & Recovery Considerations

### 11.1 MVP Cloud Run Persistence Risk & Mitigation
Google Cloud Run container instances have ephemeral local filesystems that reset on redeployment or container recycling.
* **Persistent Storage Requirement:** For any pilot or production deployment using SQLite, mount a Cloud Run persistent volume (e.g., Filestore or GCS-backed persistent sync) for the `/data/shilpvani.db` directory, rather than relying on container-local ephemeral storage.
* **Consistent Backup Procedure:**
  1. Execute `PRAGMA wal_checkpoint(TRUNCATE)` or use SQLite's online backup API (`Connection.backup`) to produce a self-contained, consistent snapshot without stopping live showroom reads.
  2. Upload timestamped snapshots to a private Google Cloud Storage bucket with object versioning and lifecycle retention (e.g., `30` days daily backups).
* **Application-Level Failure Recovery:**
  * **WhatsApp Outage:** Orders commit atomically before Twilio dispatch; failed messages remain safely in `moorti_orders` (`receipt_status = 'DELIVERY_FAILED'`) and recover cleanly via `POST /api/v1/orders/{order_id}/retry-receipt`.
  * **Process Crash Mid-Quote:** Uncommitted conversational quotes stay in `SessionPolicyState` and never leave half-written rows in `moorti_orders` or orphaned `RESERVED` flags in `marble_inventory`.

### 11.2 Production Scale-Out Recovery (Firestore)
Upon adopting Cloud Firestore (`v2.0+`), enable automated daily managed exports to GCS alongside Firestore Point-in-Time Recovery (PITR) for minute-level recovery across all showrooms.
