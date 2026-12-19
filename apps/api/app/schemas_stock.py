"""Schémy pre sklad: sklady, katalóg materiálu, zásoby a pohyby."""
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from .schemas import StrictModel
from .schemas_budget import CODE_PATTERN, CostType

Qty = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=4)]
QtyOrZero = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)]
Price = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)]
WH_CODE = r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,19}$"


class WarehouseIn(StrictModel):
    code: str = Field(pattern=WH_CODE)
    name: str = Field(min_length=2, max_length=200)
    address: str | None = Field(None, max_length=300)
    project_id: UUID | None = None


class WarehouseUpdate(StrictModel):
    code: str | None = Field(None, pattern=WH_CODE)
    name: str | None = Field(None, min_length=2, max_length=200)
    address: str | None = Field(None, max_length=300)
    project_id: UUID | None = None
    is_active: bool | None = None
    version: int


class Warehouse(BaseModel):
    id: UUID
    code: str
    name: str
    address: str | None
    project_id: UUID | None
    project_number: str | None
    currency: str
    is_active: bool
    stock_value: Decimal
    version: int


class MaterialIn(StrictModel):
    code: str = Field(pattern=CODE_PATTERN)
    name: str = Field(min_length=2, max_length=200)
    unit: str = Field(min_length=1, max_length=20)
    cost_type: CostType = CostType.material
    min_quantity: QtyOrZero = Decimal(0)


class MaterialUpdate(StrictModel):
    code: str | None = Field(None, pattern=CODE_PATTERN)
    name: str | None = Field(None, min_length=2, max_length=200)
    unit: str | None = Field(None, min_length=1, max_length=20)
    cost_type: CostType | None = None
    min_quantity: QtyOrZero | None = None
    is_active: bool | None = None
    version: int


class Material(BaseModel):
    id: UUID
    code: str
    name: str
    unit: str
    cost_type: CostType
    min_quantity: Decimal
    is_active: bool
    total_quantity: Decimal
    total_value: Decimal
    below_minimum: bool
    version: int


class StockRow(BaseModel):
    warehouse_id: UUID
    warehouse_code: str
    material_id: UUID
    material_code: str
    material_name: str
    unit: str
    quantity: Decimal
    value: Decimal
    average_cost: Decimal | None


class ReceiptIn(StrictModel):
    material_id: UUID
    quantity: Qty
    unit_price: Price
    movement_date: date
    supplier_name: str | None = Field(None, max_length=300)
    document_number: str | None = Field(None, max_length=100)
    note: str | None = Field(None, max_length=1000)


class IssueIn(StrictModel):
    material_id: UUID
    quantity: Qty
    project_id: UUID
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    movement_date: date
    note: str | None = Field(None, max_length=1000)


class AdjustIn(StrictModel):
    material_id: UUID
    counted_quantity: QtyOrZero
    unit_price: Price | None = None
    movement_date: date
    note: str = Field(min_length=3, max_length=1000)


class ReverseIn(StrictModel):
    reason: str = Field(min_length=3, max_length=500)


class Movement(BaseModel):
    id: UUID
    seq: int
    warehouse_id: UUID
    warehouse_code: str | None
    material_id: UUID
    material_code: str | None
    material_name: str | None
    unit: str | None
    kind: str
    movement_date: date
    quantity: Decimal
    amount: Decimal
    unit_cost: Decimal
    currency: str
    project_id: UUID | None
    project_number: str | None
    budget_code: str | None
    supplier_name: str | None
    document_number: str | None
    note: str | None
    reverses_id: UUID | None
    reversed_by_id: UUID | None
    created_at: datetime
