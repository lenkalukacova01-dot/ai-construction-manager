"""Skutočné náklady projektu a ekonomické ukazovatele."""
import json
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import AsyncConnection, sql

from ..deps import user_db
from ..schemas import Page
from ..schemas_budget import Cost, CostCreate, CostType, CostUpdate, Indicators
from ..sqlutil import versioned_update

router = APIRouter(tags=["Náklady a ekonomika"])

COST_COLUMNS = """id, project_id, entry_date, budget_code, cost_type, amount, currency, supplier_name, document_number,
 description, source, record_status = 'archived' AS archived, version, created_at, created_by"""
COST_UPDATABLE = {"entry_date", "budget_code", "cost_type", "amount", "supplier_name", "document_number", "description",
                  "record_status"}


async def _cost(conn: AsyncConnection, cost_id: UUID) -> Cost:
    row = await (await conn.execute(f"SELECT {COST_COLUMNS} FROM controlling.cost_entries WHERE id = %s", [cost_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Náklad neexistuje alebo k nemu nemáte prístup.")
    return Cost(**row)


@router.get("/projects/{project_id}/costs", response_model=Page[Cost], summary="Skutočné náklady projektu")
async def list_costs(project_id: UUID, conn: AsyncConnection = Depends(user_db),
                     cost_type: CostType | None = None, budget_code: str | None = Query(None, max_length=40),
                     date_from: date | None = None, date_to: date | None = None, include_archived: bool = False,
                     limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)) -> Page[Cost]:
    where = [sql.SQL("project_id = %s")]
    params: list = [project_id]
    if not include_archived:
        where.append(sql.SQL("record_status = 'active'"))
    if cost_type:
        where.append(sql.SQL("cost_type = %s"))
        params.append(cost_type.value)
    if budget_code:
        where.append(sql.SQL("budget_code = %s"))
        params.append(budget_code)
    if date_from:
        where.append(sql.SQL("entry_date >= %s"))
        params.append(date_from)
    if date_to:
        where.append(sql.SQL("entry_date <= %s"))
        params.append(date_to)
    query = sql.SQL("SELECT " + COST_COLUMNS + " FROM controlling.cost_entries WHERE {} ORDER BY entry_date DESC, created_at DESC"
                    " LIMIT %s OFFSET %s").format(sql.SQL(" AND ").join(where))
    rows = await (await conn.execute(query, [*params, limit, offset])).fetchall()
    return Page[Cost](items=[Cost(**r) for r in rows], limit=limit, offset=offset)


@router.post("/projects/{project_id}/costs", response_model=Cost, status_code=201, summary="Zapísať náklad")
async def create_cost(project_id: UUID, body: CostCreate, conn: AsyncConnection = Depends(user_db)) -> Cost:
    if body.amount == 0:
        raise HTTPException(422, "Suma nákladu nemôže byť nulová.")
    proj = await (await conn.execute(
        "SELECT organization_id, currency, core.has_project_permission(id, 'cost.write') AS ok FROM projects.projects"
        " WHERE id = %s AND record_status = 'active'", [project_id])).fetchone()
    if proj is None:
        raise HTTPException(404, "Projekt neexistuje alebo k nemu nemáte prístup.")
    if not proj["ok"]:
        raise HTTPException(403, "Na zápis nákladov tohto projektu nemáte oprávnenie.")
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO controlling.cost_entries (id, organization_id, project_id, entry_date, budget_code, cost_type, amount,"
        " currency, supplier_name, document_number, description) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, proj["organization_id"], project_id, body.entry_date, body.budget_code, body.cost_type.value, body.amount,
         proj["currency"], body.supplier_name, body.document_number, body.description])
    return await _cost(conn, new_id)


@router.patch("/costs/{cost_id}", response_model=Cost, summary="Upraviť alebo stornovať náklad")
async def update_cost(cost_id: UUID, body: CostUpdate, conn: AsyncConnection = Depends(user_db)) -> Cost:
    await _cost(conn, cost_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version", "archived"})
    for key in ("entry_date", "cost_type", "amount", "description"):
        if key in changes and changes[key] is None:
            raise HTTPException(422, "Povinný údaj nákladu nemôže byť prázdny.")
    if changes.get("amount") == 0:
        raise HTTPException(422, "Suma nákladu nemôže byť nulová.")
    if "cost_type" in changes:
        changes["cost_type"] = changes["cost_type"].value
    if body.archived is not None:
        changes["record_status"] = "archived" if body.archived else "active"
    await versioned_update(conn, ("controlling", "cost_entries"), cost_id, body.version, changes, COST_UPDATABLE)
    return await _cost(conn, cost_id)


@router.get("/projects/{project_id}/indicators", response_model=Indicators, summary="Ekonomické ukazovatele projektu")
async def indicators(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Indicators:
    # ::text + parse_float=Decimal, aby sa sumy nikdy nepreviedli na float.
    row = await (await conn.execute("SELECT controlling.project_indicators(%s)::text AS j", [project_id])).fetchone()
    return Indicators(**json.loads(row["j"], parse_float=Decimal))
