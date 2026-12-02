"""Deterministic server-side execution router for Gemini Live function calls."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from backend.app.domain.models import (
    E164_PHONE_RE,
    ApprovalStatus,
    ArtisanStageLog,
    CarvingStage,
    DomainError,
    IntricacyTier,
    MoortiOrder,
    ReceiptStatus,
    clean_plain_text,
    utc_now_iso,
)
from backend.app.domain.policy import PolicyService
from backend.app.domain.quoting import QuotingService
from backend.app.domain.stages import WorkshopStageService
from backend.app.repositories.base import DatabaseRepository
from backend.app.services.session_manager import SessionManager, SessionPolicyState
from backend.app.services.whatsapp import WhatsAppService

EventEmitter = Callable[[str, dict[str, Any]], Awaitable[None]]


class ToolRouter:
    """Executes all 5 registered voice tools with strict DB and policy enforcement."""

    def __init__(
        self,
        *,
        repo: DatabaseRepository,
        quoting: QuotingService,
        policy: PolicyService,
        stages: WorkshopStageService,
        sessions: SessionManager,
        whatsapp: WhatsAppService,
    ) -> None:
        self._repo = repo
        self._quoting = quoting
        self._policy = policy
        self._stages = stages
        self._sessions = sessions
        self._whatsapp = whatsapp
        self._timeout_tasks: dict[str, asyncio.Task[None]] = {}
        self._finalizing_drafts: set[str] = set()

    def cancel_approval_timer(self, session_id: str) -> None:
        """Cancel any active 30-second approval timer for a session."""
        task = self._timeout_tasks.pop(session_id, None)
        if task and not task.done():
            task.cancel()

    def _schedule_approval_timeout(
        self,
        *,
        session: SessionPolicyState,
        draft_id: str,
        emit: EventEmitter,
    ) -> None:
        self.cancel_approval_timer(session.session_id)

        async def _timeout_worker() -> None:
            try:
                await asyncio.sleep(self._policy.approval_timeout_seconds)
                if (
                    session.active_draft is not None
                    and session.active_draft.draft_id == draft_id
                    and session.active_draft.approval_status == ApprovalStatus.PENDING_OWNER
                ):
                    session.pending_approval_draft_id = None
                    session.pending_approval_quote_hash = None
                    session.approval_expires_at = None
                    await emit(
                        "APPROVAL_RESOLVED",
                        {
                            "draft_id": draft_id,
                            "approval_status": ApprovalStatus.PENDING_OWNER.value,
                            "resolution_source": "TIMEOUT",
                        },
                    )
            except asyncio.CancelledError:
                return

        self._timeout_tasks[session.session_id] = asyncio.create_task(_timeout_worker())

    async def execute_tool(
        self,
        *,
        name: str,
        args: dict[str, Any],
        session: SessionPolicyState,
        emit: EventEmitter,
    ) -> dict[str, Any]:
        """Dispatch tool call, emit TOOL_EVENT badges, and return structured tool result."""
        await emit(
            "TOOL_EVENT",
            {
                "tool_name": name,
                "status": "RUNNING",
                "summary": f"Running {name}...",
            },
        )
        try:
            if name == "check_slab_inventory":
                result = await self._handle_check_slab_inventory(args, emit)
            elif name == "calculate_moorti_quote":
                result = await self._handle_calculate_quote(args, session, emit)
            elif name == "request_owner_approval":
                result = await self._handle_request_owner_approval(args, session, emit)
            elif name == "finalize_order_and_receipt":
                result = await self._handle_finalize_order(args, session, emit)
            elif name == "update_karigar_stage":
                result = await self._handle_update_stage(args, session, emit)
            else:
                raise DomainError(
                    status_code=400,
                    error_code="UNKNOWN_TOOL",
                    message=f"Unsupported tool call: {name}",
                )
            return result
        except DomainError as exc:
            await emit(
                "TOOL_EVENT",
                {
                    "tool_name": name,
                    "status": "FAILED",
                    "summary": exc.message,
                },
            )
            return {"ok": False, "error_code": exc.error_code, "message": exc.message}
        except Exception as exc:
            await emit(
                "TOOL_EVENT",
                {
                    "tool_name": name,
                    "status": "FAILED",
                    "summary": "Tool execution failed.",
                },
            )
            return {"ok": False, "error_code": "TOOL_EXECUTION_ERROR", "message": str(exc)}

    async def _handle_check_slab_inventory(
        self,
        args: dict[str, Any],
        emit: EventEmitter,
    ) -> dict[str, Any]:
        marble_type = clean_plain_text(str(args.get("marble_type", "")), "marble_type", 60)
        min_height = float(args.get("min_height_inches", 0))
        if min_height <= 0:
            raise DomainError(
                status_code=422,
                error_code="INVALID_DIMENSIONS",
                message="min_height_inches must be positive.",
            )

        exact, alternatives = await self._repo.find_matching_slabs(
            marble_type=marble_type,
            min_height_inches=min_height,
        )
        summary = (
            f"Matched {len(exact)} available {marble_type} slab(s)."
            if exact
            else f"No exact {marble_type} >= {min_height:.0f}\" slab; "
            f"found {len(alternatives)} nearest alternative(s)."
        )
        await emit(
            "TOOL_EVENT",
            {"tool_name": "check_slab_inventory", "status": "COMPLETED", "summary": summary},
        )
        return {
            "ok": True,
            "exact_matches": [s.model_dump() for s in exact],
            "nearest_alternatives": [s.model_dump() for s in alternatives],
        }

    async def _handle_calculate_quote(
        self,
        args: dict[str, Any],
        session: SessionPolicyState,
        emit: EventEmitter,
    ) -> dict[str, Any]:
        deity_name = clean_plain_text(str(args.get("deity_name", "")), "deity_name", 80)
        marble_type = clean_plain_text(str(args.get("marble_type", "")), "marble_type", 60)
        size_inches = float(args.get("size_inches", 0))
        discount_pct = float(args.get("discount_pct", 0.0))
        if size_inches <= 0 or not (0.0 <= discount_pct <= 100.0):
            raise DomainError(
                status_code=422,
                error_code="INVALID_QUOTE_PARAMETERS",
                message="size_inches must be > 0 and discount_pct between 0 and 100.",
            )

        raw_tier = str(args.get("intricacy_tier", "STANDARD")).strip().upper()
        tier = (
            IntricacyTier(raw_tier)
            if raw_tier in IntricacyTier.__members__
            else IntricacyTier.STANDARD
        )

        exact, _ = await self._repo.find_matching_slabs(
            marble_type=marble_type,
            min_height_inches=size_inches,
        )
        matched_slab = exact[0] if exact else None

        draft = self._quoting.calculate_quote(
            deity_name=deity_name,
            size_inches=size_inches,
            marble_type=marble_type,
            rate_per_sqft=matched_slab.rate_per_sqft if matched_slab else None,
            slab_id=matched_slab.slab_id if matched_slab else None,
            intricacy_tier=tier,
            discount_pct=discount_pct,
        )
        session.set_draft(draft)

        await emit(
            "QUOTE_UPDATED",
            {
                "draft_id": draft.draft_id,
                "order_id": None,
                "slab_id": draft.slab_id,
                "deity_name": draft.deity_name,
                "size_inches": draft.size_inches,
                "marble_type": draft.marble_type,
                "base_amount": draft.base_amount,
                "discount_pct": draft.discount_pct,
                "quoted_amount": draft.quoted_amount,
                "approval_status": draft.approval_status.value,
                "customer_name": draft.customer_name,
                "customer_phone": draft.customer_phone,
            },
        )
        await emit(
            "TOOL_EVENT",
            {
                "tool_name": "calculate_moorti_quote",
                "status": "COMPLETED",
                "summary": f"Quoted {draft.deity_name} ({draft.size_inches:.0f}\") "
                f"at {draft.discount_pct:.1f}% discount.",
            },
        )
        return {
            "ok": True,
            **draft.model_dump(),
            "requires_owner_approval": self._policy.requires_owner_approval(draft.discount_pct),
        }

    async def _handle_request_owner_approval(
        self,
        args: dict[str, Any],
        session: SessionPolicyState,
        emit: EventEmitter,
    ) -> dict[str, Any]:
        if session.active_draft is None:
            raise DomainError(
                status_code=404,
                error_code="NO_ACTIVE_DRAFT",
                message="Calculate a quote before requesting Shop Owner approval.",
            )
        draft = session.begin_approval_window(self._policy.approval_timeout_seconds)
        self._schedule_approval_timeout(session=session, draft_id=draft.draft_id, emit=emit)

        await emit(
            "APPROVAL_REQUIRED",
            {
                "draft_id": draft.draft_id,
                "deity_name": draft.deity_name,
                "size_inches": draft.size_inches,
                "marble_type": draft.marble_type,
                "requested_discount_pct": draft.discount_pct,
                "max_auto_discount_pct": self._policy.max_auto_discount_pct,
                "margin_impact_inr": draft.margin_impact_inr,
                "quoted_amount": draft.quoted_amount,
                "timeout_seconds": self._policy.approval_timeout_seconds,
                "quote_hash": draft.quote_hash,
                "reason": str(args.get("reason", "Customer requested higher discount.")),
            },
        )
        await emit(
            "TOOL_EVENT",
            {
                "tool_name": "request_owner_approval",
                "status": "BLOCKED",
                "summary": f"Waiting for Owner Approval ({draft.discount_pct:.1f}% discount)...",
            },
        )
        return {
            "ok": True,
            "status": "PENDING_OWNER",
            "draft_id": draft.draft_id,
            "requested_discount_pct": draft.discount_pct,
            "margin_impact_inr": draft.margin_impact_inr,
            "instruction": (
                "Ask the Shop Owner to confirm or reject this discount aloud, "
                "or approve with the 4-digit PIN on screen."
            ),
        }

    async def _handle_finalize_order(
        self,
        args: dict[str, Any],
        session: SessionPolicyState,
        emit: EventEmitter,
    ) -> dict[str, Any]:
        if session.active_draft is None:
            raise DomainError(
                status_code=404,
                error_code="NO_ACTIVE_DRAFT",
                message="No active quote draft found to finalize.",
            )
        draft = session.active_draft
        if draft.finalized_order_id is not None:
            raise DomainError(
                status_code=409,
                error_code="ORDER_ALREADY_FINALIZED",
                message=(
                    f"Quote draft {draft.draft_id} was already finalized as "
                    f"order {draft.finalized_order_id}."
                ),
            )
        if draft.draft_id in self._finalizing_drafts:
            raise DomainError(
                status_code=409,
                error_code="ORDER_FINALIZATION_IN_PROGRESS",
                message=f"Finalization is already in progress for draft {draft.draft_id}.",
            )

        self._policy.assert_order_can_finalize(draft=draft, role=session.role)

        customer_name = clean_plain_text(str(args.get("customer_name", "")), "customer_name", 100)
        customer_phone = str(args.get("customer_phone", "")).strip()

        if not E164_PHONE_RE.match(customer_phone):
            raise DomainError(
                status_code=422,
                error_code="INVALID_PHONE",
                message="customer_phone must use E.164 format (e.g., +919876543210).",
            )

        assigned_karigar = clean_plain_text(
            str(args.get("assigned_karigar") or "Mahesh Kumawat"),
            "assigned_karigar",
            80,
        )
        now_iso = utc_now_iso()
        order_id = f"ORD-{datetime.now(UTC).year}-{uuid.uuid4().hex[:5].upper()}"
        log_id = f"LOG-{uuid.uuid4().hex[:8].upper()}"

        order = MoortiOrder(
            order_id=order_id,
            slab_id=draft.slab_id,
            customer_name=customer_name,
            customer_phone=customer_phone,
            deity_name=draft.deity_name,
            size_inches=draft.size_inches,
            marble_type=draft.marble_type,
            quoted_amount=draft.quoted_amount,
            discount_pct=draft.discount_pct,
            approval_status=draft.approval_status,
            current_stage=CarvingStage.BLOCK_CUTTING,
            assigned_karigar=assigned_karigar,
            receipt_status=ReceiptStatus.DISPATCHING,
            updated_at=now_iso,
        )
        initial_log = ArtisanStageLog(
            log_id=log_id,
            order_id=order_id,
            karigar_name=assigned_karigar,
            from_stage=None,
            to_stage=CarvingStage.BLOCK_CUTTING,
            voice_transcript=(
                f"Order finalized for {customer_name} ({draft.deity_name}, "
                f"{draft.size_inches:.0f}\" {draft.marble_type})."
            ),
            timestamp=now_iso,
        )

        # Atomic DB commit BEFORE external Twilio call so order data is never lost.
        self._finalizing_drafts.add(draft.draft_id)
        try:
            saved = await self._repo.commit_order_and_reserve_slab(
                order=order,
                initial_log=initial_log,
            )
            draft.finalized_order_id = saved.order_id
        finally:
            self._finalizing_drafts.discard(draft.draft_id)
        self.cancel_approval_timer(session.session_id)

        await emit(
            "QUOTE_UPDATED",
            {
                "draft_id": draft.draft_id,
                "order_id": saved.order_id,
                "slab_id": saved.slab_id,
                "deity_name": saved.deity_name,
                "size_inches": saved.size_inches,
                "marble_type": saved.marble_type,
                "base_amount": draft.base_amount,
                "discount_pct": saved.discount_pct,
                "quoted_amount": saved.quoted_amount,
                "approval_status": saved.approval_status.value,
                "customer_name": saved.customer_name,
                "customer_phone": saved.customer_phone,
            },
        )
        await emit(
            "STAGE_UPDATED",
            {
                "order_id": saved.order_id,
                "deity_name": saved.deity_name,
                "size_inches": saved.size_inches,
                "marble_type": saved.marble_type,
                "from_stage": None,
                "to_stage": saved.current_stage.value,
                "assigned_karigar": saved.assigned_karigar,
                "updated_at": saved.updated_at,
            },
        )

        dispatch = await self._whatsapp.send_order_receipt(saved)
        updated_after_send = await self._repo.update_order_receipt_status(
            order_id=saved.order_id,
            receipt_status=dispatch.receipt_status,
            updated_at=utc_now_iso(),
        )
        await emit(
            "RECEIPT_STATUS",
            {
                "order_id": updated_after_send.order_id,
                "receipt_status": updated_after_send.receipt_status.value,
                "preview_text": dispatch.preview_text,
                "error_message": dispatch.error_message,
            },
        )
        await emit(
            "TOOL_EVENT",
            {
                "tool_name": "finalize_order_and_receipt",
                "status": "COMPLETED",
                "summary": (
                    f"Saved {saved.order_id}; receipt {updated_after_send.receipt_status.value}."
                ),
            },
        )
        return {
            "ok": True,
            "order_id": saved.order_id,
            "quoted_amount": saved.quoted_amount,
            "receipt_status": updated_after_send.receipt_status.value,
        }

    async def _handle_update_stage(
        self,
        args: dict[str, Any],
        session: SessionPolicyState,
        emit: EventEmitter,
    ) -> dict[str, Any]:
        order_ref = clean_plain_text(str(args.get("order_id", "")), "order_id", 60)
        raw_stage = str(args.get("to_stage", "")).strip().upper()
        try:
            target_stage = CarvingStage(raw_stage)
        except ValueError as exc:
            raise DomainError(
                status_code=422,
                error_code="INVALID_STAGE",
                message=f"Unknown carving stage: {raw_stage}",
            ) from exc

        karigar_name = clean_plain_text(str(args.get("karigar_name", "")), "karigar_name", 80)
        voice_transcript = clean_plain_text(
            str(args.get("voice_transcript") or f"Move {order_ref} to {target_stage.value}"),
            "voice_transcript",
            300,
        )

        order = await self._repo.get_order(order_ref)
        if order is None:
            # Allow deity lookup when supervisor refers to an active order by deity name.
            matches, _ = await self._repo.list_orders(q=order_ref, limit=5)
            order = matches[0] if matches else None
        if order is None:
            raise DomainError(
                status_code=404,
                error_code="ORDER_NOT_FOUND",
                message=f"Order matching '{order_ref}' was not found.",
            )

        self._stages.validate_transition(
            role=session.role,
            current_stage=order.current_stage,
            target_stage=target_stage,
        )

        now_iso = utc_now_iso()
        log_id = f"LOG-{uuid.uuid4().hex[:8].upper()}"
        updated = await self._repo.update_order_stage_with_log(
            order_id=order.order_id,
            to_stage=target_stage,
            karigar_name=karigar_name,
            voice_transcript=voice_transcript,
            updated_at=now_iso,
            log_id=log_id,
        )

        await emit(
            "STAGE_UPDATED",
            {
                "order_id": updated.order_id,
                "deity_name": updated.deity_name,
                "size_inches": updated.size_inches,
                "marble_type": updated.marble_type,
                "from_stage": order.current_stage.value,
                "to_stage": updated.current_stage.value,
                "assigned_karigar": updated.assigned_karigar,
                "updated_at": updated.updated_at,
            },
        )
        await emit(
            "TOOL_EVENT",
            {
                "tool_name": "update_karigar_stage",
                "status": "COMPLETED",
                "summary": f"{updated.order_id} → {updated.current_stage.value} ({karigar_name}).",
            },
        )
        return {
            "ok": True,
            "order_id": updated.order_id,
            "from_stage": order.current_stage.value,
            "to_stage": updated.current_stage.value,
            "assigned_karigar": updated.assigned_karigar,
        }
