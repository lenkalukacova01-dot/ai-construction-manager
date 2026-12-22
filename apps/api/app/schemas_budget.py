"""Schémy pre rozpočty, skutočné náklady a ekonomické ukazovatele."""
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from .schemas import StrictModel

CODE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$"
Qty = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=4)]
UnitMoney = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=4)]


class BudgetStatus(StrEnum):
    draft = "draft"
    approved = "approved"
    superseded = "superseded"


class CostType(StrEnum):
    material = "material"
    labor = "labor"
    subcontract = "subcontract"
    equipment = "equipment"
    other = "other"


class CostSource(StrEnum):
    manual = "manual"
    invoice = "invoice"
    timesheet = "timesheet"
    warehouse = "warehouse"
    import_ = "import"
    fleet = "fleet"


# --------------------------------------------------------------- rozpočty
class BudgetCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    copy_from_id: UUID | None = Field(None, description="Skopírovať položky z existujúcej verzie")


class BudgetUpdate(StrictModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    notes: str | None = Field(None, max_length=5000)
    version: int = Field(ge=1)


class BudgetApprove(StrictModel):
    version: int = Field(ge=1)


class Budget(BaseModel):
    id: UUID
    project_id: UUID
    version_no: int
    name: str
    status: BudgetStatus
    notes: str | None
    approved_at: datetime | None
    approved_by: UUID | None
    item_count: int
    total_cost: Decimal
    total_price: Decimal
    version: int
    created_at: datetime
    updated_at: datetime


class BudgetItemFields(StrictModel):
    position: int | None = Field(None, ge=0, le=1_000_000)
    section: str | None = Field(None, max_length=200)
    unit_cost: UnitMoney | None = None
    unit_price: UnitMoney | None = None
    cost_type: CostType | None = None
    note: str | None = Field(None, max_length=2000)


class BudgetItemCreate(BudgetItemFields):
    code: str = Field(pattern=CODE_PATTERN)
    name: str = Field(min_length=1, max_length=500)
    unit: str = Field(min_length=1, max_length=20)
    quantity: Qty


class BudgetItemUpdate(BudgetItemFields):
    code: str | None = Field(None, pattern=CODE_PATTERN)
    name: str | None = Field(None, min_length=1, max_length=500)
    unit: str | None = Field(None, min_length=1, max_length=20)
    quantity: Qty | None = None
    version: int = Field(ge=1)


class BudgetItem(BaseModel):
    id: UUID
    budget_id: UUID
    position: int
    code: str
    section: str | None
    name: str
    unit: str
    quantity: Decimal
    unit_cost: Decimal
    unit_price: Decimal
    cost_type: CostType
    total_cost: Decimal
    total_price: Decimal
    note: str | None
    version: int


class BudgetDetail(Budget):
    items: list[BudgetItem]


class ImportRowError(BaseModel):
    row: int
    message: str


class ImportResult(BaseModel):
    imported: int


# --------------------------------------------------------------- náklady
class CostFields(StrictModel):
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    supplier_name: str | None = Field(None, max_length=300)
    document_number: str | None = Field(None, max_length=100)


class CostCreate(CostFields):
    entry_date: date
    cost_type: CostType
    amount: Decimal = Field(max_digits=14, decimal_places=2, description="Suma bez DPH; záporná = dobropis")
    description: str = Field(min_length=1, max_length=1000)


class CostUpdate(CostFields):
    entry_date: date | None = None
    cost_type: CostType | None = None
    amount: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    description: str | None = Field(None, min_length=1, max_length=1000)
    archived: bool | None = Field(None, description="True = stornovať (archivovať) náklad")
    version: int = Field(ge=1)


class Cost(BaseModel):
    id: UUID
    project_id: UUID
    entry_date: date
    budget_code: str | None
    cost_type: CostType
    amount: Decimal
    currency: str
    supplier_name: str | None
    document_number: str | None
    description: str
    source: str
    archived: bool
    version: int
    created_at: datetime
    created_by: UUID | None


# --------------------------------------------------------------- ukazovatele
class TypeIndicator(BaseModel):
    planned_cost: Decimal
    actual_cost: Decimal


class ItemIndicator(BaseModel):
    code: str
    name: str | None
    in_budget: bool
    planned_cost: Decimal
    actual_cost: Decimal
    variance: Decimal
    consumption_pct: Decimal | None
    change_cost: Decimal = Decimal(0)              # odhadovaný náklad schválených zmenových listov s týmto kódom
    change_price: Decimal = Decimal(0)
    revised_planned_cost: Decimal | None = None
    revised_variance: Decimal | None = None


class ChangeImpact(BaseModel):
    approved_count: int
    approved_price: Decimal
    approved_cost: Decimal
    lines_without_cost: int
    pending_price: Decimal
    extension_days: int


class Indicators(BaseModel):
    project_id: UUID
    currency: str
    contract_value: Decimal | None
    approved_budget_id: UUID | None
    approved_budget_version: int | None
    budget_price_total: Decimal | None
    contract_vs_budget_price: Decimal | None
    planned_cost: Decimal | None
    planned_margin: Decimal | None
    planned_margin_pct: Decimal | None
    actual_cost: Decimal
    cost_variance: Decimal | None
    budget_consumption_pct: Decimal | None
    unbudgeted_cost: Decimal
    forecast_cost: Decimal
    forecast_margin: Decimal | None
    forecast_margin_pct: Decimal | None
    by_cost_type: dict[CostType, TypeIndicator]
    items: list[ItemIndicator]
    changes: ChangeImpact | None = None
    revised_contract_value: Decimal | None = None
    revised_planned_cost: Decimal | None = None
    revised_planned_margin: Decimal | None = None
    revised_planned_margin_pct: Decimal | None = None
    revised_consumption_pct: Decimal | None = None
