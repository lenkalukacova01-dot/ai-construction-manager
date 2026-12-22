"""Schémy pre faktúry, úhrady a cash flow."""
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from .schemas import StrictModel
from .schemas_budget import CODE_PATTERN, CostType
from .validators import ico_checksum_ok

Qty = Annotated[Decimal, Field(max_digits=14, decimal_places=4)]
Price = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)]
Money = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]


class Direction(StrEnum):
    received = "received"
    issued = "issued"


class VatMode(StrEnum):
    standard = "standard"
    reverse_charge = "reverse_charge"
    exempt = "exempt"


class InvoiceStatus(StrEnum):
    draft = "draft"
    approved = "approved"
    cancelled = "cancelled"


class PaymentMethod(StrEnum):
    bank = "bank"
    cash = "cash"
    card = "card"
    offset = "offset"


class Partner(StrictModel):
    partner_name: str | None = Field(None, min_length=2, max_length=200)
    partner_ico: str | None = Field(None, pattern=r"^\d{8}$")
    partner_dic: str | None = Field(None, pattern=r"^\d{10}$")
    partner_ic_dph: str | None = Field(None, pattern=r"^[A-Z]{2}[0-9A-Z]{2,12}$")
    partner_address: str | None = Field(None, min_length=3, max_length=300)

    @field_validator("partner_ico")
    @classmethod
    def _ico(cls, v: str | None) -> str | None:
        if v and not ico_checksum_ok(v):
            raise ValueError("IČO má nesprávnu kontrolnú číslicu.")
        return v


class InvoiceCreate(Partner):
    direction: Direction
    partner_name: str = Field(min_length=2, max_length=200)
    number: str | None = Field(None, min_length=1, max_length=40)
    issue_date: date
    tax_point_date: date | None = None
    due_date: date
    vat_mode: VatMode = VatMode.standard
    variable_symbol: str | None = Field(None, pattern=r"^\d{1,10}$")
    note: str | None = Field(None, max_length=2000)
    purchase_order_id: UUID | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.purchase_order_id and self.direction != Direction.received:
            raise ValueError("K objednávke možno priradiť iba prijatú faktúru.")
        if self.direction == Direction.received and not self.number:
            raise ValueError("Zadajte číslo faktúry dodávateľa.")
        if self.due_date < self.issue_date:
            raise ValueError("Splatnosť nemôže byť pred dátumom vystavenia.")
        return self


class InvoiceUpdate(Partner):
    number: str | None = Field(None, min_length=1, max_length=40)
    issue_date: date | None = None
    tax_point_date: date | None = None
    due_date: date | None = None
    vat_mode: VatMode | None = None
    variable_symbol: str | None = Field(None, pattern=r"^\d{1,10}$")
    note: str | None = Field(None, max_length=2000)
    purchase_order_id: UUID | None = None
    version: int


class LineIn(StrictModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Qty
    unit: str = Field("ks", min_length=1, max_length=20)
    unit_price: Price
    vat_rate: Decimal = Field(Decimal("23"))
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    cost_type: CostType = CostType.material

    @field_validator("vat_rate")
    @classmethod
    def _rate(cls, v: Decimal) -> Decimal:
        if v not in (Decimal(0), Decimal(5), Decimal(19), Decimal(23)):
            raise ValueError("Sadzba DPH musí byť 0, 5, 19 alebo 23 %.")
        return v

    @field_validator("quantity")
    @classmethod
    def _qty(cls, v: Decimal) -> Decimal:
        if v == 0:
            raise ValueError("Množstvo nemôže byť nulové.")
        return v


class Line(BaseModel):
    id: UUID
    position: int
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    vat_rate: Decimal
    budget_code: str | None
    cost_type: CostType
    net_amount: Decimal


class Payment(BaseModel):
    id: UUID
    paid_on: date
    amount: Decimal
    method: PaymentMethod
    note: str | None
    created_at: datetime


class PaymentIn(StrictModel):
    paid_on: date
    amount: Money
    method: PaymentMethod = PaymentMethod.bank
    note: str | None = Field(None, max_length=500)


class Invoice(BaseModel):
    id: UUID
    project_id: UUID
    project_number: str | None
    project_name: str | None
    direction: Direction
    number: str | None
    partner_name: str
    partner_ico: str | None
    partner_dic: str | None
    partner_ic_dph: str | None
    partner_address: str | None = None
    issue_date: date
    tax_point_date: date
    due_date: date
    currency: str
    vat_mode: VatMode
    variable_symbol: str | None
    note: str | None
    status: InvoiceStatus
    approved_at: datetime | None
    cancel_reason: str | None
    total_net: Decimal
    total_vat: Decimal
    total_gross: Decimal
    paid_amount: Decimal
    remaining: Decimal
    payment_state: str  # unpaid | partial | paid | none
    overdue: bool
    version: int
    can_edit: bool
    can_approve: bool
    purchase_order_id: UUID | None = None
    purchase_order_number: str | None = None


class VatRow(BaseModel):
    vat_rate: Decimal
    net: Decimal
    vat: Decimal


class InvoiceMarks(BaseModel):
    signature: str | None   # PNG v base64
    stamp: str | None       # PNG v base64
    created_at: datetime
    created_by_name: str | None


class MarksIn(StrictModel):
    signature: str | None = Field(None, min_length=1, max_length=700_000, description="Vlastnoručný podpis: PNG v base64")
    use_stamp: bool = False


class InvoiceDetail(Invoice):
    lines: list[Line]
    payments: list[Payment]
    vat_summary: list[VatRow]
    marks: InvoiceMarks | None = None
    can_mark: bool = False          # vystavená vydaná faktúra a oprávnenie vystavovať
    stamp_available: bool = False


class CancelBody(StrictModel):
    reason: str = Field(min_length=3, max_length=500)


class ApproveBody(StrictModel):
    version: int


class CashFlowRow(BaseModel):
    month: date
    currency: str
    income_actual: Decimal
    expense_actual: Decimal
    income_expected: Decimal
    expense_expected: Decimal


class CashFlow(BaseModel):
    rows: list[CashFlowRow]
    receivables_overdue: dict[str, Decimal]
    payables_overdue: dict[str, Decimal]
