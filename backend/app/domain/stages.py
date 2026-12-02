"""Canonical 5-stage carving workflow state machine and role validation."""

from backend.app.domain.models import CarvingStage, DomainError, UserRole

CANONICAL_STAGE_ORDER: tuple[CarvingStage, ...] = (
    CarvingStage.BLOCK_CUTTING,
    CarvingStage.ROUGH_CARVING,
    CarvingStage.FINE_DETAILING,
    CarvingStage.POLISHING,
    CarvingStage.DISPATCH_READY,
)

STAGE_INDEX: dict[CarvingStage, int] = {
    stage: idx for idx, stage in enumerate(CANONICAL_STAGE_ORDER)
}


class WorkshopStageService:
    """Enforces sequential carving stage transitions and supervisor/owner role checks."""

    def validate_transition(
        self,
        *,
        role: UserRole,
        current_stage: CarvingStage,
        target_stage: CarvingStage,
    ) -> None:
        """Verify operator role and strict sequential next-stage advancement."""
        if role not in (UserRole.SUPERVISOR, UserRole.SHOP_OWNER):
            raise DomainError(
                status_code=403,
                error_code="SUPERVISOR_ROLE_REQUIRED",
                message="Only Workshop Supervisors or Shop Owners can update karigar stages.",
            )

        current_idx = STAGE_INDEX[current_stage]
        target_idx = STAGE_INDEX[target_stage]

        if target_idx == current_idx:
            raise DomainError(
                status_code=409,
                error_code="INVALID_STAGE_TRANSITION",
                message=f"Order is already in {target_stage.value}.",
            )

        if target_idx != current_idx + 1:
            expected = (
                CANONICAL_STAGE_ORDER[current_idx + 1].value
                if current_idx + 1 < len(CANONICAL_STAGE_ORDER)
                else "NONE (already DISPATCH_READY)"
            )
            raise DomainError(
                status_code=409,
                error_code="INVALID_STAGE_TRANSITION",
                message=(
                    f"Cannot move directly from {current_stage.value} to {target_stage.value}. "
                    f"Next canonical stage is {expected}."
                ),
            )
