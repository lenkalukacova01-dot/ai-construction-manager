"""Schémy pre sklad: sklady, katalóg materiálu, zásoby a pohyby."""
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from .schemas import StrictModel
from .schemas_budget import CODE_PATTERN, CostType

Qty = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=4)]
QtyOrZero = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)]
Price = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)]
Day = date          # pole s názvom „date“ by typ prekrylo
WH_CODE = r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,19}$"


WarehouseKind = Literal["main", "site", "container", "yard", "external"]
ItemType = Literal["consumable", "tool", "small_asset", "packaging"]
Lat = Annotated[float, Field(ge=-90, le=90)]
Lng = Annotated[float, Field(ge=-180, le=180)]


class _WarehouseExtra(StrictModel):
    gps_lat: Lat | None = None
    gps_lng: Lng | None = None
    keeper_employee_id: UUID | None = None


class WarehouseIn(_WarehouseExtra):
    kind: WarehouseKind = "main"
    code: str = Field(pattern=WH_CODE)
    name: str = Field(min_length=2, max_length=200)
    address: str | None = Field(None, max_length=300)
    project_id: UUID | None = None


class WarehouseUpdate(_WarehouseExtra):
    kind: WarehouseKind | None = None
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
    item_count: int
    kind: str
    gps_lat: float | None
    gps_lng: float | None
    keeper_employee_id: UUID | None
    keeper_name: str | None
    version: int


class _MaterialExtra(StrictModel):
    category: str | None = Field(None, min_length=1, max_length=100)
    manufacturer: str | None = Field(None, max_length=200)
    catalog_number: str | None = Field(None, max_length=100)
    serial_number: str | None = Field(None, max_length=100)
    purchase_price: Price | None = None
    supplier_id: UUID | None = None
    project_id: UUID | None = None
    default_location_id: UUID | None = None
    technical_params: str | None = Field(None, max_length=4000)
    note: str | None = Field(None, max_length=2000)


class MaterialIn(_MaterialExtra):
    item_type: ItemType = "consumable"
    requires_approval: bool = False
    code: str = Field(pattern=CODE_PATTERN)
    name: str = Field(min_length=2, max_length=200)
    unit: str = Field(min_length=1, max_length=20)
    cost_type: CostType = CostType.material
    min_quantity: QtyOrZero = Decimal(0)


class MaterialUpdate(_MaterialExtra):
    item_type: ItemType | None = None
    requires_approval: bool | None = None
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
    item_type: str
    category: str | None
    manufacturer: str | None
    catalog_number: str | None
    serial_number: str | None
    purchase_price: Decimal | None
    supplier_id: UUID | None
    supplier_name: str | None
    project_id: UUID | None
    default_location_id: UUID | None
    technical_params: str | None
    note: str | None
    requires_approval: bool
    qr_token: str | None
    photo_id: UUID | None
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
    doc_no: str | None
    location_code: str | None
    quantity_before: Decimal | None
    quantity_after: Decimal | None
    reason: str | None
    person_name: str | None
    author_name: str | None
    vehicle_id: UUID | None
    vehicle_code: str | None
    trip_id: UUID | None
    transfer_id: UUID | None
    request_id: UUID | None
    inventory_id: UUID | None
    occurred_at: datetime | None
    confirmed_at: datetime | None
    confirmed_by_name: str | None
    can_confirm: bool
    file_ids: list[UUID]


# ------------------------------------------------------------ pozície
class ZoneIn(StrictModel):
    code: str = Field(pattern=WH_CODE)
    name: str = Field(min_length=1, max_length=100)


class ZoneUpdate(StrictModel):
    code: str | None = Field(None, pattern=WH_CODE)
    name: str | None = Field(None, min_length=1, max_length=100)
    is_active: bool | None = None
    version: int


class LocationIn(StrictModel):
    code: str = Field(pattern=CODE_PATTERN)
    zone_id: UUID | None = None
    rack: str | None = Field(None, min_length=1, max_length=40)
    note: str | None = Field(None, max_length=300)


class LocationUpdate(StrictModel):
    code: str | None = Field(None, pattern=CODE_PATTERN)
    zone_id: UUID | None = None
    rack: str | None = Field(None, min_length=1, max_length=40)
    note: str | None = Field(None, max_length=300)
    is_active: bool | None = None
    version: int


# ------------------------------------------------------------ operácie (web aj mobil)
OperationKind = Literal["receive", "issue", "transfer", "return", "writeoff", "complaint", "lend", "lend_return"]


