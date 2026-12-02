"""Per-session policy state and single-flight dispatch locks."""

import asyncio
import time
import uuid
from dataclasses import dataclass, field

from backend.app.domain.models import (
    ApprovalStatus,
    ConsoleMode,
    DomainError,
    QuoteDraft,
    UserRole,
)


@dataclass
class SessionPolicyState:
    """Server-authoritative state bound to an individual console/WebSocket session."""

    session_id: str
    role: UserRole = UserRole.SALESPERSON
    mode: ConsoleMode = ConsoleMode.SHOWROOM
    expires_at_epoch: int = 0
    owner_pin_verified: bool = False
    active_draft: QuoteDraft | None = None
    pending_approval_draft_id: str | None = None
    pending_approval_quote_hash: str | None = None
    approval_expires_at: float | None = None
    created_at: float = field(default_factory=time.monotonic)

    def is_session_expired(self, *, now_epoch: int | None = None) -> bool:
        """Return True if the session's absolute TTL has elapsed."""
        if self.expires_at_epoch <= 0:
            return False
        now = now_epoch if now_epoch is not None else int(time.time())
        return now >= self.expires_at_epoch

    def update_context(
        self,
        *,
        role: UserRole | None = None,
        mode: ConsoleMode | None = None,
        owner_pin_verified: bool | None = None,
    ) -> None:
        """Update session role/mode server-side, revoking owner PIN verification on role drop."""
        if role is not None and role != self.role:
            self.role = role
            if role != UserRole.SHOP_OWNER:
                self.owner_pin_verified = False
        if mode is not None:
            self.mode = mode
        if owner_pin_verified is not None:
            self.owner_pin_verified = owner_pin_verified and self.role == UserRole.SHOP_OWNER

    def set_draft(self, new_draft: QuoteDraft) -> None:
        """Update active draft; clear any prior owner approval if quote_hash changed."""
        if (
            self.active_draft is not None
            and self.active_draft.quote_hash == new_draft.quote_hash
            and self.active_draft.approval_status == ApprovalStatus.OWNER_APPROVED
        ):
            new_draft.approval_status = ApprovalStatus.OWNER_APPROVED
        else:
            if (
                self.pending_approval_quote_hash is not None
                and self.pending_approval_quote_hash != new_draft.quote_hash
            ):
                self.pending_approval_draft_id = None
                self.pending_approval_quote_hash = None
                self.approval_expires_at = None
        self.active_draft = new_draft

    def begin_approval_window(self, timeout_seconds: int) -> QuoteDraft:
        """Mark the active draft as awaiting Shop Owner confirmation within timeout_seconds."""
        if self.active_draft is None:
            raise DomainError(
                status_code=404,
                error_code="NO_ACTIVE_DRAFT",
                message="No active quote draft found to approve.",
            )
        self.active_draft.approval_status = ApprovalStatus.PENDING_OWNER
        self.pending_approval_draft_id = self.active_draft.draft_id
        self.pending_approval_quote_hash = self.active_draft.quote_hash
        self.approval_expires_at = time.monotonic() + timeout_seconds
        return self.active_draft

    def is_approval_expired(self) -> bool:
        """Return True if an active approval window has exceeded its timeout."""
        if self.approval_expires_at is None:
            return False
        return time.monotonic() > self.approval_expires_at

    def resolve_approval(self, *, approved: bool, quote_hash: str | None = None) -> QuoteDraft:
        """Apply Owner approval or rejection to the active draft if quote_hash still matches."""
        if self.active_draft is None:
            raise DomainError(
                status_code=404,
                error_code="DRAFT_NOT_FOUND",
                message="No active quote draft exists for this session.",
            )
        if quote_hash and self.active_draft.quote_hash != quote_hash:
            raise DomainError(
                status_code=409,
                error_code="QUOTE_HASH_MISMATCH",
                message="Quote changed before approval completed.",
            )
        self.active_draft.approval_status = (
            ApprovalStatus.OWNER_APPROVED if approved else ApprovalStatus.REJECTED
        )
        self.pending_approval_draft_id = None
        self.pending_approval_quote_hash = None
        self.approval_expires_at = None
        return self.active_draft


class SessionManager:
    """Registry of active SessionPolicyState instances and receipt single-flight locks."""

    def __init__(self) -> None:
        self._sessions: dict[str, SessionPolicyState] = {}
        self._inflight_receipts: set[str] = set()
        self._lock = asyncio.Lock()

    def prune_expired(self, *, now_epoch: int | None = None) -> int:
        """Evict expired sessions from in-memory store to prevent unbounded growth."""
        now = now_epoch if now_epoch is not None else int(time.time())
        expired_ids = [
            sid
            for sid, state in self._sessions.items()
            if state.is_session_expired(now_epoch=now)
        ]
        for sid in expired_ids:
            self._sessions.pop(sid, None)
        return len(expired_ids)

    def create_session(
        self,
        *,
        session_id: str | None = None,
        role: UserRole = UserRole.SALESPERSON,
        mode: ConsoleMode = ConsoleMode.SHOWROOM,
        expires_at_epoch: int = 0,
        owner_pin_verified: bool = False,
    ) -> SessionPolicyState:
        self.prune_expired()
        sid = session_id or f"SES-{uuid.uuid4().hex[:10].upper()}"
        state = SessionPolicyState(
            session_id=sid,
            role=role,
            mode=mode,
            expires_at_epoch=expires_at_epoch,
            owner_pin_verified=owner_pin_verified and role == UserRole.SHOP_OWNER,
        )
        self._sessions[sid] = state
        return state

    def get_session(self, session_id: str) -> SessionPolicyState | None:
        return self._sessions.get(session_id)

    def find_session_by_draft(self, draft_id: str) -> SessionPolicyState | None:
        for state in self._sessions.values():
            if state.active_draft and state.active_draft.draft_id == draft_id:
                return state
        return None

    def remove_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    async def acquire_receipt_lock(self, order_id: str) -> bool:
        """Attempt to acquire single-flight lock for sending a WhatsApp receipt."""
        async with self._lock:
            if order_id in self._inflight_receipts:
                return False
            self._inflight_receipts.add(order_id)
            return True

    async def release_receipt_lock(self, order_id: str) -> None:
        async with self._lock:
            self._inflight_receipts.discard(order_id)
