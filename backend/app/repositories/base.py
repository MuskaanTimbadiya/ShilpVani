"""Abstract repository protocols keeping domain services independent of SQLite/Firestore."""

from typing import Protocol

from backend.app.domain.models import (
    ApprovalStatus,
    ArtisanStageLog,
    CarvingStage,
    MarbleSlab,
    MoortiOrder,
    ReceiptStatus,
    SlabStatus,
)


class DatabaseRepository(Protocol):
    """Unified async persistence contract implemented by SQLiteRepository (and future Firestore)."""

    async def initialize(self) -> None:
        """Create schema, apply migrations, and load idempotent seed data."""

    async def close(self) -> None:
        """Close underlying database connections cleanly."""

    async def ping(self) -> bool:
        """Verify live database connectivity for readiness probes."""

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
        """Return paginated marble slabs matching optional filters plus total count."""

    async def find_matching_slabs(
        self,
        *,
        marble_type: str,
        min_height_inches: float,
    ) -> tuple[list[MarbleSlab], list[MarbleSlab]]:
        """Return (exact_matches, nearest_available_alternatives) for live quoting."""

    async def get_slab(self, slab_id: str) -> MarbleSlab | None:
        """Fetch a single marble slab by primary key."""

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
        """Return paginated moorti orders sorted by updated_at DESC plus total count."""

    async def get_order(self, order_id: str) -> MoortiOrder | None:
        """Fetch a single moorti order by primary key."""

    async def list_stage_logs(
        self,
        *,
        order_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ArtisanStageLog], int]:
        """Return paginated append-only stage logs for an order ordered newest-first."""

    async def commit_order_and_reserve_slab(
        self,
        *,
        order: MoortiOrder,
        initial_log: ArtisanStageLog,
    ) -> MoortiOrder:
        """Atomically reserve matched slab (if any), insert order, and insert initial stage log."""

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
        """Atomically advance order stage, update assigned karigar, and append audit log."""

    async def update_order_approval(
        self,
        *,
        order_id: str,
        approval_status: ApprovalStatus,
        updated_at: str,
    ) -> MoortiOrder:
        """Persist updated approval_status on an existing order."""

    async def update_order_customer(
        self,
        *,
        order_id: str,
        customer_name: str,
        customer_phone: str,
        updated_at: str,
    ) -> MoortiOrder:
        """Update customer contact details on an existing order."""

    async def update_order_receipt_status(
        self,
        *,
        order_id: str,
        receipt_status: ReceiptStatus,
        updated_at: str,
    ) -> MoortiOrder:
        """Update WhatsApp receipt delivery state independently of order commit."""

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
        """Persist a DPDP Act 2023 personal data deletion request."""
