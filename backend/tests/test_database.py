"""Integration tests for SQLite schema, indexes, constraints, seeding, and transactions."""

from pathlib import Path

import aiosqlite
import pytest

from backend.app.domain.models import (
    ApprovalStatus,
    ArtisanStageLog,
    CarvingStage,
    DomainError,
    MoortiOrder,
    ReceiptStatus,
    SlabStatus,
)
from backend.app.repositories.sqlite_repo import SQLiteRepository


async def test_schema_pragmas_indexes_and_idempotent_seeding(tmp_path: Path) -> None:
    """Verify WAL mode, user_version, 4 real-query indexes, and idempotent seeding."""
    db_path = tmp_path / "shilpvani_test.db"
    repo = SQLiteRepository(f"sqlite+aiosqlite:///{db_path}")
    await repo.initialize()

    assert await repo.ping() is True
    slabs, slab_total = await repo.list_inventory()
    orders, order_total = await repo.list_orders()
    assert slab_total == 10
    assert order_total == 5
    assert len(slabs) == 10
    assert len(orders) == 5

    # Verify WAL, user_version, and expected indexes directly in SQLite metadata.
    async with aiosqlite.connect(str(db_path)) as conn:
        async with conn.execute("PRAGMA journal_mode;") as cur:
            mode = (await cur.fetchone())[0]
        assert str(mode).lower() == "wal"

        async with conn.execute("PRAGMA user_version;") as cur:
            version = (await cur.fetchone())[0]
        assert version == 1

        async with conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index';"
        ) as cur:
            index_names = {row[0] for row in await cur.fetchall()}

    assert {
        "idx_inventory_avail_grade_height",
        "idx_orders_stage_updated",
        "idx_orders_karigar_deity",
        "idx_stage_logs_order_ts",
    }.issubset(index_names)

    # Re-initializing must not duplicate seed records.
    await repo.close()
    repo_again = SQLiteRepository(f"sqlite+aiosqlite:///{db_path}")
    await repo_again.initialize()
    _, slab_total_after = await repo_again.list_inventory()
    _, order_total_after = await repo_again.list_orders()
    assert slab_total_after == 10
    assert order_total_after == 5
    await repo_again.close()


async def test_atomic_order_commit_reserves_slab_and_blocks_double_booking(tmp_path: Path) -> None:
    """Verify commit_order_and_reserve_slab atomically reserves slab and writes stage log."""
    db_path = tmp_path / "atomic.db"
    repo = SQLiteRepository(f"sqlite+aiosqlite:///{db_path}")
    await repo.initialize()

    order = MoortiOrder(
        order_id="ORD-2026-901",
        slab_id="SLB-MAK-002",
        customer_name="Aarav Joshi",
        customer_phone="+919829055555",
        deity_name="Radha-Krishna",
        size_inches=30.0,
        marble_type="Makrana Albeta",
        quoted_amount=145000.0,
        discount_pct=5.0,
        approval_status=ApprovalStatus.AUTO_APPROVED,
        current_stage=CarvingStage.BLOCK_CUTTING,
        assigned_karigar="Mahesh Kumawat",
        receipt_status=ReceiptStatus.NOT_SENT,
        updated_at="2026-12-02T12:00:00Z",
    )
    initial_log = ArtisanStageLog(
        log_id="LOG-2026-901",
        order_id="ORD-2026-901",
        karigar_name="Mahesh Kumawat",
        from_stage=None,
        to_stage=CarvingStage.BLOCK_CUTTING,
        voice_transcript="30-inch Makrana Albeta Radha-Krishna confirm karo.",
        timestamp="2026-12-02T12:00:00Z",
    )

    saved = await repo.commit_order_and_reserve_slab(order=order, initial_log=initial_log)
    assert saved.order_id == "ORD-2026-901"

    slab = await repo.get_slab("SLB-MAK-002")
    assert slab is not None
    assert slab.status == SlabStatus.RESERVED

    logs, log_total = await repo.list_stage_logs(order_id="ORD-2026-901")
    assert log_total == 1
    assert logs[0].from_stage is None
    assert logs[0].to_stage == CarvingStage.BLOCK_CUTTING

    # Second attempt on same slab must fail cleanly with 409 without inserting second order.
    duplicate_order = order.model_copy(update={"order_id": "ORD-2026-902"})
    duplicate_log = initial_log.model_copy(
        update={"log_id": "LOG-2026-902", "order_id": "ORD-2026-902"}
    )
    with pytest.raises(DomainError) as exc_info:
        await repo.commit_order_and_reserve_slab(
            order=duplicate_order,
            initial_log=duplicate_log,
        )
    assert exc_info.value.error_code == "SLAB_UNAVAILABLE"
    assert await repo.get_order("ORD-2026-902") is None
    await repo.close()


async def test_db_check_constraint_blocks_unapproved_discount_over_5_percent(
    tmp_path: Path,
) -> None:
    """Ensure SQLite CHECK constraint enforces policy invariant at persistence layer."""
    db_path = tmp_path / "policy_check.db"
    repo = SQLiteRepository(f"sqlite+aiosqlite:///{db_path}")
    await repo.initialize()

    bad_order = MoortiOrder(
        order_id="ORD-2026-BAD",
        slab_id=None,
        customer_name="Test Buyer",
        customer_phone="+919829066666",
        deity_name="Ganesha",
        size_inches=24.0,
        marble_type="Makrana Albeta",
        quoted_amount=50000.0,
        discount_pct=10.0,
        approval_status=ApprovalStatus.AUTO_APPROVED,
        current_stage=CarvingStage.BLOCK_CUTTING,
        assigned_karigar="Ramu Karigar",
        receipt_status=ReceiptStatus.NOT_SENT,
        updated_at="2026-12-02T12:05:00Z",
    )
    bad_log = ArtisanStageLog(
        log_id="LOG-2026-BAD",
        order_id="ORD-2026-BAD",
        karigar_name="Ramu Karigar",
        from_stage=None,
        to_stage=CarvingStage.BLOCK_CUTTING,
        voice_transcript="Attempted bypass",
        timestamp="2026-12-02T12:05:00Z",
    )

    with pytest.raises(aiosqlite.IntegrityError):
        await repo.commit_order_and_reserve_slab(order=bad_order, initial_log=bad_log)
    await repo.close()


async def test_nearest_slab_alternatives_when_exact_match_missing(tmp_path: Path) -> None:
    """Verify find_matching_slabs returns nearest available blocks when exact match is absent."""
    db_path = tmp_path / "nearest.db"
    repo = SQLiteRepository(f"sqlite+aiosqlite:///{db_path}")
    await repo.initialize()

    exact, alts = await repo.find_matching_slabs(
        marble_type="Makrana Albeta",
        min_height_inches=60.0,
    )
    assert exact == []
    assert len(alts) > 0
    assert all(slab.status == SlabStatus.AVAILABLE for slab in alts)
    await repo.close()
