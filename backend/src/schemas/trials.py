from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ModelVersionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=120, pattern=r"^[^\s/\\][^/\\]*$")
    run_id: UUID


class ModelVersionItem(BaseModel):
    id: UUID
    version_number: int
    name: str
    run_id: UUID
    registered_at: datetime
    stopped_at: datetime | None = None


class ModelVersionDetail(ModelVersionItem):
    registered_by: UUID | None = None
    stopped_by: UUID | None = None
    stop_report: dict[str, Any] | None = None


class ShiftInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    segment_id: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    version_id: UUID
    # The predicted window and segment maintenance cost are normally taken from
    # the approved run's released record for this segment; callers may override
    # them when dispatching a field order outside the released artifact.
    window_km: float | None = Field(default=None, ge=0, le=900)
    service_cost: float | None = Field(default=None, ge=1, le=8)
    trial: bool = False


class MeasurementInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    measured_km: float = Field(ge=0, le=900)


class StopIssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline_version_id: UUID | None = None


class ShiftItem(BaseModel):
    id: UUID
    segment_id: str
    trial: bool
    state: str
    original_version_id: UUID
    original_window_km: float
    current_version_id: UUID
    current_window_km: float
    service_cost: float
    started_version_id: UUID | None = None
    measured_km: float | None = None
    measured_at: datetime | None = None
    switched_at: datetime | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
