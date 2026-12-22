# ruff: noqa: E501
"""Vstupné schémy vozového parku. Výstupy skladá router priamo z dotazov (čísla ako text, bez zaokrúhľovacích chýb)."""
from datetime import date, time
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, field_validator, model_validator

from .schemas import StrictModel
from .schemas_budget import CODE_PATTERN

Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Km = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=1)]
Hours = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=1)]
Category = Literal["car", "van", "truck", "machine", "forklift", "excavator", "trailer", "rented"]
FuelType = Literal["diesel", "petrol", "lpg", "cng", "electric", "hybrid", "none"]
MaintKind = Literal["service", "oil", "tires", "repair", "parts", "stk", "ek", "inspection", "revision", "insurance", "leasing", "rental", "other"]
CostKind = Literal["fuel", "service", "repair", "tires", "insurance", "leasing", "rental", "toll", "inspection", "other"]


def _upper(v: str | None) -> str | None:
    return " ".join(v.upper().split()) or None if v else None


class _VehicleFields(StrictModel):
    manufacturer: str | None = Field(None, max_length=100)
    model: str | None = Field(None, max_length=100)
    year: int | None = Field(None, ge=1950, le=2100)
    plate: str | None = Field(None, max_length=15)
    serial_number: str | None = Field(None, max_length=100)
    vin: str | None = Field(None, max_length=17)
    tank_liters: Decimal | None = Field(None, gt=0, max_digits=7, decimal_places=2)
    avg_consumption_km: Decimal | None = Field(None, gt=0, max_digits=6, decimal_places=2)
    avg_consumption_hour: Decimal | None = Field(None, gt=0, max_digits=6, decimal_places=2)
    responsible_employee_id: UUID | None = None
    location_text: str | None = Field(None, max_length=300)
    purchase_price: Money | None = None
    purchase_date: date | None = None
    note: str | None = Field(None, max_length=2000)

    _up = field_validator("plate", "vin")(_upper)


class VehicleIn(_VehicleFields):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,29}$")
    name: str = Field(min_length=2, max_length=200)
    category: Category
    fuel_type: FuelType = "diesel"
    odometer_km: Km = Decimal(0)
    engine_hours: Hours = Decimal(0)
    ownership: Literal["own", "leasing", "rental"] = "own"
    tech_state: Literal["ok", "needs_service", "broken", "out_of_service"] = "ok"
    tracking_enabled: bool = True
    track_outside_hours: bool = False


class VehicleUpdate(_VehicleFields):
    code: str | None = Field(None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,29}$")
    name: str | None = Field(None, min_length=2, max_length=200)
    category: Category | None = None
    fuel_type: FuelType | None = None
    odometer_km: Km | None = None
    engine_hours: Hours | None = None
    ownership: Literal["own", "leasing", "rental"] | None = None
    tech_state: Literal["ok", "needs_service", "broken", "out_of_service"] | None = None
    tracking_enabled: bool | None = None
    track_outside_hours: bool | None = None
    is_active: bool | None = None
    version: int


class AssignIn(StrictModel):
    project_id: UUID | None = None
    driver_employee_id: UUID | None = None
    note: str | None = Field(None, max_length=500)


class SettingsUpdate(StrictModel):
    tracking_enabled: bool | None = None
    purpose: str | None = Field(None, max_length=2000)
    legal_basis: str | None = Field(None, max_length=1000)
    workers_informed_on: date | None = None
    work_days: list[Annotated[int, Field(ge=1, le=7)]] | None = Field(None, min_length=1, max_length=7)
    work_from: time | None = None
    work_to: time | None = None
    retention_days: int | None = Field(None, ge=1, le=365)
    trip_location_days: int | None = Field(None, ge=1, le=1095)
    offline_minutes: int | None = Field(None, ge=2, le=1440)
    trip_gap_minutes: int | None = Field(None, ge=1, le=120)
    min_trip_km: Decimal | None = Field(None, ge=0, le=50)
    km_tolerance_pct: Decimal | None = Field(None, ge=1, le=100)
    consumption_tolerance_pct: Decimal | None = Field(None, ge=1, le=200)
    fuel_drop_liters: Decimal | None = Field(None, ge=1, le=1000)
    warn_days: int | None = Field(None, ge=1, le=180)
    warn_km: int | None = Field(None, ge=1, le=20000)
    warn_hours: int | None = Field(None, ge=1, le=1000)
    version: int


class GatewayIn(StrictModel):
    name: str = Field(min_length=2, max_length=100)
    kind: Literal["webhook", "api", "traccar", "mqtt", "tcp"] = "webhook"


class ActiveIn(StrictModel):
    is_active: bool
    version: int


class DeviceIn(StrictModel):
    external_id: str = Field(pattern=r"^[A-Za-z0-9._:-]{3,64}$")
    name: str | None = Field(None, max_length=100)
    vehicle_id: UUID | None = None
    fuel_source: Literal["gps", "can", "obd", "external", "api"] = "gps"


