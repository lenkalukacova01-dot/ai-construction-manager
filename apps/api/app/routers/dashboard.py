"""Firemný dashboard: súhrnná ekonomika projektov a mesačné náklady."""
import json
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from psycopg import AsyncConnection
from pydantic import BaseModel

from ..deps import user_db
from ..schemas import ProjectStatus

router = APIRouter(tags=["Dashboard"])


class OverviewProject(BaseModel):
    project_id: UUID
    project_number: str
    name: str
    status: ProjectStatus
    currency: str
    contract_value: Decimal | None
    has_budget: bool
    planned_cost: Decimal | None
    actual_cost: Decimal
    forecast_cost: Decimal
    unbudgeted_cost: Decimal
    budget_consumption_pct: Decimal | None
    forecast_margin: Decimal | None
    forecast_margin_pct: Decimal | None


class OverviewTotals(BaseModel):
    currency: str
    project_count: int
    contract_value: Decimal | None
    planned_cost: Decimal | None
    actual_cost: Decimal
    forecast_cost: Decimal
    unbudgeted_cost: Decimal
    over_budget_count: int
    negative_forecast_count: int
    forecast_margin: Decimal | None
    forecast_margin_pct: Decimal | None


class MonthlyCost(BaseModel):
    month: str
    currency: str
    amount: Decimal


class CompanyOverview(BaseModel):
    margin_visible: bool
    totals: list[OverviewTotals]
    projects: list[OverviewProject]
    monthly_costs: list[MonthlyCost]
    month_from: str
    month_to: str


@router.get("/organizations/{org_id}/dashboard/economics", response_model=CompanyOverview,
            summary="Ekonomika projektov firmy (iba projekty s prístupom k ekonomike)")
async def company_economics(org_id: UUID, conn: AsyncConnection = Depends(user_db),
                            status: list[ProjectStatus] | None = Query(None),
                            month_to: date | None = Query(None, description="Posledný mesiac grafu (predvolene aktuálny)")
                            ) -> CompanyOverview:
    statuses = [s.value for s in status] if status else None
    row = await (await conn.execute(
        "SELECT controlling.company_overview(%s, %s::projects.project_status[], %s)::text AS j",
        [org_id, statuses, month_to])).fetchone()
    return CompanyOverview(**json.loads(row["j"], parse_float=Decimal))
