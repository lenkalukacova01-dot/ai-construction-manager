"""Schémy pre dodávateľov a objednávky."""
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from .schemas import StrictModel
from .schemas_budget import CODE_PATTERN
from .validators import iban_ok, ico_checksum_ok

Qty = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=4)]
Price = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)]
Score = Annotated[int, Field(ge=1, le=5)]
VAT_RATES = (Decimal(0), Decimal(5), Decimal(19), Decimal(23))


class SupplierKind(StrEnum):
    supplier = "supplier"
    subcontractor = "subcontractor"
    both = "both"


class PoStatus(StrEnum):
    draft = "draft"
    submitted = "submitted"
    approved = "approved"
    partially_received = "partially_received"
    received = "received"
    closed = "closed"
    cancelled = "cancelled"


# ------------------------------------------------------------ dodávatelia
class SupplierIn(StrictModel):
    kind: SupplierKind = SupplierKind.supplier
    name: str = Field(min_length=2, max_length=200)
    ico: str | None = Field(None, pattern=r"^\d{8}$")
    dic: str | None = Field(None, pattern=r"^\d{10}$")
    ic_dph: str | None = Field(None, pattern=r"^[A-Z]{2}[0-9A-Z]{2,12}$")
    address: str | None = Field(None, max_length=300)
    contact_person: str | None = Field(None, max_length=200)
    email: str | None = Field(None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(None, pattern=r"^[+0-9 ()/-]{5,30}$")
    iban: str | None = Field(None, pattern=r"^[A-Z]{2}[0-9]{2}[A-Z0-9]{10,30}$")
    trades: str | None = Field(None, max_length=500)
    note: str | None = Field(None, max_length=2000)

    @field_validator("ico")
    @classmethod
    def _ico(cls, v: str | None) -> str | None:
        if v and not ico_checksum_ok(v):
            raise ValueError("IČO nemá platný kontrolný súčet.")
        return v

    @field_validator("iban", mode="before")
    @classmethod
    def _iban_norm(cls, v):
        return v.replace(" ", "").upper() if isinstance(v, str) else v

    @field_validator("iban")
    @classmethod
    def _iban(cls, v: str | None) -> str | None:
        if v and not iban_ok(v):
            raise ValueError("IBAN nemá platný kontrolný súčet.")
        return v


class SupplierUpdate(SupplierIn):
    kind: SupplierKind | None = None
    name: str | None = Field(None, min_length=2, max_length=200)
    is_active: bool | None = None
    version: int


class Supplier(BaseModel):
    id: UUID
    kind: SupplierKind
    name: str
    ico: str | None
    dic: str | None
    ic_dph: str | None
    address: str | None
    contact_person: str | None
    email: str | None
    phone: str | None
    iban: str | None
    trades: str | None
    note: str | None
    is_active: bool
    version: int
    rating: Decimal | None        # priemer všetkých hodnotení (1–5)
    evaluations: int
    orders: int                   # objednávky, ktoré smie používateľ vidieť
    can_manage: bool = False


class EvaluationIn(StrictModel):
    project_id: UUID | None = None
    price_score: Score
    quality_score: Score
    deadline_score: Score
    communication_score: Score
    comment: str | None = Field(None, max_length=2000)


class Evaluation(BaseModel):
    id: UUID
    project_id: UUID | None
    project_number: str | None
    price_score: int
    quality_score: int
    deadline_score: int
    communication_score: int
    average: Decimal
    comment: str | None
    author_name: str | None
    created_at: datetime
    own: bool


class SupplierDetail(Supplier):
    evaluation_list: list[Evaluation]
    order_list: list["OrderSummary"]


class ProcurementSettings(BaseModel):
    approval_limit: Decimal | None
    allow_self_approval: bool
    can_manage: bool


class ProcurementSettingsIn(StrictModel):
    approval_limit: Decimal | None = Field(None, ge=0, max_digits=14, decimal_places=2)
    allow_self_approval: bool = False


# ------------------------------------------------------------ objednávky
class LineIn(StrictModel):
    material_id: UUID | None = None
    description: str = Field(min_length=1, max_length=500)
    unit: str = Field("ks", min_length=1, max_length=20)
    quantity: Qty
    unit_price: Price
    vat_rate: Decimal = Decimal("23")
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    position: int | None = Field(None, ge=0, le=100000)

    @field_validator("vat_rate")
    @classmethod
    def _rate(cls, v: Decimal) -> Decimal:
        if v not in VAT_RATES:
            raise ValueError("Sadzba DPH musí byť 0, 5, 19 alebo 23 %.")
        return v


class LineUpdate(StrictModel):
    material_id: UUID | None = None
    description: str | None = Field(None, min_length=1, max_length=500)
    unit: str | None = Field(None, min_length=1, max_length=20)
    quantity: Qty | None = None
    unit_price: Price | None = None
    vat_rate: Decimal | None = None
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    position: int | None = Field(None, ge=0, le=100000)
    version: int

    @field_validator("vat_rate")
    @classmethod
    def _rate(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v not in VAT_RATES:
            raise ValueError("Sadzba DPH musí byť 0, 5, 19 alebo 23 %.")
        return v


class OrderIn(StrictModel):
    supplier_id: UUID
    title: str = Field(min_length=2, max_length=200)
    delivery_date: date | None = None
    delivery_address: str | None = Field(None, max_length=300)
    note: str | None = Field(None, max_length=2000)
    lines: list[LineIn] = Field(default_factory=list, max_length=500)


class OrderUpdate(StrictModel):
    supplier_id: UUID | None = None
    title: str | None = Field(None, min_length=2, max_length=200)
    delivery_date: date | None = None
    delivery_address: str | None = Field(None, max_length=300)
    note: str | None = Field(None, max_length=2000)
    version: int


class VersionIn(StrictModel):
    version: int


class DecisionIn(StrictModel):
    approve: bool
    reason: str | None = Field(None, max_length=500)
    version: int


class CancelIn(StrictModel):
    reason: str = Field(min_length=3, max_length=500)
    version: int


class ReceiveLine(StrictModel):
    line_id: UUID
    quantity: Qty


class ReceiveIn(StrictModel):
    received_on: date
    delivery_note: str | None = Field(None, max_length=100)
    warehouse_id: UUID | None = None   # príjem materiálových položiek na sklad
    note: str | None = Field(None, max_length=1000)
    lines: list[ReceiveLine] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _unique(self):
        if len({x.line_id for x in self.lines}) != len(self.lines):
            raise ValueError("Každú položku uveďte v príjme iba raz.")
        return self


class Line(BaseModel):
    id: UUID
    position: int
    material_id: UUID | None
    material_code: str | None
    description: str
    unit: str
    quantity: Decimal
    unit_price: Decimal
    vat_rate: Decimal
    net_amount: Decimal
    budget_code: str | None
    received_qty: Decimal
    version: int


class Receipt(BaseModel):
    id: UUID
    line_id: UUID
    description: str
    quantity: Decimal
    unit: str
    received_on: date
    delivery_note: str | None
    warehouse_name: str | None
    stock_movement_id: UUID | None
    author_name: str | None
    created_at: datetime


class LinkedInvoice(BaseModel):
    id: UUID
    number: str | None
    status: str
    issue_date: date
    total_net: Decimal
    total_gross: Decimal


class OrderSummary(BaseModel):
    id: UUID
    project_id: UUID
    project_number: str | None
    project_name: str | None
    supplier_id: UUID
    supplier_name: str
    number: str | None
    title: str
    status: PoStatus
    currency: str
    delivery_date: date | None
    total_net: Decimal
    total_vat: Decimal
    total_gross: Decimal
    submitted_by_name: str | None
    approved_by_name: str | None
    approved_at: datetime | None
    rejection_reason: str | None
    created_at: datetime
    version: int
    can_approve: bool


class OrderDetail(OrderSummary):
    delivery_address: str | None
    note: str | None
    cancel_reason: str | None
    lines: list[Line]
    receipts: list[Receipt]
    invoices: list[LinkedInvoice]
    invoiced_net: Decimal          # schválené prijaté faktúry k objednávke (bez DPH)
    invoice_difference: Decimal    # faktúry − objednávka (kladné = fakturované viac)
    received_value: Decimal        # hodnota prijatých množstiev (bez DPH)
    can_edit: bool
    can_submit: bool
    can_cancel: bool
    can_receive: bool
    can_close: bool


class ProjectProcurement(BaseModel):
    currency: str
    ordered_net: Decimal       # schválené objednávky (bez storna)
    invoiced_net: Decimal      # z toho vyfakturované schválenými faktúrami
    committed_net: Decimal     # zaviazané náklady = objednané a ešte nevyfakturované
    waiting_approval: int
    orders: list[OrderSummary]


SupplierDetail.model_rebuild()