class DeviceUpdate(StrictModel):
    external_id: str | None = Field(None, pattern=r"^[A-Za-z0-9._:-]{3,64}$")
    name: str | None = Field(None, max_length=100)
    vehicle_id: UUID | None = None
    fuel_source: Literal["gps", "can", "obd", "external", "api"] | None = None
    is_active: bool | None = None
    version: int


class TripIn(StrictModel):
    started_at: AwareDatetime
    ended_at: AwareDatetime
    start_place: str | None = Field(None, max_length=300)
    end_place: str | None = Field(None, max_length=300)
    odometer_start: Km | None = None
    odometer_end: Km | None = None
    reported_km: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=2)
    driver_employee_id: UUID | None = None
    project_id: UUID | None = None
    purpose: str | None = Field(None, max_length=500)
    is_private: bool = False

    @model_validator(mode="after")
    def _km(self):
        if self.reported_km is None and (self.odometer_start is None or self.odometer_end is None):
            raise ValueError("Zadajte kilometre alebo začiatočný a konečný stav tachometra.")
        return self


class TripUpdate(StrictModel):
    version: int
    reason: str | None = Field(None, max_length=1000)
    purpose: str | None = Field(None, max_length=500)
    project_id: UUID | None = None
    reported_km: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=2)
    corrected_km: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=2)
    driver_employee_id: UUID | None = None
    start_place: str | None = Field(None, max_length=300)
    end_place: str | None = Field(None, max_length=300)
    is_private: bool | None = None
    status: Literal["cancelled"] | None = None


class FuelIn(StrictModel):
    fueled_at: AwareDatetime
    liters: Decimal = Field(gt=0, le=5000, max_digits=8, decimal_places=2)
    price_per_liter: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=4)
    total_net: Money | None = None
    fuel_type: FuelType | None = None
    station: str | None = Field(None, max_length=200)
    odometer_km: Km | None = None
    engine_hours: Hours | None = None
    full_tank: bool = True
    document_number: str | None = Field(None, max_length=100)
    on_invoice: bool = False
    driver_employee_id: UUID | None = None
    project_id: UUID | None = None
    client_id: UUID | None = None
    note: str | None = Field(None, max_length=1000)


class CostIn(StrictModel):
    kind: CostKind
    cost_date: date
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    supplier_name: str | None = Field(None, max_length=300)
    document_number: str | None = Field(None, max_length=100)
    description: str = Field(min_length=1, max_length=500)
    on_invoice: bool = False
    project_id: UUID | None = None
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)


class Allocation(StrictModel):
    project_id: UUID
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)


class AllocateIn(StrictModel):
    version: int
    items: list[Allocation] = Field(max_length=50)


class ReasonIn(StrictModel):
    reason: str = Field(min_length=3, max_length=1000)


class MaintenanceIn(StrictModel):
    kind: MaintKind
    title: str = Field(min_length=2, max_length=200)
    due_date: date | None = None
    due_km: Km | None = None
    due_hours: Hours | None = None
    interval_months: int | None = Field(None, ge=1, le=120)
    interval_km: int | None = Field(None, ge=1, le=1_000_000)
    interval_hours: int | None = Field(None, ge=1, le=100_000)
    fault_id: UUID | None = None
    note: str | None = Field(None, max_length=2000)

    @model_validator(mode="after")
    def _due(self):
        if self.due_date is None and self.due_km is None and self.due_hours is None:
            raise ValueError("Zadajte termín: dátum, kilometre alebo motohodiny.")
        return self


class MaintenanceUpdate(StrictModel):
    version: int
    title: str | None = Field(None, min_length=2, max_length=200)
    status: Literal["cancelled"] | None = None
    due_date: date | None = None
    due_km: Km | None = None
    due_hours: Hours | None = None
    note: str | None = Field(None, max_length=2000)


class MaintenanceDone(StrictModel):
    version: int
    done_date: date
    done_km: Km | None = None
    done_hours: Hours | None = None
    cost_net: Money | None = None
    supplier_name: str | None = Field(None, max_length=300)
    document_number: str | None = Field(None, max_length=100)
    on_invoice: bool = False
    project_id: UUID | None = None
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    note: str | None = Field(None, max_length=2000)


class FaultIn(StrictModel):
    title: str = Field(min_length=3, max_length=200)
    description: str | None = Field(None, max_length=2000)
    severity: Literal["low", "medium", "critical"] = "medium"


class FaultUpdate(StrictModel):
    version: int
    status: Literal["open", "in_service", "resolved"]
    resolution: str | None = Field(None, max_length=2000)


class WorkLogIn(StrictModel):
    project_id: UUID
    work_date: date
    hours: Decimal = Field(gt=0, le=24, max_digits=6, decimal_places=2)
    idle_hours: Decimal = Field(Decimal(0), ge=0, le=24, max_digits=6, decimal_places=2)
    operator_employee_id: UUID | None = None
    description: str | None = Field(None, max_length=500)


class FleetFileStart(StrictModel):
    kind: Literal["photo", "document", "receipt", "fault"]
    ref_id: UUID | None = None
    title: str | None = Field(None, max_length=200)
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: Literal["application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic"]
    size_bytes: int = Field(gt=0, le=25 * 1024 * 1024)


Row = dict[str, Any]
