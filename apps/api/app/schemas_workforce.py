"""Schémy pre zamestnancov a dochádzku."""
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from .schemas import StrictModel
from .schemas_budget import CODE_PATTERN

Hours = Annotated[Decimal, Field(gt=0, le=24, max_digits=4, decimal_places=2)]
Rate = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
Name = Annotated[str, Field(min_length=1, max_length=100)]
PersonalNumber = Annotated[str, Field(pattern=r"^[A-Za-z0-9._/-]{1,30}$")]


class EmploymentType(StrEnum):
    employee = "employee"
    contractor = "contractor"
    agency = "agency"


class WorkType(StrEnum):
    regular = "regular"
    overtime = "overtime"
    night = "night"
    weekend = "weekend"
    holiday = "holiday"
    travel = "travel"


class EntryStatus(StrEnum):
    draft = "draft"
    submitted = "submitted"
    approved = "approved"
    rejected = "rejected"


# ------------------------------------------------------------ zamestnanci
class EmployeeCreate(StrictModel):
    first_name: Name
    last_name: Name
    personal_number: PersonalNumber | None = None
    position: str | None = Field(None, max_length=100)
    employment_type: EmploymentType = EmploymentType.employee
    user_id: UUID | None = None


class EmployeeUpdate(StrictModel):
    first_name: Name | None = None
    last_name: Name | None = None
    personal_number: PersonalNumber | None = None
    position: str | None = Field(None, max_length=100)
    employment_type: EmploymentType | None = None
    user_id: UUID | None = None
    is_active: bool | None = None
    version: int


class Employee(BaseModel):
    id: UUID
    organization_id: UUID
    user_id: UUID | None
    first_name: str
    last_name: str
    personal_number: str | None
    position: str | None
    employment_type: EmploymentType
    is_active: bool
    version: int
    hourly_cost: Decimal | None = None  # vyplnené iba s oprávnením na sadzby


class HourlyCost(StrictModel):
    hourly_cost: Rate


# ------------------------------------------------------------ dochádzka
class TimeEntryCreate(StrictModel):
    employee_id: UUID
    work_date: date
    hours: Hours
    work_type: WorkType = WorkType.regular
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    note: str | None = Field(None, max_length=1000)


class TimeEntryUpdate(StrictModel):
    work_date: date | None = None
    hours: Hours | None = None
    work_type: WorkType | None = None
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    note: str | None = Field(None, max_length=1000)
    version: int


class TimeEntry(BaseModel):
    id: UUID
    project_id: UUID
    project_number: str | None
    project_name: str | None
    employee_id: UUID
    employee_name: str | None
    work_date: date
    hours: Decimal
    work_type: WorkType
    budget_code: str | None
    note: str | None
    status: EntryStatus
    submitted_at: datetime | None
    approved_at: datetime | None
    rejection_reason: str | None
    version: int
    can_edit: bool
    can_decide: bool


class EntryIds(StrictModel):
    ids: list[UUID] = Field(min_length=1, max_length=500)


class Decision(EntryIds):
    approve: bool
    reason: str | None = Field(None, max_length=500)


class Affected(BaseModel):
    affected: int


class MonthRef(StrictModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")

    def first_day(self) -> date:
        y, m = self.month.split("-")
        return date(int(y), int(m), 1)


class SummaryRow(BaseModel):
    employee_id: UUID
    first_name: str
    last_name: str
    personal_number: str | None
    regular: Decimal
    overtime: Decimal
    night: Decimal
    weekend: Decimal
    holiday: Decimal
    travel: Decimal
    total_hours: Decimal
    pending_hours: Decimal
    cost_amount: Decimal | None


class MonthlySummary(BaseModel):
    month: str
    closed: bool
    rows: list[SummaryRow]


class ClosedPeriod(BaseModel):
    month: date
    closed_at: datetime
