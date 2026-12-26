"""Schémy pre stavebný denník a úlohy."""
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from .schemas import StrictModel

Temp = Annotated[Decimal, Field(ge=-50, le=60, max_digits=4, decimal_places=1)]
LongText = Annotated[str, Field(max_length=5000)]


class Weather(StrEnum):
    sunny = "sunny"
    cloudy = "cloudy"
    rain = "rain"
    storm = "storm"
    snow = "snow"
    fog = "fog"
    wind = "wind"
    frost = "frost"


class DiaryFields(StrictModel):
    weather: Weather | None = None
    temperature_min: Temp | None = None
    temperature_max: Temp | None = None
    workers_count: int | None = Field(None, ge=0, le=10000)
    materials: LongText | None = None
    machinery: LongText | None = None
    inspections: LongText | None = None
    events: LongText | None = None

    @model_validator(mode="after")
    def _temps(self):
        if self.temperature_min is not None and self.temperature_max is not None and self.temperature_min > self.temperature_max:
            raise ValueError("Minimálna teplota nemôže byť vyššia ako maximálna.")
        return self


class DiaryCreate(DiaryFields):
    id: UUID | None = Field(None, description="Číslo záznamu z telefónu; opakované odoslanie potom záznam nezdvojí")
    entry_date: date
    work_description: str = Field(min_length=1, max_length=10000)


class DiaryUpdate(DiaryFields):
    entry_date: date | None = None
    work_description: str | None = Field(None, min_length=1, max_length=10000)
    version: int


class DiaryProject(BaseModel):
    """Stavba, do ktorej denníka smie používateľ zapisovať."""
    id: UUID
    project_number: str
    name: str


class Addendum(BaseModel):
    id: UUID
    text: str
    created_at: datetime
    author_name: str | None


class DiaryEntry(BaseModel):
    id: UUID
    project_id: UUID
    entry_date: date
    weather: Weather | None
    temperature_min: Decimal | None
    temperature_max: Decimal | None
    workers_count: int | None
    work_description: str
    materials: str | None
    machinery: str | None
    inspections: str | None
    events: str | None
    status: str
    signed_at: datetime | None
    signed_by_name: str | None
    author_name: str | None
    addenda_count: int
    version: int
    can_edit: bool
    can_sign: bool
    can_add_addendum: bool
    correctable_until: datetime | None = None   # 7 dní od prvého podpisu
    can_correct: bool = False


class Revision(BaseModel):
    """Znenie záznamu pred opravou."""
    id: UUID
    content: dict
    signature: str | None
    signed_at: datetime
    signed_by_name: str | None
    reason: str
    created_at: datetime
    created_by_name: str | None


class DiaryEntryDetail(DiaryEntry):
    revisions: list[Revision] = []
    addenda: list[Addendum]
    photos: list["Photo"] = []
    signature: str | None = None   # nakreslený podpis (PNG v base64); staršie záznamy ho nemajú


class SignBody(StrictModel):
    version: int
    signature: str = Field(min_length=1, max_length=700_000, description="Vlastnoručný podpis: PNG v base64")


class DiaryCorrection(DiaryUpdate):
    reason: str = Field(min_length=3, max_length=500)
    signature: str = Field(min_length=1, max_length=700_000, description="Vlastnoručný podpis: PNG v base64")


class AddendumCreate(StrictModel):
    text: str = Field(min_length=3, max_length=5000)


# ------------------------------------------------------------ úlohy
class TaskStatus(StrEnum):
    open = "open"
    in_progress = "in_progress"
    done = "done"
    cancelled = "cancelled"


class TaskPriority(StrEnum):
    low = "low"
    normal = "normal"
    high = "high"
    urgent = "urgent"


class TaskCreate(StrictModel):
    title: str = Field(min_length=3, max_length=200)
    description: LongText | None = None
    assignee_id: UUID | None = None
    due_date: date | None = None
    priority: TaskPriority = TaskPriority.normal
    activity_id: UUID | None = None


class TaskUpdate(StrictModel):
    title: str | None = Field(None, min_length=3, max_length=200)
    description: LongText | None = None
    assignee_id: UUID | None = None
    due_date: date | None = None
    priority: TaskPriority | None = None
    status: TaskStatus | None = None
    activity_id: UUID | None = None
    version: int


class Task(BaseModel):
    id: UUID
    project_id: UUID
    project_number: str | None
    project_name: str | None
    title: str
    description: str | None
    assignee_id: UUID | None
    assignee_name: str | None
    due_date: date | None
    priority: TaskPriority
    status: TaskStatus
    completed_at: datetime | None
    overdue: bool
    activity_id: UUID | None = None
    version: int
    can_manage: bool


class Assignable(BaseModel):
    user_id: UUID
    full_name: str


# ------------------------------------------------------------ fotky a zdieľanie
class PhotoMime(StrEnum):
    jpeg = "image/jpeg"
    png = "image/png"


class PhotoUploadStart(StrictModel):
    file_name: str = Field(min_length=1, max_length=255, pattern=r"^[^/\\]+$")
    mime_type: PhotoMime
    size_bytes: int = Field(gt=0, le=15 * 1024 * 1024)
    caption: str | None = Field(None, max_length=300)


class PhotoUploadTicket(BaseModel):
    photo_id: UUID
    upload_url: str
    method: str
    headers: dict[str, str]
    expires_in: int


class Photo(BaseModel):
    id: UUID
    file_name: str
    caption: str | None
    created_at: datetime
    author_name: str | None
    after_signing: bool
    url: str | None = None


class ShareCreate(StrictModel):
    label: str = Field(min_length=2, max_length=120)
    date_from: date | None = None
    date_to: date | None = None
    include_photos: bool = True
    valid_days: int = Field(30, ge=1, le=90)


class Share(BaseModel):
    id: UUID
    label: str
    date_from: date | None
    date_to: date | None
    include_photos: bool
    expires_at: datetime
    revoked_at: datetime | None
    access_count: int
    last_accessed_at: datetime | None
    created_at: datetime
    created_by_name: str | None
    active: bool


class ShareCreated(Share):
    token: str  # zobrazí sa iba raz, v databáze je len jeho odtlačok


DiaryEntryDetail.model_rebuild()
