from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .validators import iban_ok, ico_checksum_ok, normalize_iban

Str200 = Annotated[str, Field(max_length=200)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --------------------------------------------------------------- organizácie
class OrganizationBase(StrictModel):
    dic: str | None = Field(None, pattern=r"^\d{10}$", description="DIČ, 10 číslic")
    ic_dph: str | None = Field(None, pattern=r"^[A-Z]{2}[0-9A-Z]{2,12}$", description="IČ DPH, napr. SK2020123456")
    street: Str200 | None = None
    city: Str200 | None = None
    postal_code: str | None = Field(None, pattern=r"^\d{3} ?\d{2}$")
    country: str = Field("SK", pattern=r"^[A-Z]{2}$")
    contact_person: Str200 | None = None
    email: EmailStr | None = None
    phone: str | None = Field(None, pattern=r"^\+?[0-9 ]{6,20}$")
    bank_iban: str | None = None
    bank_swift: str | None = Field(None, pattern=r"^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$")
    billing_details: dict = Field(default_factory=dict)
    responsible_persons: list[dict] = Field(default_factory=list)

    @field_validator("bank_iban")
    @classmethod
    def _iban(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        v = normalize_iban(v)
        if not iban_ok(v):
            raise ValueError("IBAN nie je platný.")
        return v


class OrganizationCreate(OrganizationBase):
    name: str = Field(min_length=2, max_length=200, description="Obchodné meno")
    ico: str = Field(pattern=r"^\d{8}$", description="IČO, 8 číslic")

    @field_validator("ico")
    @classmethod
    def _ico(cls, v: str) -> str:
        if not ico_checksum_ok(v):
            raise ValueError("IČO má nesprávnu kontrolnú číslicu.")
        return v


class OrganizationUpdate(OrganizationBase):
    name: str | None = Field(None, min_length=2, max_length=200)
    country: str | None = Field(None, pattern=r"^[A-Z]{2}$")
    billing_details: dict | None = None
    responsible_persons: list[dict] | None = None
    version: int = Field(ge=1, description="Verzia záznamu pre ochranu pred súbežnou úpravou")


class Organization(BaseModel):
    id: UUID
    name: str
    ico: str
    dic: str | None
    ic_dph: str | None
    street: str | None
    city: str | None
    postal_code: str | None
    country: str
    contact_person: str | None
    email: str | None
    phone: str | None
    logo_path: str | None
    bank_iban: str | None
    bank_swift: str | None
    billing_details: dict
    responsible_persons: list
    version: int
    created_at: datetime
    updated_at: datetime


# --------------------------------------------------------------- používatelia
class LogoAnimation(StrEnum):
    zoom_out = "zoom-out"
    bounce = "bounce"
    none = "none"


class LogoSettings(StrictModel):
    animation: LogoAnimation


class Membership(BaseModel):
    organization_id: UUID
    organization_name: str
    logo_path: str | None = None   # značka verzie loga (napr. db:1766...), None = bez loga
    logo_animation: LogoAnimation = LogoAnimation.zoom_out
    roles: list[str]
    permissions: list[str]
    mfa_blocked: bool = False   # firma vyžaduje 2FA a relácia ešte nie je overená druhým faktorom


class Me(BaseModel):
    id: UUID
    email: str
    full_name: str
    memberships: list[Membership]


class MembershipStatus(StrEnum):
    active = "active"
    suspended = "suspended"
    removed = "removed"


class Member(BaseModel):
    membership_id: UUID
    user_id: UUID
    email: str | None
    full_name: str | None
    role_code: str
    role_name: str
    status: MembershipStatus
    version: int


class MemberUpdate(StrictModel):
    role_id: UUID | None = None
    status: MembershipStatus | None = None
    status_reason: str | None = Field(None, max_length=500)
    version: int = Field(ge=1)

    @model_validator(mode="after")
    def _reason(self):
        if self.status in (MembershipStatus.suspended, MembershipStatus.removed) and not self.status_reason:
            raise ValueError("Pri zablokovaní alebo odobratí používateľa uveďte dôvod.")
        return self


class Role(BaseModel):
    id: UUID
    code: str
    name: str
    description: str
    is_system: bool


# --------------------------------------------------------------- pozvánky
class InvitationCreate(StrictModel):
    email: EmailStr
    role_id: UUID
    project_ids: list[UUID] = Field(default_factory=list, max_length=200)


class InvitationCreated(BaseModel):
    id: UUID
    email: str
    accept_url: str
    expires_at: datetime


class Invitation(BaseModel):
    id: UUID
    email: str
    role_id: UUID
    project_ids: list[UUID]
    status: str
    expires_at: datetime
    created_at: datetime


class InvitationAccept(StrictModel):
    token: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


# --------------------------------------------------------------- projekty
class ProjectStatus(StrEnum):
    preparation = "preparation"
    offer = "offer"
    approved = "approved"
    contracted = "contracted"
    ready = "ready"
    in_progress = "in_progress"
    suspended = "suspended"
    handover = "handover"
    completed = "completed"
    warranty_claim = "warranty_claim"
    archived = "archived"


class ProjectFields(StrictModel):
    client_name: Str200 | None = None
    investor_name: Str200 | None = None
    site_address: Annotated[str, Field(max_length=500)] | None = None
    gps_lat: Decimal | None = Field(None, ge=-90, le=90, max_digits=9, decimal_places=6)
    gps_lng: Decimal | None = Field(None, ge=-180, le=180, max_digits=9, decimal_places=6)
    building_type: Str200 | None = None
    contract_value: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=2)
    currency: str = Field("EUR", pattern=r"^[A-Z]{3}$")
    start_date: date | None = None
    end_date: date | None = None
    project_manager_id: UUID | None = None
    site_manager_id: UUID | None = None
    foreman_id: UUID | None = None
    description: Annotated[str, Field(max_length=5000)] | None = None

    @model_validator(mode="after")
    def _dates(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("Termín ukončenia nemôže byť pred termínom začiatku.")
        return self


class ProjectCreate(ProjectFields):
    project_number: str = Field(min_length=1, max_length=50, description="Interné číslo projektu")
    name: str = Field(min_length=2, max_length=300, description="Názov stavby")
    status: ProjectStatus = ProjectStatus.preparation


class ProjectUpdate(ProjectFields):
    project_number: str | None = Field(None, min_length=1, max_length=50)
    name: str | None = Field(None, min_length=2, max_length=300)
    status: ProjectStatus | None = None
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")
    version: int = Field(ge=1)


class Project(BaseModel):
    id: UUID
    organization_id: UUID
    project_number: str
    name: str
    client_name: str | None
    investor_name: str | None
    site_address: str | None
    gps_lat: Decimal | None
    gps_lng: Decimal | None
    building_type: str | None
    contract_value: Decimal | None
    currency: str
    start_date: date | None
    end_date: date | None
    project_manager_id: UUID | None
    site_manager_id: UUID | None
    foreman_id: UUID | None
    status: ProjectStatus
    description: str | None
    version: int
    created_at: datetime
    updated_at: datetime


class ProjectMemberAdd(StrictModel):
    user_id: UUID
    project_role: str = Field("member", pattern=r"^[a-z_]{2,50}$")
    valid_from: date | None = None
    valid_until: date | None = None


class ProjectMember(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str | None
    email: str | None
    project_role: str
    valid_from: date | None
    valid_until: date | None


# --------------------------------------------------------------- audit
class AuditEntry(BaseModel):
    id: int
    table_schema: str
    table_name: str
    record_id: str | None
    action: str
    old_values: dict | None
    new_values: dict | None
    actor_user_id: UUID | None
    request_id: str | None
    created_at: datetime


class Page[T](BaseModel):
    items: list[T]
    limit: int
    offset: int
