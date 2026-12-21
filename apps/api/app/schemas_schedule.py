"""Schémy harmonogramu."""
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from .schemas import StrictModel
from .schemas_budget import CODE_PATTERN

Hours = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Pct = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]


class ActivityStatus(StrEnum):
    new = "new"
    ready = "ready"
    waiting_material = "waiting_material"
    in_progress = "in_progress"
    paused = "paused"
    review = "review"
    done = "done"
    approved = "approved"


class PhaseIn(StrictModel):
    name: str = Field(min_length=2, max_length=200)
    position: int = Field(0, ge=0, le=100000)


class PhaseUpdate(StrictModel):
    name: str | None = Field(None, min_length=2, max_length=200)
    position: int | None = Field(None, ge=0, le=100000)
    version: int


class Phase(BaseModel):
    id: UUID
    name: str
    position: int
    version: int


class ActivityIn(StrictModel):
    name: str = Field(min_length=2, max_length=200)
    code: str | None = Field(None, pattern=CODE_PATTERN)
    phase_id: UUID | None = None
    description: str | None = Field(None, max_length=5000)
    start_date: date
    end_date: date
    responsible_id: UUID | None = None
    team: str | None = Field(None, max_length=200)
    planned_hours: Hours | None = None
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    is_milestone: bool = False

    @model_validator(mode="after")
    def _dates(self):
        if self.end_date < self.start_date:
            raise ValueError("Koniec činnosti nemôže byť pred začiatkom.")
        if self.is_milestone and self.end_date != self.start_date:
            raise ValueError("Míľnik má začiatok a koniec v ten istý deň.")
        return self


class ActivityUpdate(StrictModel):
    name: str | None = Field(None, min_length=2, max_length=200)
    code: str | None = Field(None, pattern=CODE_PATTERN)
    phase_id: UUID | None = None
    description: str | None = Field(None, max_length=5000)
    start_date: date | None = None
    end_date: date | None = None
    responsible_id: UUID | None = None
    team: str | None = Field(None, max_length=200)
    planned_hours: Hours | None = None
    progress_pct: Pct | None = None
    status: ActivityStatus | None = None
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    is_milestone: bool | None = None
    actual_start: date | None = None
    actual_end: date | None = None
    version: int


class DependencyIn(StrictModel):
    predecessor_id: UUID
    successor_id: UUID
    lag_days: int = Field(0, ge=-365, le=365)


class Dependency(BaseModel):
    id: UUID
    predecessor_id: UUID
    successor_id: UUID
    lag_days: int


class Activity(BaseModel):
    id: UUID
    phase_id: UUID | None
    code: str | None
    name: str
    description: str | None
    start_date: date
    end_date: date
    duration_days: int
    responsible_id: UUID | None
    responsible_name: str | None
    team: str | None
    planned_hours: Decimal | None
    progress_pct: Decimal
    status: ActivityStatus
    budget_code: str | None
    is_milestone: bool
    baseline_start: date | None
    baseline_end: date | None
    actual_start: date | None
    actual_end: date | None
    version: int
    can_edit: bool
    # Vypočítané
    early_start: date | None = None
    early_finish: date | None = None
    late_start: date | None = None
    late_finish: date | None = None
    total_float: int | None = None
    critical: bool = False
    conflict: bool = False
    delay_days: int | None = None
    overdue: bool = False
    open_tasks: int = 0


class Schedule(BaseModel):
    project_id: UUID
    can_manage: bool
    phases: list[Phase]
    activities: list[Activity]
    dependencies: list[Dependency]
    project_start: date | None
    project_finish: date | None
    critical_path: list[UUID]
    conflicts: int
    overdue: int
    progress_pct: Decimal | None
    contract_end: date | None = None            # zmluvný termín stavby
    extension_days: int = 0                     # predĺženie zo schválených zmenových listov
    revised_end: date | None = None
    finish_vs_deadline_days: int | None = None  # koniec podľa harmonogramu oproti upravenému termínu (+ = neskôr)
