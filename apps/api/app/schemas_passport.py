"""Schémy modulu QR pas budovy."""
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from .schemas import StrictModel
from .schemas_stock import Mm

AssetKind = Literal["boiler", "heat_pump", "switchboard", "hvac", "water", "gas", "solar", "elevator", "fire", "hidden", "other"]
FileCategory = Literal["hidden", "photo", "manual", "warranty", "revision", "other"]
RevisionResult = Literal["ok", "defects", "failed"]
MIME = {"application/pdf", "image/jpeg", "image/png", "image/webp"}


class PassportIn(StrictModel):
    building_name: str = Field(min_length=2, max_length=200)
    address: str | None = Field(None, max_length=300)
    handover_date: date | None = None
    intro: str | None = Field(None, max_length=2000)
    contact_name: str | None = Field(None, max_length=200)
    contact_phone: str | None = Field(None, pattern=r"^\+?[0-9 ]{6,20}$")
    contact_email: EmailStr | None = None
    version: int | None = Field(None, description="Povinná pri úprave existujúceho pasu")


class PublishIn(StrictModel):
    published: bool
    version: int


class AssetFields(StrictModel):
    location: str | None = Field(None, max_length=200)
    manufacturer: str | None = Field(None, max_length=200)
    model: str | None = Field(None, max_length=200)
    serial_number: str | None = Field(None, max_length=100)
    installed_on: date | None = None
    warranty_until: date | None = None
    warranty_note: str | None = Field(None, max_length=1000)
    first_revision_due: date | None = None
    instructions: str | None = Field(None, max_length=4000)
    internal_note: str | None = Field(None, max_length=4000)

    @model_validator(mode="after")
    def _dates(self):
        if self.installed_on and self.warranty_until and self.warranty_until < self.installed_on:
            raise ValueError("Záruka nemôže končiť pred uvedením do prevádzky.")
        return self


class AssetIn(AssetFields):
    kind: AssetKind = "other"
    name: str = Field(min_length=2, max_length=200)


class AssetUpdate(AssetFields):
    kind: AssetKind | None = None
    name: str | None = Field(None, min_length=2, max_length=200)
    archived: bool | None = None
    version: int


class RevisionIn(StrictModel):
    title: str = Field(min_length=2, max_length=200)
    performed_on: date
    performed_by: str | None = Field(None, max_length=200)
    result: RevisionResult = "ok"
    next_due: date | None = None
    note: str | None = Field(None, max_length=2000)

    @model_validator(mode="after")
    def _dates(self):
        if self.next_due and self.next_due <= self.performed_on:
            raise ValueError("Ďalší termín musí byť po dátume vykonania.")
        return self


class FileStart(StrictModel):
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(max_length=120)
    size_bytes: int = Field(gt=0)
    category: FileCategory
    caption: str | None = Field(None, max_length=300)
    is_public: bool = False
    revision_id: UUID | None = None

    @field_validator("mime_type")
    @classmethod
    def _mime(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in MIME:
            raise ValueError("Súbor musí byť fotka (JPG, PNG, WEBP) alebo PDF.")
        return v


class FileUpdate(StrictModel):
    category: FileCategory | None = None
    caption: str | None = Field(None, max_length=300)
    is_public: bool | None = None
    version: int


class DiaryPhotosIn(StrictModel):
    photo_ids: list[UUID] = Field(min_length=1, max_length=100)
    category: FileCategory = "hidden"
    is_public: bool = False


class PassportLabelsIn(StrictModel):
    asset_ids: list[UUID] = Field(default_factory=list, max_length=500)
    building: bool = False
    printer: Literal["a4", "thermal"] = "a4"
    width: float = Field(70, ge=20, le=210)
    height: float = Field(37, ge=12, le=297)
    margin_top: Mm = 0
    margin_left: Mm = 0
    gap_x: Mm = 0
    gap_y: Mm = 0
    skip: int = Field(0, ge=0, le=200)
    copies: int = Field(1, ge=1, le=20)
    border: bool = False


class Code(BaseModel):
    url: str
    qr: str
    scan_count: int
    last_scan_at: datetime | None


class Passport(BaseModel):
    building_name: str
    address: str | None
    handover_date: date | None
    intro: str | None
    contact_name: str | None
    contact_phone: str | None
    contact_email: str | None
    is_published: bool
    published_at: datetime | None
    version: int
    code: Code


class AssetSummary(BaseModel):
    id: UUID
    kind: AssetKind
    name: str
    location: str | None
    manufacturer: str | None
    model: str | None
    warranty_until: date | None
    next_due: date | None
    archived: bool
    files_total: int
    files_public: int
    revisions_total: int
    scan_count: int


class ProjectPassport(BaseModel):
    passport: Passport | None
    assets: list[AssetSummary]
    can_write: bool
    can_publish: bool


class Revision(BaseModel):
    id: UUID
    title: str
    performed_on: date
    performed_by: str | None
    result: RevisionResult
    next_due: date | None
    note: str | None


class PassportFile(BaseModel):
    id: UUID
    category: FileCategory
    caption: str | None
    is_public: bool
    file_name: str
    mime_type: str
    size_bytes: int
    revision_id: UUID | None
    from_diary: bool
    url: str | None
    version: int


class AssetDetail(BaseModel):
    id: UUID
    project_id: UUID
    organization_id: UUID
    building_name: str
    is_published: bool
    kind: AssetKind
    name: str
    location: str | None
    manufacturer: str | None
    model: str | None
    serial_number: str | None
    installed_on: date | None
    warranty_until: date | None
    warranty_note: str | None
    first_revision_due: date | None
    instructions: str | None
    internal_note: str | None
    next_due: date | None
    archived: bool
    version: int
    code: Code
    revisions: list[Revision]
    files: list[PassportFile]
    can_write: bool
    can_publish: bool
    can_use_diary: bool


class UploadTicket(BaseModel):
    file_id: UUID
    upload_url: str
    method: str
    headers: dict[str, str]
    expires_in: int


class DiaryPhoto(BaseModel):
    id: UUID
    entry_date: date
    caption: str | None
    file_name: str
    url: str | None


class BuildingRow(BaseModel):
    project_id: UUID
    project_number: str
    building_name: str
    is_published: bool
    assets: int
    scans: int


class DueRow(BaseModel):
    asset_id: UUID
    asset_name: str
    location: str | None
    project_id: UUID
    building_name: str
    kind: Literal["revision", "warranty"]
    due: date
    overdue: bool


class PassportOverview(BaseModel):
    buildings: list[BuildingRow]
    due: list[DueRow]
