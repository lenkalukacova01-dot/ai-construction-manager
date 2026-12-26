"""Schémy dochádzkového panela (tablet na stavbe) a jeho správy v kancelárii."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from .schemas import StrictModel
from .schemas_hr import LeaveType

Pin = Annotated[str, Field(pattern=r"^\d{4,6}$")]
Kind = Literal["in", "out", "break_start", "break_end", "transfer"]
Reason = Annotated[str, Field(min_length=3, max_length=500)]


# ------------------------------------------------------------ tablet
class PairIn(StrictModel):
    code: str = Field(min_length=8, max_length=12)


class PairOut(BaseModel):
    token: str


class StateIn(StrictModel):
    pending: int = Field(0, ge=0, le=100000)


class PanelLogoIn(StrictModel):
    known: str | None = Field(None, max_length=100)  # značka verzie loga, ktoré má tablet uložené


class PanelEventIn(StrictModel):
    id: UUID
    employee_id: UUID
    kind: Kind
    pin: Pin | None = None
    pin_enc: str | None = Field(None, max_length=1000)  # PIN zadaný bez signálu, zašifrovaný kľúčom tabletu
    project_id: UUID | None = None
    to_project_id: UUID | None = None
    device_time: AwareDatetime | None = None
    offline: bool = False
    occurred_at: AwareDatetime | None = None
    sent_at: AwareDatetime | None = None
    force: bool = False
    photo: Literal["expected", "missing"] = "missing"

    @model_validator(mode="after")
    def _check(self):
        if (self.kind == "transfer") != (self.to_project_id is not None):
            raise ValueError("Pri presune vyberte cieľovú stavbu.")
        if self.offline and (self.occurred_at is None or self.sent_at is None):
            raise ValueError("Pri zázname bez signálu chýba čas.")
        if not self.offline and self.pin is None:
            raise ValueError("Zadajte PIN.")
        return self


class PanelPhotoIn(StrictModel):
    event_id: UUID
    image: str = Field(max_length=4_000_000)


class PanelMyIn(StrictModel):
    employee_id: UUID
    pin: Pin
    month: str | None = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class PanelActionIn(StrictModel):
    action: Literal["leave", "leave_cancel", "leave_answer", "transfer", "transfer_cancel", "pin"]
    employee_id: UUID
    pin: Pin
    id: UUID | None = None
    leave_type: LeaveType | None = None
    date_from: date | None = None
    date_to: date | None = None
    half_day: bool = False
    note: str | None = Field(None, max_length=1000)
    answer: str | None = Field(None, max_length=1000)
    to_project_id: UUID | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    reason: str | None = Field(None, max_length=500)
    new_pin: Pin | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.action != "pin" and self.id is None:
            raise ValueError("Chýba číslo žiadosti.")
        if self.action == "pin" and self.new_pin is None:
            raise ValueError("Zadajte nový PIN.")
        if self.action == "leave":
            if not (self.leave_type and self.date_from and self.date_to):
                raise ValueError("Vyberte druh a termín neprítomnosti.")
            if (
                self.date_to < self.date_from
                or self.date_to.year != self.date_from.year
                or (self.half_day and self.date_to != self.date_from)
            ):
                raise ValueError("Termín musí byť v jednom roku a koniec nesmie byť pred začiatkom. Cez prelom roka podajte dve žiadosti.")
        if self.action == "transfer":
            if not (self.to_project_id and self.starts_on):
                raise ValueError("Vyberte stavbu a dátum.")
            if self.ends_on and self.ends_on < self.starts_on:
                raise ValueError("Koniec preloženia nesmie byť pred začiatkom.")
        return self


# ------------------------------------------------------------ kancelária
class PanelSettings(BaseModel):
    photo_enabled: bool
    photo_on_transfer: bool
    photo_retention_days: int
    photo_purpose: str | None
    photo_legal_basis: str | None
    photo_confirmed_by_name: str | None
    photo_confirmed_at: datetime | None
    privacy_notice: str | None
    rounding_minutes: int
    auto_break_minutes: int
    auto_break_after_hours: Decimal
    overtime_after_hours: Decimal | None
    max_shift_hours: int
    roster_scope: str
    can_manage: bool


class PanelSettingsIn(StrictModel):
    photo_enabled: bool
    photo_on_transfer: bool = False
    photo_retention_days: int = Field(90, ge=1, le=365)
    photo_purpose: str | None = Field(None, max_length=1000)
    photo_legal_basis: str | None = Field(None, max_length=1000)
    photo_confirm: bool = False
    privacy_notice: str | None = Field(None, max_length=4000)
    rounding_minutes: Literal[0, 5, 10, 15] = 0
    auto_break_minutes: int = Field(0, ge=0, le=120)
    auto_break_after_hours: Decimal = Field(Decimal(6), ge=0, le=24, max_digits=4, decimal_places=2)
    overtime_after_hours: Decimal | None = Field(None, ge=1, le=24, max_digits=4, decimal_places=2)
    max_shift_hours: int = Field(16, ge=8, le=24)
    roster_scope: Literal["all", "assigned"] = "all"


class Device(BaseModel):
    id: UUID
    name: str
    project_id: UUID
    project_name: str
    is_active: bool
    paired_at: datetime | None
    last_seen_at: datetime | None
    pending_events: int
    can_manage: bool


class DeviceCreate(StrictModel):
    project_id: UUID
    name: str = Field(min_length=2, max_length=100)


class DeviceUpdate(StrictModel):
    name: str | None = Field(None, min_length=2, max_length=100)
    project_id: UUID | None = None
    revoke: bool = False


class PairingCode(BaseModel):
    device_id: UUID
    code: str
    valid_minutes: int = 15


class PinRow(BaseModel):
    employee_id: UUID
    employee_name: str
    position: str | None
    set_at: datetime | None
    locked_until: datetime | None
    changed_by_employee: bool
    projects: str | None
    can_reveal: bool  # PIN si môže zobraziť iba vlastník firmy
    phone: str | None  # kontakt vidí iba vlastník, ostatní ho tu dostanú prázdny
    email: str | None
    shared_at: datetime | None
    shared_via: Literal["sms", "email"] | None


class PinOut(BaseModel):
    employee_id: UUID
    pin: str


class PinShareIn(StrictModel):
    channel: Literal["sms", "email"]
    to: str = Field(min_length=5, max_length=254)

    @model_validator(mode="after")
    def _check(self):
        if self.channel == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", self.to):
            raise ValueError("E-mailová adresa nie je správna.")
        return self


class PinShareOut(BaseModel):
    to: str
    text: str
    link: str  # sms: alebo mailto: s predvyplnenou správou
    qr: str | None  # SMS na naskenovanie firemným mobilom


class PinsIssued(BaseModel):
    issued: int


class Present(BaseModel):
    shift_id: UUID
    employee_id: UUID
    employee_name: str
    position: str | None
    project_id: UUID
    project_name: str
    started_at: datetime
    on_break_since: datetime | None


class Absent(BaseModel):
    employee_id: UUID
    employee_name: str
    leave_type: str
    date_to: date


class Overview(BaseModel):
    generated_at: datetime
    present: list[Present]
    finished: int
    absent: list[Absent]
    expected_missing: list[str]  # pridelení na stavbu, bez príchodu a bez neprítomnosti
    attention: int
    review: int
    sync_issues: int
    transfers: int
    can_correct: bool


class ShiftEvent(BaseModel):
    id: UUID
    kind: Kind
    occurred_at: datetime
    project_name: str
    to_project_name: str | None
    device_name: str | None
    source: str
    is_offline: bool
    pin_status: str
    status: str
    review_reason: str | None
    issue: str | None
    photo_status: str
    author_name: str | None


class Correction(BaseModel):
    created_at: datetime
    action: str
    kind: str
    old_time: datetime | None
    new_time: datetime | None
    reason: str
    author_name: str | None


class Shift(BaseModel):
    id: UUID
    employee_id: UUID
    employee_name: str
    work_date: date
    started_at: datetime | None
    ended_at: datetime | None
    status: str
    issue: str | None
    minutes: int
    break_minutes: int
    projects: str
    project_id: UUID
    approved: bool
    corrected: bool
    can_correct: bool


class ShiftDetail(Shift):
    events: list[ShiftEvent]
    corrections: list[Correction]
    can_see_photos: bool


class ReviewEvent(ShiftEvent):
    employee_id: UUID
    employee_name: str
    project_id: UUID
    can_correct: bool


class SyncIssue(BaseModel):
    id: UUID
    message: str
    project_name: str
    device_name: str
    kind: str | None
    occurred_at: datetime | None
    created_at: datetime


class CorrectionIn(StrictModel):
    action: Literal["add", "void", "move", "confirm"]
    reason: Reason
    event_id: UUID | None = None
    employee_id: UUID | None = None
    project_id: UUID | None = None
    to_project_id: UUID | None = None
    kind: Kind | None = None
    occurred_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.action == "add":
            if not (self.employee_id and self.project_id and self.kind and self.occurred_at):
                raise ValueError("Vyberte pracovníka, stavbu, druh záznamu a čas.")
            if (self.kind == "transfer") != (self.to_project_id is not None):
                raise ValueError("Pri presune vyberte cieľovú stavbu.")
        elif self.event_id is None:
            raise ValueError("Chýba záznam, ktorý sa opravuje.")
        if self.action == "move" and self.occurred_at is None:
            raise ValueError("Zadajte správny čas.")
        return self


class Transfer(BaseModel):
    id: UUID
    employee_id: UUID
    employee_name: str
    from_project_name: str | None
    to_project_name: str
    starts_on: date
    ends_on: date | None
    reason: str | None
    status: str
    rejection_reason: str | None
    decided_by_name: str | None
    decided_at: datetime | None
    created_at: datetime
    from_tablet: bool
    can_decide: bool
    can_notify: bool


class TransferIn(StrictModel):
    employee_id: UUID
    to_project_id: UUID
    starts_on: date
    ends_on: date | None = None
    reason: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _check(self):
        if self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("Koniec preloženia nesmie byť pred začiatkom.")
        return self


class TransferDecision(StrictModel):
    approve: bool
    reason: str | None = Field(None, max_length=500)


class Assignment(BaseModel):
    employee_id: UUID
    employee_name: str
    project_id: UUID
    project_name: str
    valid_from: date
    valid_to: date | None


class PhotoView(BaseModel):
    viewed_at: datetime
    viewer_name: str | None


class PhotoRow(BaseModel):
    event_id: UUID
    employee_id: UUID
    employee_name: str
    kind: str
    occurred_at: datetime
    project_name: str
    size_bytes: int
    delete_after: datetime


class PhotoList(BaseModel):
    items: list[PhotoRow]
    total: int
    total_bytes: int
    retention_days: int
    can_delete: bool


class PhotoDeleteIn(StrictModel):
    event_ids: list[UUID] = Field(min_length=1, max_length=200)


class PhotoDeleteOut(BaseModel):
    deleted: int
    failed: int  # úložisko neodpovedalo; fotky ostali v zozname
