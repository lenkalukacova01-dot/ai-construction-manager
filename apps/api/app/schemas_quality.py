"""Schémy modulu Kvalita a BOZP."""
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from .schemas import StrictModel


class InspectionKind(StrEnum):
    inspection_day = "inspection_day"
    material_entry = "material_entry"
    structure = "structure"
    covered_work = "covered_work"
    safety = "safety"
    handover = "handover"
    other = "other"


class ItemResult(StrEnum):
    ok = "ok"
    nok = "nok"
    na = "na"


class IssueStatus(StrEnum):
    open = "open"
    resolved = "resolved"
    verified = "verified"
    cancelled = "cancelled"


class Severity(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class IncidentKind(StrEnum):
    hazard = "hazard"
    near_miss = "near_miss"
    injury = "injury"
    ppe_violation = "ppe_violation"
    other = "other"


def _clean_items(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    out = [x.strip() for x in v if x and x.strip()]
    for x in out:
        if len(x) > 500:
            raise ValueError("Položka kontrolného zoznamu môže mať najviac 500 znakov.")
    return out


# ------------------------------------------------------------ šablóny
class TemplateIn(StrictModel):
    name: str = Field(min_length=2, max_length=200)
    kind: InspectionKind = InspectionKind.other
    items: list[str] = Field(min_length=1, max_length=100)

    @field_validator("items")
    @classmethod
    def _items(cls, v):
        return _clean_items(v)


class TemplateUpdate(StrictModel):
    name: str | None = Field(None, min_length=2, max_length=200)
    kind: InspectionKind | None = None
    items: list[str] | None = Field(None, min_length=1, max_length=100)
    archived: bool | None = None
    version: int

    @field_validator("items")
    @classmethod
    def _items(cls, v):
        return _clean_items(v)


class Template(BaseModel):
    id: UUID
    name: str
    kind: InspectionKind
    items: list[str]
    archived: bool
    version: int


# ------------------------------------------------------------ kontroly
class InspectionIn(StrictModel):
    kind: InspectionKind
    title: str = Field(min_length=2, max_length=200)
    inspection_date: date
    location: str | None = Field(None, max_length=200)
    participants: str | None = Field(None, max_length=1000)
    note: str | None = Field(None, max_length=4000)
    template_id: UUID | None = None
    items: list[str] = Field(default_factory=list, max_length=200)

    @field_validator("items")
    @classmethod
    def _items(cls, v):
        return _clean_items(v)


class InspectionUpdate(StrictModel):
    title: str | None = Field(None, min_length=2, max_length=200)
    inspection_date: date | None = None
    location: str | None = Field(None, max_length=200)
    participants: str | None = Field(None, max_length=1000)
    note: str | None = Field(None, max_length=4000)
    version: int


class ItemIn(StrictModel):
    text: str = Field(min_length=1, max_length=500)


class ItemUpdate(StrictModel):
    text: str | None = Field(None, min_length=1, max_length=500)
    result: ItemResult | None = None
    note: str | None = Field(None, max_length=1000)
    version: int


class Item(BaseModel):
    id: UUID
    position: int
    text: str
    result: ItemResult | None
    note: str | None
    version: int
    issue_id: UUID | None = None


class InspectionSummary(BaseModel):
    id: UUID
    project_id: UUID
    project_number: str | None
    kind: InspectionKind
    title: str
    inspection_date: date
    location: str | None
    status: str
    result: str | None
    items_total: int
    items_nok: int
    created_by_name: str | None
    completed_by_name: str | None
    completed_at: datetime | None
    version: int


class InspectionDetail(InspectionSummary):
    participants: str | None
    note: str | None
    template_id: UUID | None
    items: list[Item]
    can_edit: bool


class CompleteResult(BaseModel):
    issues_created: int
    inspection: InspectionDetail


# ------------------------------------------------------------ nedostatky
class IssueIn(StrictModel):
    category: str = Field("quality", pattern="^(quality|safety)$")
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(None, max_length=4000)
    location: str | None = Field(None, max_length=200)
    severity: Severity = Severity.medium
    corrective_action: str | None = Field(None, max_length=2000)
    responsible_user_id: UUID | None = None
    responsible_supplier_id: UUID | None = None
    due_date: date | None = None


class IssueUpdate(StrictModel):
    title: str | None = Field(None, min_length=2, max_length=200)
    description: str | None = Field(None, max_length=4000)
    location: str | None = Field(None, max_length=200)
    severity: Severity | None = None
    corrective_action: str | None = Field(None, max_length=2000)
    responsible_user_id: UUID | None = None
    responsible_supplier_id: UUID | None = None
    due_date: date | None = None
    version: int


class ResolveIn(StrictModel):
    note: str = Field(min_length=3, max_length=2000)
    version: int


class VerifyIn(StrictModel):
    accept: bool
    reason: str | None = Field(None, max_length=500)
    version: int


class ReasonIn(StrictModel):
    reason: str = Field(min_length=3, max_length=500)
    version: int


class Attachment(BaseModel):
    id: UUID
    file_name: str
    mime_type: str
    size_bytes: int
    uploaded_at: datetime | None
    author_name: str | None


class Issue(BaseModel):
    id: UUID
    project_id: UUID
    project_number: str | None
    project_name: str | None
    inspection_id: UUID | None
    inspection_title: str | None
    category: str
    title: str
    description: str | None
    location: str | None
    severity: Severity
    corrective_action: str | None
    responsible_user_id: UUID | None
    responsible_name: str | None
    responsible_supplier_id: UUID | None
    responsible_supplier_name: str | None
    due_date: date | None
    overdue: bool
    status: IssueStatus
    resolution_note: str | None
    resolved_at: datetime | None
    resolved_by_name: str | None
    verified_at: datetime | None
    verified_by_name: str | None
    reopen_reason: str | None
    reopen_count: int
    cancel_reason: str | None
    created_by_name: str | None
    created_at: datetime
    version: int


class IssueDetail(Issue):
    attachments: list[Attachment]
    can_edit: bool
    can_resolve: bool
    can_verify: bool
    can_cancel: bool
    can_attach: bool


# ------------------------------------------------------------ BOZP
class TrainingIn(StrictModel):
    training_date: date
    topic: str = Field(min_length=2, max_length=200)
    trainer: str = Field(min_length=2, max_length=200)
    valid_until: date | None = None
    note: str | None = Field(None, max_length=2000)
    employee_ids: list[UUID] = Field(min_length=1, max_length=500)


class Attendee(BaseModel):
    employee_id: UUID
    name: str


class Training(BaseModel):
    id: UUID
    project_id: UUID
    training_date: date
    topic: str
    trainer: str
    valid_until: date | None
    note: str | None
    attendees: list[Attendee]
    created_by_name: str | None


class IncidentIn(StrictModel):
    kind: IncidentKind
    occurred_at: datetime
    location: str | None = Field(None, max_length=200)
    description: str = Field(min_length=5, max_length=4000)
    severity: Severity = Severity.medium
    immediate_action: str | None = Field(None, max_length=2000)
    injured_employee_id: UUID | None = None
    injury_description: str | None = Field(None, max_length=2000)


class IncidentUpdate(StrictModel):
    location: str | None = Field(None, max_length=200)
    description: str | None = Field(None, min_length=5, max_length=4000)
    severity: Severity | None = None
    immediate_action: str | None = Field(None, max_length=2000)
    version: int


class CloseIn(StrictModel):
    measure: str = Field(min_length=3, max_length=2000)
    version: int


class Incident(BaseModel):
    id: UUID
    project_id: UUID
    project_number: str | None
    kind: IncidentKind
    occurred_at: datetime
    location: str | None
    description: str
    severity: Severity
    immediate_action: str | None
    status: str
    closing_measure: str | None
    closed_at: datetime | None
    closed_by_name: str | None
    reported_by_name: str | None
    created_at: datetime
    version: int


class IncidentDetail(Incident):
    injured_employee_id: UUID | None = None
    injured_name: str | None = None
    injury_description: str | None = None
    injury_visible: bool
    attachments: list[Attachment]
    can_edit: bool
    can_close: bool
    can_attach: bool


class ProjectQuality(BaseModel):
    inspections: list[InspectionSummary]
    issues: list[Issue]
    open_issues: int
    overdue_issues: int
    critical_issues: int
    can_write: bool
    can_verify: bool


class ProjectSafety(BaseModel):
    trainings: list[Training]
    incidents: list[Incident]
    open_incidents: int
    can_manage: bool
    can_report: bool


class QualityOverview(BaseModel):
    my_issues: list[Issue]
    open_issues: int
    overdue_issues: int
    critical_issues: int
    waiting_verification: int
    open_incidents: int
    issues: list[Issue]
    incidents: list[Incident]


class UploadStart(StrictModel):
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(max_length=120)
    size_bytes: int = Field(gt=0)

    @field_validator("mime_type")
    @classmethod
    def _mime(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in {"application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic"}:
            raise ValueError("Príloha musí byť fotka (JPG, PNG, WEBP, HEIC) alebo PDF.")
        return v

    @field_validator("file_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip().replace("\\", "_").replace("/", "_")
        if not v or v in (".", ".."):
            raise ValueError("Neplatný názov súboru.")
        return v


class UploadTicket(BaseModel):
    file_id: UUID
    upload_url: str
    method: str
    headers: dict[str, str]
    expires_in: int


class DownloadLink(BaseModel):
    url: str
    expires_in: int
