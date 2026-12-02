from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query

from src.cache import write_allowed
from src.enums import Role
from src.errors import Problem
from src.principal import current_user, require, require_any
from src.schemas.trials import (
    MeasurementInput,
    ModelVersionDetail,
    ModelVersionInput,
    ModelVersionItem,
    ShiftItem,
    ShiftInput,
    StopIssueInput,
)
from src.services import trials as trials_service


router = APIRouter(tags=["Dual-version trials"])


@router.post("/model-versions", response_model=ModelVersionItem, status_code=201)
def register_version(
    data: ModelVersionInput,
    user=Depends(require(Role.ANALYST)),
):
    if not write_allowed(f"version-register:{user['id']}", 30):
        raise Problem(429, "version_limited", "Version registration quota reached.")
    return trials_service.register_version(data, user["id"])


@router.get("/model-versions", response_model=list[ModelVersionItem])
def list_versions(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return trials_service.list_versions(limit, offset)


@router.get("/model-versions/{version_id}", response_model=ModelVersionDetail)
def get_version(version_id: UUID, _user=Depends(current_user)):
    return trials_service.get_version(version_id)


def _stop_issue(version_id: UUID, baseline_version_id, user):
    if not write_allowed(f"stop-issue:{user['id']}", 20):
        raise Problem(429, "stop_limited", "Stop-issue quota reached.")
    return trials_service.stop_issue(version_id, baseline_version_id, user["id"])


@router.post("/model-versions/{version_id}/stop-issue")
def stop_issue(
    version_id: UUID,
    data: StopIssueInput = Body(default_factory=StopIssueInput),
    user=Depends(require_any(Role.ANALYST, Role.REVIEWER)),
):
    return _stop_issue(version_id, data.baseline_version_id, user)


@router.post("/model-versions/{version_id}/stop")
def stop_version(
    version_id: UUID,
    data: StopIssueInput = Body(default_factory=StopIssueInput),
    user=Depends(require_any(Role.ANALYST, Role.REVIEWER)),
):
    # Short alias for the same idempotent stop-issue operation.
    return _stop_issue(version_id, data.baseline_version_id, user)


@router.post("/trial-shifts", response_model=ShiftItem, status_code=201)
def issue_shift(
    data: ShiftInput,
    user=Depends(require_any(Role.ANALYST, Role.REVIEWER)),
):
    if not write_allowed(f"shift-issue:{user['id']}", 120):
        raise Problem(429, "shift_limited", "Shift issuance quota reached.")
    return trials_service.issue_shift(data, user["id"])


@router.get("/trial-shifts", response_model=list[ShiftItem])
def list_shifts(
    segment_id: Annotated[str | None, Query(max_length=48)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return trials_service.list_shifts(segment_id, limit, offset)


@router.get("/trial-shifts/{shift_id}", response_model=ShiftItem)
def get_shift(shift_id: UUID, _user=Depends(current_user)):
    return trials_service.get_shift(shift_id)


@router.post("/trial-shifts/{shift_id}/start", response_model=ShiftItem)
def start_shift(
    shift_id: UUID,
    user=Depends(require_any(Role.ANALYST, Role.REVIEWER)),
):
    if not write_allowed(f"shift-transition:{user['id']}", 240):
        raise Problem(429, "shift_limited", "Shift transition quota reached.")
    return trials_service.start_shift(shift_id, user["id"])


@router.post("/trial-shifts/{shift_id}/measure", response_model=ShiftItem)
def measure_shift(
    shift_id: UUID,
    data: MeasurementInput,
    user=Depends(require_any(Role.ANALYST, Role.REVIEWER)),
):
    if not write_allowed(f"shift-transition:{user['id']}", 240):
        raise Problem(429, "shift_limited", "Shift transition quota reached.")
    return trials_service.measure_shift(shift_id, data, user["id"])


@router.post("/trial-shifts/{shift_id}/cancel", response_model=ShiftItem)
def cancel_shift(
    shift_id: UUID,
    user=Depends(require_any(Role.ANALYST, Role.REVIEWER)),
):
    if not write_allowed(f"shift-transition:{user['id']}", 240):
        raise Problem(429, "shift_limited", "Shift transition quota reached.")
    return trials_service.cancel_shift(shift_id, user["id"])