class OperationIn(StrictModel):
    """`id` určuje klient; opakované odoslanie toho istého id nič nezdvojí."""
    id: UUID
    kind: OperationKind
    warehouse_id: UUID
    material_id: UUID
    quantity: Qty
    location_id: UUID | None = None
    to_warehouse_id: UUID | None = None
    to_location_id: UUID | None = None
    project_id: UUID | None = None
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    unit_price: Price | None = None
    date: Day | None = None
    occurred_at: AwareDatetime | None = None
    person_employee_id: UUID | None = None
    vehicle_id: UUID | None = None
    trip_id: UUID | None = None
    supplier_name: str | None = Field(None, max_length=300)
    document_number: str | None = Field(None, max_length=100)
    reason: str | None = Field(None, max_length=500)
    note: str | None = Field(None, max_length=1000)
    source: Literal["web", "scan", "offline"] = "web"

    @model_validator(mode="after")
    def _complete(self):
        if self.kind in ("issue", "return") and self.project_id is None:
            raise ValueError("Vyberte stavbu.")
        if self.kind in ("writeoff", "complaint") and len((self.reason or "").strip()) < 3:
            raise ValueError("Uveďte dôvod.")
        if self.kind in ("lend", "lend_return") and self.person_employee_id is None:
            raise ValueError("Vyberte osobu.")
        if self.kind == "transfer" and self.to_warehouse_id is None and self.to_location_id is None:
            raise ValueError("Vyberte cieľový sklad alebo pozíciu.")
        return self


class DecisionIn(StrictModel):
    approve: bool
    note: str | None = Field(None, max_length=500)


# ------------------------------------------------------------ inventúra
class InventoryIn(StrictModel):
    warehouse_id: UUID
    name: str = Field(min_length=2, max_length=200)
    kind: Literal["regular", "extraordinary"] = "regular"
    scope: Literal["full", "category", "items", "zone", "location"] = "full"
    scope_category: str | None = Field(None, max_length=100)
    scope_materials: list[UUID] | None = Field(None, max_length=2000)
    scope_zone_id: UUID | None = None
    scope_location_id: UUID | None = None
    starts_on: date
    deadline: date
    workers: list[UUID] = Field(default_factory=list, max_length=200)
    blind: bool = False
    repeat_months: int | None = Field(None, ge=1, le=60)
    note: str | None = Field(None, max_length=2000)

    @model_validator(mode="after")
    def _scope(self):
        need = {"category": "scope_category", "items": "scope_materials", "zone": "scope_zone_id", "location": "scope_location_id"}
        for scope, field in need.items():
            if self.scope == scope and not getattr(self, field):
                raise ValueError("Doplňte rozsah inventúry.")
            if self.scope != scope:
                setattr(self, field, None)
        if self.deadline < self.starts_on:
            raise ValueError("Termín ukončenia je skôr ako začiatok.")
        return self


class InventoryUpdate(InventoryIn):
    version: int


class CountIn(StrictModel):
    id: UUID
    material_id: UUID
    location_id: UUID | None = None
    mode: Literal["set", "add"] = "set"
    quantity: QtyOrZero
    counted_at: AwareDatetime | None = None
    note: str | None = Field(None, max_length=500)


class ReopenIn(StrictModel):
    line_ids: list[UUID] = Field(default_factory=list, max_length=5000)
    note: str | None = Field(None, max_length=1000)


class ApproveInventoryIn(StrictModel):
    version: int
    missing_as_zero: bool = False
    note: str | None = Field(None, max_length=1000)


# ------------------------------------------------------------ nastavenia, potreba, súbory, etikety
class StockSettingsUpdate(StrictModel):
    approval_value: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)] | None = None
    approve_writeoff: bool | None = None
    approve_complaint: bool | None = None
    separate_approver: bool | None = None
    inventory_diff_value: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)] | None = None
    unusual_factor: Annotated[Decimal, Field(ge=Decimal("1.5"), le=100, max_digits=5, decimal_places=2)] | None = None
    unused_days: int | None = Field(None, ge=14, le=3650)
    confirm_days: int | None = Field(None, ge=0, le=90)
    horizon_days: int | None = Field(None, ge=7, le=180)
    version: int


class NeedIn(StrictModel):
    material_id: UUID
    quantity: Qty
    activity_id: UUID | None = None
    needed_on: date | None = None
    note: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _when(self):
        if self.activity_id is None and self.needed_on is None:
            raise ValueError("Zadajte termín alebo činnosť harmonogramu.")
        return self


class StockFileStart(StrictModel):
    kind: Literal["photo", "document", "movement"]
    request_id: UUID | None = None
    title: str | None = Field(None, max_length=200)
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: Literal["application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic"]
    size_bytes: int = Field(gt=0, le=25 * 1024 * 1024)


Mm = Annotated[float, Field(ge=0, le=60)]


class LabelsIn(StrictModel):
    target: Literal["materials", "locations"] = "materials"
    ids: list[UUID] | None = Field(None, max_length=2000)
    q: str | None = Field(None, max_length=100)
    item_type: ItemType | None = None
    category: str | None = Field(None, max_length=100)
    manufacturer: str | None = Field(None, max_length=200)
    warehouse_id: UUID | None = None
    address: str | None = Field(None, max_length=200)
    zone_id: UUID | None = None
    rack: str | None = Field(None, max_length=40)
    location_id: UUID | None = None
    stock_state: Literal["all", "in_stock", "empty", "below_minimum"] = "all"
    printer: Literal["a4", "thermal"] = "a4"
    width: float = Field(70, ge=20, le=210)
    height: float = Field(37, ge=12, le=297)
    margin_top: Mm = 0
    margin_left: Mm = 0
    gap_x: Mm = 0
    gap_y: Mm = 0
    skip: int = Field(0, ge=0, le=200)
    copies: int = Field(1, ge=1, le=50)
    border: bool = False
