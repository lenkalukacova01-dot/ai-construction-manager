"""Schémy pre projektovú dokumentáciu."""
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from .schemas import StrictModel

# Povolené typy súborov (bez spustiteľných a HTML, ktoré by sa dali zneužiť pri zobrazení).
ALLOWED_MIME = {
    "application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic", "image/tiff",
    "application/msword", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-powerpoint", "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.oasis.opendocument.text", "application/vnd.oasis.opendocument.spreadsheet",
    "text/plain", "text/csv", "application/zip", "application/x-zip-compressed",
    "image/vnd.dwg", "application/acad", "application/dxf", "image/vnd.dxf", "application/octet-stream",
    "application/x-step", "application/ifc", "model/ifc",
}


class DocumentCategory(StrEnum):
    contract = "contract"
    drawing = "drawing"
    permit = "permit"
    technical_report = "technical_report"
    protocol = "protocol"
    photo = "photo"
    invoice = "invoice"
    correspondence = "correspondence"
    other = "other"


class UploadStart(StrictModel):
    document_id: UUID | None = Field(None, description="Nová verzia existujúceho dokumentu; prázdne = nový dokument")
    title: str | None = Field(None, min_length=1, max_length=300)
    category: DocumentCategory = DocumentCategory.other
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(max_length=120)
    size_bytes: int = Field(gt=0)
    change_note: str | None = Field(None, max_length=1000)

    @field_validator("file_name")
    @classmethod
    def _name(cls, v: str) -> str:
        if any(c in v for c in "/\\") or any(ord(c) < 32 for c in v) or v in (".", ".."):
            raise ValueError("Neplatný názov súboru.")
        return v

    @field_validator("mime_type")
    @classmethod
    def _mime(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in ALLOWED_MIME:
            raise ValueError("Tento typ súboru nie je povolený.")
        return v


class UploadTicket(BaseModel):
    document_id: UUID
    version_id: UUID
    version_no: int
    upload_url: str
    method: str
    headers: dict[str, str]
    expires_in: int


class DocumentUpdate(StrictModel):
    title: str | None = Field(None, min_length=1, max_length=300)
    category: DocumentCategory | None = None
    description: str | None = Field(None, max_length=2000)
    archived: bool | None = None
    version: int = Field(ge=1)


class DocumentVersion(BaseModel):
    id: UUID
    version_no: int
    file_name: str
    mime_type: str
    size_bytes: int
    status: str
    change_note: str | None
    uploaded_at: datetime | None
    created_at: datetime
    created_by: UUID | None
    created_by_name: str | None = None


class Document(BaseModel):
    id: UUID
    project_id: UUID
    title: str
    category: DocumentCategory
    description: str | None
    current_version_no: int | None
    current_file_name: str | None
    current_size_bytes: int | None
    archived: bool
    version: int
    created_at: datetime
    updated_at: datetime


class DocumentDetail(Document):
    versions: list[DocumentVersion]


class DownloadLink(BaseModel):
    url: str
    expires_in: int
