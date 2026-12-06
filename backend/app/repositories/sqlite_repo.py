"""SQLite async repository implementing DATABASE.md schema, migrations, and atomic writes."""

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import aiosqlite

from backend.app.config import PROJECT_ROOT
from backend.app.domain.models import (
    ApprovalStatus,
    ArtisanStageLog,
    CarvingStage,
    DomainError,
    MarbleSlab,
    MoortiOrder,
    PaymentTerms,
    ReceiptStatus,
    SlabStatus,
    sanitize_payload,
)

SCHEMA_VERSION = 1
logger = logging.getLogger(__name__)

SCHEMA_V1_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS marble_inventory (
        slab_id TEXT PRIMARY KEY,
        marble_type TEXT NOT NULL,
        height_inches REAL NOT NULL CHECK (height_inches > 0),
        width_inches REAL NOT NULL CHECK (width_inches > 0),
        depth_inches REAL NOT NULL CHECK (depth_inches > 0),
        rate_per_sqft REAL NOT NULL CHECK (rate_per_sqft > 0),
        status TEXT NOT NULL DEFAULT 'AVAILABLE'
            CHECK (status IN ('AVAILABLE', 'RESERVED', 'CONSUMED'))
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS moorti_orders (
        order_id TEXT PRIMARY KEY,
        slab_id TEXT NULL REFERENCES marble_inventory(slab_id)
            ON DELETE RESTRICT ON UPDATE CASCADE,
        customer_name TEXT NOT NULL CHECK (length(trim(customer_name)) > 0),
        customer_phone TEXT NOT NULL
            CHECK (customer_phone GLOB '+[1-9]*' AND length(customer_phone) BETWEEN 9 AND 16),
        deity_name TEXT NOT NULL CHECK (length(trim(deity_name)) > 0),
        size_inches REAL NOT NULL CHECK (size_inches > 0),
        marble_type TEXT NOT NULL CHECK (length(trim(marble_type)) > 0),
        quoted_amount REAL NOT NULL CHECK (quoted_amount >= 0),
        discount_pct REAL NOT NULL DEFAULT 0.0
            CHECK (discount_pct >= 0.0 AND discount_pct <= 100.0),
        approval_status TEXT NOT NULL DEFAULT 'AUTO_APPROVED'
            CHECK (approval_status IN (
                'AUTO_APPROVED', 'PENDING_OWNER', 'OWNER_APPROVED', 'REJECTED'
            )),
        current_stage TEXT NOT NULL DEFAULT 'BLOCK_CUTTING'
            CHECK (current_stage IN (
                'BLOCK_CUTTING', 'ROUGH_CARVING', 'FINE_DETAILING', 'POLISHING', 'DISPATCH_READY'
            )),
        assigned_karigar TEXT NOT NULL CHECK (length(trim(assigned_karigar)) > 0),
        receipt_status TEXT NOT NULL DEFAULT 'NOT_SENT'
            CHECK (receipt_status IN (
                'NOT_SENT', 'DISPATCHING', 'SENT', 'MOCK_SENT', 'DELIVERY_FAILED'
            )),
        updated_at TEXT NOT NULL,
        CHECK ((discount_pct <= 5.0) OR (approval_status != 'AUTO_APPROVED'))
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS artisan_stage_logs (
        log_id TEXT PRIMARY KEY,
        order_id TEXT NOT NULL REFERENCES moorti_orders(order_id)
            ON DELETE RESTRICT ON UPDATE CASCADE,
        karigar_name TEXT NOT NULL CHECK (length(trim(karigar_name)) > 0),
        from_stage TEXT NULL
            CHECK (from_stage IS NULL OR from_stage IN (
                'BLOCK_CUTTING', 'ROUGH_CARVING', 'FINE_DETAILING', 'POLISHING', 'DISPATCH_READY'
            )),
        to_stage TEXT NOT NULL
            CHECK (to_stage IN (
                'BLOCK_CUTTING', 'ROUGH_CARVING', 'FINE_DETAILING', 'POLISHING', 'DISPATCH_READY'
            )),
        voice_transcript TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        CHECK (from_stage IS NULL OR from_stage != to_stage)
    );
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_inventory_avail_grade_height
        ON marble_inventory (status, marble_type, height_inches);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_orders_stage_updated
        ON moorti_orders (current_stage, updated_at DESC);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_orders_karigar_deity
        ON moorti_orders (assigned_karigar, deity_name);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_stage_logs_order_ts
        ON artisan_stage_logs (order_id, timestamp DESC);
    """,
    """
    CREATE TABLE IF NOT EXISTS data_deletion_requests (
        request_id TEXT PRIMARY KEY,
        requester_name TEXT NOT NULL CHECK (length(trim(requester_name)) > 0),
        contact TEXT NOT NULL CHECK (length(trim(contact)) > 0),
        order_id TEXT NULL,
        reason TEXT NULL,
        consent_confirmed INTEGER NOT NULL CHECK (consent_confirmed IN (0, 1)),
        status TEXT NOT NULL DEFAULT 'RECEIVED' CHECK (status IN ('RECEIVED')),
        recorded_at TEXT NOT NULL
    );
    """,
)

SEED_SLABS: tuple[tuple[Any, ...], ...] = (
    ("SLB-MAK-001", "Makrana Albeta", 24.0, 16.0, 14.0, 2400.0, "AVAILABLE"),
    ("SLB-MAK-002", "Makrana Albeta", 30.0, 20.0, 16.0, 2650.0, "AVAILABLE"),
    ("SLB-MAK-003", "Makrana Albeta", 36.0, 24.0, 18.0, 2900.0, "AVAILABLE"),
    ("SLB-MAK-004", "Makrana Albeta", 48.0, 30.0, 22.0, 3200.0, "RESERVED"),
    ("SLB-DUN-001", "Makrana Dungri", 24.0, 16.0, 14.0, 1650.0, "AVAILABLE"),
    ("SLB-DUN-002", "Makrana Dungri", 30.0, 18.0, 15.0, 1750.0, "AVAILABLE"),
    ("SLB-DUN-003", "Makrana Dungri", 36.0, 22.0, 18.0, 1900.0, "CONSUMED"),
    ("SLB-VIE-001", "Vietnam White", 18.0, 12.0, 10.0, 1400.0, "AVAILABLE"),
    ("SLB-VIE-002", "Vietnam White", 24.0, 16.0, 12.0, 1550.0, "AVAILABLE"),
    ("SLB-VIE-003", "Vietnam White", 36.0, 24.0, 18.0, 1850.0, "AVAILABLE"),
)

SEED_ORDERS: tuple[tuple[Any, ...], ...] = (
    (
        "ORD-2026-101",
        "SLB-MAK-004",
        "Raghavendra Sharma",
        "+919829011223",
        "Shiv Parivar",
        48.0,
        "Makrana Albeta",
        245000.0,
        5.0,
        "AUTO_APPROVED",
        "BLOCK_CUTTING",
        "Mahesh Kumawat",
        "SENT",
        "2026-11-28T09:15:00Z",
    ),
    (
        "ORD-2026-102",
        None,
        "Ananya Agarwal",
        "+919829044556",
        "Durga Maa",
        30.0,
        "Makrana Dungri",
        92000.0,
        4.0,
        "AUTO_APPROVED",
        "ROUGH_CARVING",
        "Suresh Jangid",
        "SENT",
        "2026-11-29T11:40:00Z",
    ),
    (
        "ORD-2026-103",
        None,
        "Vikramaditya Mehta",
        "+919829077889",
        "Ganesha",
        24.0,
        "Makrana Albeta",
        78500.0,
        8.0,
        "OWNER_APPROVED",
        "FINE_DETAILING",
        "Ramu Karigar",
        "SENT",
        "2026-11-30T14:20:00Z",
    ),
    (
        "ORD-2026-104",
        None,
        "Meenakshi Iyer",
        "+919829099001",
        "Radha-Krishna",
        30.0,
        "Vietnam White",
        118000.0,
        5.0,
        "AUTO_APPROVED",
        "POLISHING",
        "Gopal Sharma",
        "MOCK_SENT",
        "2026-12-01T10:05:00Z",
    ),
    (
        "ORD-2026-105",
        None,
        "Devendra Singhania",
        "+919829033445",
        "Ram Darbar",
        36.0,
        "Makrana Albeta",
        186000.0,
        10.0,
        "OWNER_APPROVED",
        "DISPATCH_READY",
        "Kailash Suthar",
        "SENT",
        "2026-12-01T17:30:00Z",
    ),
)

SEED_LOGS: tuple[tuple[Any, ...], ...] = (
    (
        "LOG-2026-001",
        "ORD-2026-101",
        "Mahesh Kumawat",
        None,
        "BLOCK_CUTTING",
        "48-inch Makrana Albeta Shiv Parivar order finalize karo Mahesh ke paas.",
        "2026-11-28T09:15:00Z",
    ),
    (
        "LOG-2026-002",
        "ORD-2026-102",
        "Suresh Jangid",
        None,
        "BLOCK_CUTTING",
        "30-inch Dungri Durga Maa order block cutting mein daalo.",
        "2026-11-28T13:00:00Z",
    ),
    (
        "LOG-2026-003",
        "ORD-2026-102",
        "Suresh Jangid",
        "BLOCK_CUTTING",
        "ROUGH_CARVING",
        "Durga Maa order ko rough carving pe Suresh Jangid ko assign karo.",
        "2026-11-29T11:40:00Z",
    ),
    (
        "LOG-2026-004",
        "ORD-2026-103",
        "Ramu Karigar",
        "ROUGH_CARVING",
        "FINE_DETAILING",
        "Ganesha order ko fine detailing ke liye Ramu karigar ke paas bhejo.",
        "2026-11-30T14:20:00Z",
    ),
    (
        "LOG-2026-005",
        "ORD-2026-104",
        "Gopal Sharma",
        "FINE_DETAILING",
        "POLISHING",
        "Radha-Krishna Vietnam White ko polishing stage pe Gopal ko do.",
        "2026-12-01T10:05:00Z",
    ),
    (
        "LOG-2026-006",
        "ORD-2026-105",
        "Kailash Suthar",
        "POLISHING",
        "DISPATCH_READY",
        "Ram Darbar polishing complete, dispatch ready mark karo.",
        "2026-12-01T17:30:00Z",
    ),
)


def resolve_sqlite_path(database_url: str) -> str:
    """Convert SQLAlchemy-style sqlite+aiosqlite URL into a filesystem path or :memory:."""
    prefix = "sqlite+aiosqlite:///"
    alt_prefix = "sqlite:///"
    if database_url.startswith(prefix):
        raw = database_url[len(prefix) :]
    elif database_url.startswith(alt_prefix):
        raw = database_url[len(alt_prefix) :]
    else:
        raw = database_url

    if raw in (":memory:", ""):
        return ":memory:"

    path = Path(raw)
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


class SQLiteRepository:
    """Async SQLite repository supporting WAL reads, migrations, and atomic commits."""

    def __init__(self, database_url: str) -> None:
        self._db_path = resolve_sqlite_path(database_url)
        self._conn: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    def _require_conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("SQLiteRepository has not been initialized.")
        return self._conn

    async def initialize(self) -> None:
        """Open SQLite connection, apply pragmas, migrate schema, and seed if empty."""
        if self._conn is not None:
            return
        conn = await aiosqlite.connect(self._db_path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys = ON;")
        if self._db_path != ":memory:":
            await conn.execute("PRAGMA journal_mode = WAL;")
        await conn.execute("PRAGMA synchronous = NORMAL;")
        await conn.execute("PRAGMA busy_timeout = 5000;")

        self._conn = conn
        await self._apply_migrations()
        await self._seed_if_empty()

    async def close(self) -> None:
        """Close the underlying SQLite connection."""
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def ping(self) -> bool:
        """Return True if database responds to a lightweight SELECT 1 query."""
        try:
            conn = self._require_conn()
            async with conn.execute("SELECT 1;") as cursor:
                row = await cursor.fetchone()
            return row is not None and row[0] == 1
        except Exception:
            logger.warning("SQLite readiness ping failed", exc_info=True)
            return False

    async def _apply_migrations(self) -> None:
        conn = self._require_conn()
        async with self._write_lock:
            async with conn.execute("PRAGMA user_version;") as cursor:
                row = await cursor.fetchone()
            current_version = int(row[0]) if row else 0

            if current_version < SCHEMA_VERSION:
                await conn.execute("BEGIN IMMEDIATE;")
                try:
                    for stmt in SCHEMA_V1_STATEMENTS:
                        await conn.execute(stmt)
                    await conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
                    await conn.commit()
                except Exception:
                    logger.exception("SQLite schema migration failed; rolling back")
                    await conn.rollback()
                    raise

            # Ensure DPDP deletion audit table exists even on pre-seeded v1 databases.
            await conn.execute(SCHEMA_V1_STATEMENTS[-1])

            # Ensure custom-pricing & credit/udhaar columns exist without bumping user_version.
            async with conn.execute("PRAGMA table_info(moorti_orders);") as cur:
                existing_cols = {str(col["name"]) for col in await cur.fetchall()}

            additive_cols = (
                ("is_custom_pricing", "INTEGER NOT NULL DEFAULT 0"),
                ("payment_terms", "TEXT NOT NULL DEFAULT 'ADVANCE_ONLY'"),
                ("credit_days", "INTEGER NOT NULL DEFAULT 0"),
                ("approval_reasons", "TEXT NOT NULL DEFAULT '[]'"),
            )
            for col_name, col_def in additive_cols:
                if col_name not in existing_cols:
                    await conn.execute(
                        f"ALTER TABLE moorti_orders ADD COLUMN {col_name} {col_def};"
                    )

            await conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS trg_orders_enforce_policy_insert
                BEFORE INSERT ON moorti_orders
                WHEN (
                    NEW.is_custom_pricing = 1
                    OR NEW.payment_terms = 'CREDIT_UDHAAR'
                    OR NEW.credit_days > 0
                ) AND NEW.approval_status = 'AUTO_APPROVED'
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Custom pricing and credit/udhaar require Shop Owner approval'
                    );
                END;
                """
            )
            await conn.commit()

    async def record_data_deletion_request(
        self,
        *,
        request_id: str,
        requester_name: str,
        contact: str,
        order_id: str | None,
        reason: str | None,
        consent_confirmed: bool,
        recorded_at: str,
    ) -> None:
        conn = self._require_conn()
        async with self._write_lock:
            await conn.execute(
                """
                INSERT INTO data_deletion_requests (
                    request_id,
                    requester_name,
                    contact,
                    order_id,
                    reason,
                    consent_confirmed,
                    status,
                    recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    request_id,
                    requester_name,
                    contact,
                    order_id,
                    reason,
                    1 if consent_confirmed else 0,
                    "RECEIVED",
                    recorded_at,
                ),
            )
            await conn.commit()

    async def _seed_if_empty(self) -> None:
        conn = self._require_conn()
        async with self._write_lock:
            async with conn.execute("SELECT COUNT(*) FROM marble_inventory;") as cursor:
                row = await cursor.fetchone()
            if row and int(row[0]) > 0:
                return

            await conn.execute("BEGIN IMMEDIATE;")
            try:
                await conn.executemany(
                    """
                    INSERT INTO marble_inventory (
                        slab_id, marble_type, height_inches, width_inches,
                        depth_inches, rate_per_sqft, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    SEED_SLABS,
                )
                await conn.executemany(
                    """
                    INSERT INTO moorti_orders (
                        order_id, slab_id, customer_name, customer_phone, deity_name,
                        size_inches, marble_type, quoted_amount, discount_pct,
                        approval_status, current_stage, assigned_karigar,
                        receipt_status, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    SEED_ORDERS,
                )
                await conn.executemany(
                    """
                    INSERT INTO artisan_stage_logs (
                        log_id, order_id, karigar_name, from_stage,
                        to_stage, voice_transcript, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    SEED_LOGS,
                )
                await conn.commit()
            except Exception:
                logger.exception("SQLite initial seed failed; rolling back")
                await conn.rollback()
                raise

    @staticmethod
    def _row_to_slab(row: aiosqlite.Row) -> MarbleSlab:
        return MarbleSlab(
            slab_id=str(row["slab_id"]),
            marble_type=str(row["marble_type"]),
            height_inches=float(row["height_inches"]),
            width_inches=float(row["width_inches"]),
            depth_inches=float(row["depth_inches"]),
            rate_per_sqft=float(row["rate_per_sqft"]),
            status=SlabStatus(str(row["status"])),
        )

    @staticmethod
    def _row_to_order(row: aiosqlite.Row) -> MoortiOrder:
        row_keys = set(row.keys())
        raw_reasons = row["approval_reasons"] if "approval_reasons" in row_keys else "[]"
        try:
            parsed_reasons = json.loads(str(raw_reasons or "[]"))
            if not isinstance(parsed_reasons, list):
                parsed_reasons = []
        except ValueError:
            parsed_reasons = []
        return MoortiOrder(
            order_id=str(row["order_id"]),
            slab_id=str(row["slab_id"]) if row["slab_id"] is not None else None,
            customer_name=str(row["customer_name"]),
            customer_phone=str(row["customer_phone"]),
            deity_name=str(row["deity_name"]),
            size_inches=float(row["size_inches"]),
            marble_type=str(row["marble_type"]),
            quoted_amount=float(row["quoted_amount"]),
            discount_pct=float(row["discount_pct"]),
            is_custom_pricing=(
                bool(row["is_custom_pricing"]) if "is_custom_pricing" in row_keys else False
            ),
            payment_terms=(
                PaymentTerms(str(row["payment_terms"]))
                if "payment_terms" in row_keys and row["payment_terms"]
                else PaymentTerms.ADVANCE_ONLY
            ),
            credit_days=(
                int(row["credit_days"])
                if "credit_days" in row_keys and row["credit_days"] is not None
                else 0
            ),
            approval_reasons=[str(r) for r in parsed_reasons],
            approval_status=ApprovalStatus(str(row["approval_status"])),
            current_stage=CarvingStage(str(row["current_stage"])),
            assigned_karigar=str(row["assigned_karigar"]),
            receipt_status=ReceiptStatus(str(row["receipt_status"])),
            updated_at=str(row["updated_at"]),
        )

    @staticmethod
    def _row_to_log(row: aiosqlite.Row) -> ArtisanStageLog:
        return ArtisanStageLog(
            log_id=str(row["log_id"]),
            order_id=str(row["order_id"]),
            karigar_name=str(row["karigar_name"]),
            from_stage=(
                CarvingStage(str(row["from_stage"]))
                if row["from_stage"] is not None
                else None
            ),
            to_stage=CarvingStage(str(row["to_stage"])),
            voice_transcript=str(row["voice_transcript"]),
            timestamp=str(row["timestamp"]),
        )

    async def list_inventory(
        self,
        *,
        status: SlabStatus | None = None,
        marble_type: str | None = None,
        min_height: float | None = None,
        q: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[MarbleSlab], int]:
        conn = self._require_conn()
        clauses: list[str] = []
        params: list[Any] = []

        if status is not None:
            clauses.append("status = ?")
            params.append(status.value)
        if marble_type is not None and marble_type.strip():
            clauses.append("LOWER(marble_type) = LOWER(?)")
            params.append(marble_type.strip())
        if min_height is not None:
            clauses.append("height_inches >= ?")
            params.append(min_height)
        if q is not None and q.strip():
            pattern = f"%{q.strip()}%"
            clauses.append("(slab_id LIKE ? OR marble_type LIKE ?)")
            params.extend([pattern, pattern])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        async with conn.execute(
            f"SELECT COUNT(*) FROM marble_inventory {where_sql};",
            tuple(params),
        ) as count_cur:
            count_row = await count_cur.fetchone()
        total = int(count_row[0]) if count_row else 0

        query_params = [*params, limit, offset]
        async with conn.execute(
            f"""
            SELECT slab_id, marble_type, height_inches, width_inches,
                   depth_inches, rate_per_sqft, status
            FROM marble_inventory
            {where_sql}
            ORDER BY
                CASE status
                    WHEN 'AVAILABLE' THEN 0
                    WHEN 'RESERVED' THEN 1
                    ELSE 2
                END ASC,
                marble_type ASC,
                height_inches DESC
            LIMIT ? OFFSET ?;
            """,
            tuple(query_params),
        ) as cur:
            rows = await cur.fetchall()
        return [self._row_to_slab(row) for row in rows], total

    async def find_matching_slabs(
        self,
        *,
        marble_type: str,
        min_height_inches: float,
    ) -> tuple[list[MarbleSlab], list[MarbleSlab]]:
        conn = self._require_conn()
        grade = marble_type.strip()
        async with conn.execute(
            """
            SELECT slab_id, marble_type, height_inches, width_inches,
                   depth_inches, rate_per_sqft, status
            FROM marble_inventory
            WHERE status = 'AVAILABLE'
              AND LOWER(marble_type) = LOWER(?)
              AND height_inches >= ?
            ORDER BY height_inches ASC, rate_per_sqft ASC;
            """,
            (grade, min_height_inches),
        ) as cur:
            exact_rows = await cur.fetchall()
        exact = [self._row_to_slab(row) for row in exact_rows]
        if exact:
            return exact, []

        # Nearest available alternatives ordered by height proximity and matching grade priority.
        async with conn.execute(
            """
            SELECT slab_id, marble_type, height_inches, width_inches,
                   depth_inches, rate_per_sqft, status
            FROM marble_inventory
            WHERE status = 'AVAILABLE'
            ORDER BY
                CASE WHEN LOWER(marble_type) = LOWER(?) THEN 0 ELSE 1 END ASC,
                ABS(height_inches - ?) ASC,
                height_inches DESC
            LIMIT 3;
            """,
            (grade, min_height_inches),
        ) as alt_cur:
            alt_rows = await alt_cur.fetchall()
        return [], [self._row_to_slab(row) for row in alt_rows]

    async def get_slab(self, slab_id: str) -> MarbleSlab | None:
        conn = self._require_conn()
        async with conn.execute(
            """
            SELECT slab_id, marble_type, height_inches, width_inches,
                   depth_inches, rate_per_sqft, status
            FROM marble_inventory
            WHERE slab_id = ?;
            """,
            (slab_id,),
        ) as cur:
            row = await cur.fetchone()
        return self._row_to_slab(row) if row else None

    async def list_orders(
        self,
        *,
        stage: CarvingStage | None = None,
        karigar: str | None = None,
        approval_status: ApprovalStatus | None = None,
        q: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[MoortiOrder], int]:
        conn = self._require_conn()
        clauses: list[str] = []
        params: list[Any] = []

        if stage is not None:
            clauses.append("current_stage = ?")
            params.append(stage.value)
        if karigar is not None and karigar.strip():
            clauses.append("LOWER(assigned_karigar) LIKE LOWER(?)")
            params.append(f"%{karigar.strip()}%")
        if approval_status is not None:
            clauses.append("approval_status = ?")
            params.append(approval_status.value)
        if q is not None and q.strip():
            pattern = f"%{q.strip()}%"
            clauses.append(
                "(order_id LIKE ? OR deity_name LIKE ? OR "
                "assigned_karigar LIKE ? OR customer_name LIKE ?)"
            )
            params.extend([pattern, pattern, pattern, pattern])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        async with conn.execute(
            f"SELECT COUNT(*) FROM moorti_orders {where_sql};",
            tuple(params),
        ) as count_cur:
            count_row = await count_cur.fetchone()
        total = int(count_row[0]) if count_row else 0

        async with conn.execute(
            f"""
            SELECT order_id, slab_id, customer_name, customer_phone, deity_name,
                   size_inches, marble_type, quoted_amount, discount_pct,
                   is_custom_pricing, payment_terms, credit_days, approval_reasons,
                   approval_status, current_stage, assigned_karigar,
                   receipt_status, updated_at
            FROM moorti_orders
            {where_sql}
            ORDER BY updated_at DESC
            LIMIT ? OFFSET ?;
            """,
            tuple([*params, limit, offset]),
        ) as cur:
            rows = await cur.fetchall()
        return [self._row_to_order(row) for row in rows], total

    async def get_order(self, order_id: str) -> MoortiOrder | None:
        conn = self._require_conn()
        async with conn.execute(
            """
            SELECT order_id, slab_id, customer_name, customer_phone, deity_name,
                   size_inches, marble_type, quoted_amount, discount_pct,
                   is_custom_pricing, payment_terms, credit_days, approval_reasons,
                   approval_status, current_stage, assigned_karigar,
                   receipt_status, updated_at
            FROM moorti_orders
            WHERE order_id = ?;
            """,
            (order_id,),
        ) as cur:
            row = await cur.fetchone()
        return self._row_to_order(row) if row else None

    async def list_stage_logs(
        self,
        *,
        order_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ArtisanStageLog], int]:
        conn = self._require_conn()
        async with conn.execute(
            "SELECT COUNT(*) FROM artisan_stage_logs WHERE order_id = ?;",
            (order_id,),
        ) as count_cur:
            count_row = await count_cur.fetchone()
        total = int(count_row[0]) if count_row else 0

        async with conn.execute(
            """
            SELECT log_id, order_id, karigar_name, from_stage,
                   to_stage, voice_transcript, timestamp
            FROM artisan_stage_logs
            WHERE order_id = ?
            ORDER BY timestamp DESC
            LIMIT ? OFFSET ?;
            """,
            (order_id, limit, offset),
        ) as cur:
            rows = await cur.fetchall()
        return [self._row_to_log(row) for row in rows], total

    async def commit_order_and_reserve_slab(
        self,
        *,
        order: MoortiOrder,
        initial_log: ArtisanStageLog,
    ) -> MoortiOrder:
        conn = self._require_conn()
        clean_order = sanitize_payload(order.model_dump())
        clean_log = sanitize_payload(initial_log.model_dump())

        async with self._write_lock:
            await conn.execute("BEGIN IMMEDIATE;")
            try:
                if order.slab_id is not None:
                    async with conn.execute(
                        "SELECT status FROM marble_inventory WHERE slab_id = ?;",
                        (order.slab_id,),
                    ) as cur:
                        slab_row = await cur.fetchone()
                    if slab_row is None:
                        raise DomainError(
                            status_code=404,
                            error_code="SLAB_NOT_FOUND",
                            message=f"Marble slab {order.slab_id} was not found.",
                        )
                    if str(slab_row["status"]) != SlabStatus.AVAILABLE.value:
                        raise DomainError(
                            status_code=409,
                            error_code="SLAB_UNAVAILABLE",
                            message=f"Marble slab {order.slab_id} is no longer available.",
                        )
                    await conn.execute(
                        "UPDATE marble_inventory SET status = 'RESERVED' WHERE slab_id = ?;",
                        (order.slab_id,),
                    )

                await conn.execute(
                    """
                    INSERT INTO moorti_orders (
                        order_id, slab_id, customer_name, customer_phone, deity_name,
                        size_inches, marble_type, quoted_amount, discount_pct,
                        is_custom_pricing, payment_terms, credit_days, approval_reasons,
                        approval_status, current_stage, assigned_karigar,
                        receipt_status, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        clean_order["order_id"],
                        clean_order.get("slab_id"),
                        clean_order["customer_name"],
                        clean_order["customer_phone"],
                        clean_order["deity_name"],
                        clean_order["size_inches"],
                        clean_order["marble_type"],
                        clean_order["quoted_amount"],
                        clean_order["discount_pct"],
                        1 if clean_order.get("is_custom_pricing") else 0,
                        clean_order.get("payment_terms", PaymentTerms.ADVANCE_ONLY.value),
                        int(clean_order.get("credit_days", 0) or 0),
                        json.dumps(clean_order.get("approval_reasons", [])),
                        clean_order["approval_status"],
                        clean_order["current_stage"],
                        clean_order["assigned_karigar"],
                        clean_order["receipt_status"],
                        clean_order["updated_at"],
                    ),
                )
                await conn.execute(
                    """
                    INSERT INTO artisan_stage_logs (
                        log_id, order_id, karigar_name, from_stage,
                        to_stage, voice_transcript, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        clean_log["log_id"],
                        clean_log["order_id"],
                        clean_log["karigar_name"],
                        clean_log.get("from_stage"),
                        clean_log["to_stage"],
                        clean_log["voice_transcript"],
                        clean_log["timestamp"],
                    ),
                )
                await conn.commit()
            except DomainError:
                await conn.rollback()
                raise
            except Exception:
                logger.exception(
                    "SQLite commit_order_and_reserve_slab failed order=%s; rolling back",
                    order.order_id,
                )
                await conn.rollback()
                raise

        saved = await self.get_order(order.order_id)
        if saved is None:
            raise RuntimeError("Order insert succeeded but order could not be reloaded.")
        return saved

    async def update_order_stage_with_log(
        self,
        *,
        order_id: str,
        to_stage: CarvingStage,
        karigar_name: str,
        voice_transcript: str,
        updated_at: str,
        log_id: str,
    ) -> MoortiOrder:
        conn = self._require_conn()
        async with self._write_lock:
            await conn.execute("BEGIN IMMEDIATE;")
            try:
                async with conn.execute(
                    "SELECT current_stage FROM moorti_orders WHERE order_id = ?;",
                    (order_id,),
                ) as cur:
                    row = await cur.fetchone()
                if row is None:
                    raise DomainError(
                        status_code=404,
                        error_code="ORDER_NOT_FOUND",
                        message=f"Order {order_id} was not found.",
                    )
                from_stage = str(row["current_stage"])
                if from_stage == to_stage.value:
                    raise DomainError(
                        status_code=409,
                        error_code="INVALID_STAGE_TRANSITION",
                        message=f"Order {order_id} is already in {to_stage.value}.",
                    )

                await conn.execute(
                    """
                    UPDATE moorti_orders
                    SET current_stage = ?, assigned_karigar = ?, updated_at = ?
                    WHERE order_id = ?;
                    """,
                    (to_stage.value, karigar_name, updated_at, order_id),
                )
                await conn.execute(
                    """
                    INSERT INTO artisan_stage_logs (
                        log_id, order_id, karigar_name, from_stage,
                        to_stage, voice_transcript, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        log_id,
                        order_id,
                        karigar_name,
                        from_stage,
                        to_stage.value,
                        voice_transcript,
                        updated_at,
                    ),
                )
                await conn.commit()
            except DomainError:
                await conn.rollback()
                raise
            except Exception:
                logger.exception(
                    "SQLite update_order_stage_with_log failed order=%s; rolling back",
                    order_id,
                )
                await conn.rollback()
                raise

        updated = await self.get_order(order_id)
        if updated is None:
            raise RuntimeError("Stage update succeeded but order could not be reloaded.")
        return updated

    async def _execute_order_update(
        self,
        *,
        order_id: str,
        set_clause: str,
        params: tuple[Any, ...],
        action_label: str,
    ) -> MoortiOrder:
        """Execute a single-row parameterized update on moorti_orders inside an atomic tx."""
        conn = self._require_conn()
        async with self._write_lock:
            await conn.execute("BEGIN IMMEDIATE;")
            try:
                cur = await conn.execute(
                    f"UPDATE moorti_orders SET {set_clause} WHERE order_id = ?;",
                    (*params, order_id),
                )
                if cur.rowcount == 0:
                    raise DomainError(
                        status_code=404,
                        error_code="ORDER_NOT_FOUND",
                        message=f"Order {order_id} was not found.",
                    )
                await conn.commit()
            except DomainError:
                await conn.rollback()
                raise
            except Exception:
                logger.exception(
                    "SQLite update failed action=%s order=%s; rolling back",
                    action_label,
                    order_id,
                )
                await conn.rollback()
                raise
        updated = await self.get_order(order_id)
        if updated is None:
            raise RuntimeError(f"{action_label} succeeded but order could not be reloaded.")
        return updated

    async def update_order_approval(
        self,
        *,
        order_id: str,
        approval_status: ApprovalStatus,
        updated_at: str,
    ) -> MoortiOrder:
        return await self._execute_order_update(
            order_id=order_id,
            set_clause="approval_status = ?, updated_at = ?",
            params=(approval_status.value, updated_at),
            action_label="Order approval update",
        )

    async def update_order_customer(
        self,
        *,
        order_id: str,
        customer_name: str,
        customer_phone: str,
        updated_at: str,
    ) -> MoortiOrder:
        return await self._execute_order_update(
            order_id=order_id,
            set_clause="customer_name = ?, customer_phone = ?, updated_at = ?",
            params=(customer_name, customer_phone, updated_at),
            action_label="Customer update",
        )

    async def update_order_receipt_status(
        self,
        *,
        order_id: str,
        receipt_status: ReceiptStatus,
        updated_at: str,
    ) -> MoortiOrder:
        return await self._execute_order_update(
            order_id=order_id,
            set_clause="receipt_status = ?, updated_at = ?",
            params=(receipt_status.value, updated_at),
            action_label="Receipt status update",
        )
