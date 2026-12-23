"""Schémy HR: personálna karta, doklady, neprítomnosti, nároky a sviatky."""
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from .schemas import StrictModel

HalfDays = Annotated[Decimal, Field(ge=0, le=100, max_digits=4, decimal_places=1, multiple_of=Decimal("0.5"))]


class EmploymentStatus(StrEnum):
    active = "active"
    notice = "notice"
    suspended = "suspended"
    ended = "ended"


class DocType(StrEnum):
    employment_contract = "employment_contract"
    amendment = "amendment"
    agreement = "agreement"
    confirmation = "confirmation"
    bozp_training = "bozp_training"
    professional_license = "professional_license"
    medical_exam = "medical_exam"
    ppe = "ppe"
    equipment_handover = "equipment_handover"
    qualification = "qualification"
    other = "other"


class LeaveType(StrEnum):
    vacation = "vacation"
    doctor = "doctor"
    unpaid = "unpaid"
    paid_leave = "paid_leave"
    sick = "sick"
    obstacle = "obstacle"
    other = "other"


class LeaveStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


# ------------------------------------------------------------ personálna karta
class CardIn(StrictModel):
    department: str | None = Field(None, max_length=100)
    supervisor_id: UUID | None = None
    hire_date: date | None = None
    termination_date: date | None = None
    employment_status: EmploymentStatus = EmploymentStatus.active
    contract_type: str | None = Field(None, max_length=100)
    work_fraction: Decimal = Field(Decimal("1"), gt=0, le=1, max_digits=4, decimal_places=3)
    weekly_hours: Decimal | None = Field(None, gt=0, le=60, max_digits=4, decimal_places=1)
    work_schedule: str | None = Field(None, max_length=200)
    qualification: str | None = Field(None, max_length=2000)
    phone: str | None = Field(None, pattern=r"^[+0-9 ()/-]{5,30}$")
    email: str | None = Field(None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    emergency_contact: str | None = Field(None, max_length=200)
    note: str | None = Field(None, max_length=2000)
    version: int | None = None  # povinná pri úprave existujúcej karty

    @model_validator(mode="after")
    def _dates(self):
        if self.hire_date and self.termination_date and self.termination_date < self.hire_date:
            raise ValueError("Dátum skončenia nemôže byť pred dátumom nástupu.")
        if self.employment_status == EmploymentStatus.ended and not self.termination_date:
            raise ValueError("Pri skončenom pracovnom pomere vyplňte dátum skončenia.")
        return self


class Card(BaseModel):
    id: UUID
    employee_id: UUID
    department: str | None
    supervisor_id: UUID | None
    supervisor_name: str | None
    hire_date: date | None
    termination_date: date | None
    employment_status: EmploymentStatus
    contract_type: str | None
    work_fraction: Decimal
    weekly_hours: Decimal | None
    work_schedule: str | None
    qualification: str | None
    phone: str | None
    email: str | None
    emergency_contact: str | None
    note: str | None
    version: int


class CardView(BaseModel):
    card: Card | None
    can_manage: bool


# ------------------------------------------------------------ doklady
class DocumentIn(StrictModel):
    doc_type: DocType
    title: str = Field(min_length=2, max_length=200)
    doc_number: str | None = Field(None, max_length=60)
    issuer: str | None = Field(None, max_length=200)
    issued_on: date | None = None
    valid_until: date | None = None
    note: str | None = Field(None, max_length=2000)

    @model_validator(mode="after")
    def _dates(self):
        if self.issued_on and self.valid_until and self.valid_until < self.issued_on:
            raise ValueError("Platnosť nemôže skončiť pred dátumom vydania.")
        return self


class DocumentUpdate(StrictModel):
    doc_type: DocType | None = None
    title: str | None = Field(None, min_length=2, max_length=200)
    doc_number: str | None = Field(None, max_length=60)
    issuer: str | None = Field(None, max_length=200)
    issued_on: date | None = None
    valid_until: date | None = None
    note: str | None = Field(None, max_length=2000)
    archived: bool | None = None
    version: int


class EmployeeDocument(BaseModel):
    id: UUID
    employee_id: UUID
    employee_name: str | None = None
    doc_type: DocType
    title: str
    doc_number: str | None
    issuer: str | None
    issued_on: date | None
    valid_until: date | None
    note: str | None
    archived: bool
    expiry: str | None  # valid | expiring | expired | None (bez obmedzenia)
    days_left: int | None
    version: int
    files: list["DocFile"] = []


class DocFile(BaseModel):
    id: UUID
    file_name: str
    mime_type: str
    size_bytes: int
    uploaded_at: datetime | None
    version: int


HR_FILE_MIME = {"application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic"}


class FileUploadStart(StrictModel):
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(max_length=120)
    size_bytes: int = Field(gt=0)

    @field_validator("file_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip().replace("\\", "_").replace("/", "_")
        if not v or v in (".", ".."):
            raise ValueError("Neplatný názov súboru.")
        return v

    @field_validator("mime_type")
    @classmethod
    def _mime(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in HR_FILE_MIME:
            raise ValueError("Sken musí byť PDF alebo obrázok (JPG, PNG, WEBP, HEIC).")
        return v


class FileUploadTicket(BaseModel):
    file_id: UUID
    upload_url: str
    method: str
    headers: dict[str, str]
    expires_in: int


class FileArchiveIn(StrictModel):
    version: int


class DownloadLink(BaseModel):
    url: str
    expires_in: int


class DocumentsView(BaseModel):
    items: list[EmployeeDocument]
    can_manage: bool
    warning_days: int


# ------------------------------------------------------------ nastavenia a sviatky
class HrSettings(BaseModel):
    expiry_warning_days: int
    can_manage: bool


class HrSettingsIn(StrictModel):
    expiry_warning_days: int = Field(ge=1, le=365)


class HolidayIn(StrictModel):
    day: date
    name: str = Field(min_length=2, max_length=100)


class Holiday(BaseModel):
    id: UUID
    day: date
    name: str


# ------------------------------------------------------------ nárok na dovolenku
class BalanceIn(StrictModel):
    year: int = Field(ge=2000, le=2100)
    entitlement_days: HalfDays
    carried_over_days: HalfDays = Decimal("0")


class Balance(BaseModel):
    employee_id: UUID
    year: int
    entitlement_days: Decimal | None  # None = nárok nie je nastavený
    carried_over_days: Decimal
    used_days: Decimal
    pending_days: Decimal
    remaining_days: Decimal | None
    can_manage: bool


# ------------------------------------------------------------ žiadosti o neprítomnosť
class LeaveIn(StrictModel):
    employee_id: UUID | None = None  # predvolene ja; za iného môže zadať iba HR
    leave_type: LeaveType
    date_from: date
    date_to: date
    half_day: bool = False
    note: str | None = Field(None, max_length=1000)

    @model_validator(mode="after")
    def _dates(self):
        if self.date_to < self.date_from:
            raise ValueError("Koniec neprítomnosti nemôže byť pred začiatkom.")
        if self.date_to.year != self.date_from.year:
            raise ValueError("Neprítomnosť cez prelom rokov zadajte ako dve žiadosti (nárok sa sleduje po rokoch).")
        if self.half_day and self.date_to != self.date_from:
            raise ValueError("Poldeň možno zadať iba na jeden deň.")
        return self


class LeaveUpdate(StrictModel):
    leave_type: LeaveType | None = None
    date_from: date | None = None
    date_to: date | None = None
    half_day: bool | None = None
    note: str | None = Field(None, max_length=1000)
    version: int


class LeaveDecision(StrictModel):
    approve: bool
    reason: str | None = Field(None, max_length=500)


class LeaveQuestion(StrictModel):
    question: str = Field(min_length=3, max_length=500)


class LeaveAnswer(StrictModel):
    answer: str = Field(min_length=1, max_length=1000)


class VersionIn(StrictModel):
    version: int


class LeaveRequest(BaseModel):
    id: UUID
    employee_id: UUID
    employee_name: str
    leave_type: LeaveType
    date_from: date
    date_to: date
    half_day: bool
    days: Decimal
    note: str | None  # iba žiadateľ a HR
    status: LeaveStatus
    decided_by_name: str | None
    decided_at: datetime | None
    rejection_reason: str | None
    question: str | None = None    # čo má pracovník doplniť; žiadosť pritom stále čaká
    answer: str | None = None      # iba žiadateľ, HR a schvaľovateľ
    created_at: datetime
    version: int
    own: bool
    can_edit: bool
    can_cancel: bool
    can_decide: bool
    # Konflikty kapacít (iba informácia pre schvaľovateľa)
    team_overlap: int = 0          # koľko kolegov z tých istých stavieb chýba v rovnakom čase
    overlap_names: list[str] = []
    recorded_hours: Decimal = Decimal("0")  # zapísané hodiny dochádzky v tomto období
    balance_after: Decimal | None = None    # zostatok dovolenky po schválení (iba dovolenka s nastaveným nárokom)


class AbsenceRow(BaseModel):
    employee_id: UUID
    personal_number: str | None
    last_name: str
    first_name: str
    vacation: Decimal
    doctor: Decimal
    unpaid: Decimal
    paid_leave: Decimal
    sick: Decimal
    obstacle: Decimal
    other: Decimal
    total: Decimal


class AbsenceSummary(BaseModel):
    month: str
    rows: list[AbsenceRow]


class ExpiringDocument(EmployeeDocument):
    pass


EmployeeDocument.model_rebuild()
