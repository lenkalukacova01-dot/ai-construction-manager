"""Položkový rozpočet: verzie, položky, schválenie, import a export."""
import re
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from psycopg import AsyncConnection, sql

from .. import budget_io
from ..deps import user_db
from ..schemas_budget import (
    Budget,
    BudgetApprove,
    BudgetCreate,
    BudgetDetail,
    BudgetItem,
    BudgetItemCreate,
    BudgetItemUpdate,
    BudgetUpdate,
    ImportResult,
)
from ..sqlutil import versioned_update

router = APIRouter(tags=["Rozpočty"])

BUDGET_SELECT = """
SELECT b.id, b.project_id, b.version_no, b.name, b.status, b.notes, b.approved_at, b.approved_by, b.version,
       b.created_at, b.updated_at,
       count(i.id)::int AS item_count,
       coalesce(sum(i.total_cost), 0) AS total_cost,
       coalesce(sum(i.total_price), 0) AS total_price
FROM budgets.budgets b LEFT JOIN budgets.budget_items i ON i.budget_id = b.id
"""
BUDGET_GROUP = " GROUP BY b.id"
ITEM_COLUMNS = ("id, budget_id, position, code, section, name, unit, quantity, unit_cost, unit_price, cost_type, total_cost,"
                " total_price, note, version")
ITEM_UPDATABLE = {"position", "code", "section", "name", "unit", "quantity", "unit_cost", "unit_price", "cost_type", "note"}


async def _budget(conn: AsyncConnection, budget_id: UUID) -> Budget:
    row = await (await conn.execute(BUDGET_SELECT + " WHERE b.id = %s" + BUDGET_GROUP, [budget_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Rozpočet neexistuje alebo k nemu nemáte prístup.")
    return Budget(**row)


async def _items(conn: AsyncConnection, budget_id: UUID) -> list[dict]:
    return await (await conn.execute(
        f"SELECT {ITEM_COLUMNS} FROM budgets.budget_items WHERE budget_id = %s ORDER BY position, code",
        [budget_id])).fetchall()


async def _item(conn: AsyncConnection, item_id: UUID) -> BudgetItem:
    row = await (await conn.execute(f"SELECT {ITEM_COLUMNS} FROM budgets.budget_items WHERE id = %s", [item_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Položka neexistuje alebo k nej nemáte prístup.")
    return BudgetItem(**row)


async def _can_write(conn: AsyncConnection, project_id: UUID) -> None:
    row = await (await conn.execute("SELECT core.has_project_permission(%s, 'budget.write') AS ok", [project_id])).fetchone()
    if not row["ok"]:
        raise HTTPException(403, "Na úpravu rozpočtu tohto projektu nemáte oprávnenie.")


def _require_draft(b: Budget) -> None:
    if b.status != "draft":
        raise HTTPException(409, "Schválený rozpočet je uzamknutý. Vytvorte novú verziu.")


@router.get("/projects/{project_id}/budgets", response_model=list[Budget], summary="Verzie rozpočtu projektu")
async def list_budgets(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Budget]:
    rows = await (await conn.execute(
        BUDGET_SELECT + " WHERE b.project_id = %s" + BUDGET_GROUP + " ORDER BY b.version_no DESC", [project_id])).fetchall()
    return [Budget(**r) for r in rows]


@router.post("/projects/{project_id}/budgets", response_model=Budget, status_code=201, summary="Nová verzia rozpočtu")
async def create_budget(project_id: UUID, body: BudgetCreate, conn: AsyncConnection = Depends(user_db)) -> Budget:
    row = await (await conn.execute("SELECT budgets.create_budget(%s, %s, %s) AS id",
                                    [project_id, body.name, body.copy_from_id])).fetchone()
    return await _budget(conn, row["id"])


@router.get("/budgets/{budget_id}", response_model=BudgetDetail)
async def get_budget(budget_id: UUID, conn: AsyncConnection = Depends(user_db)) -> BudgetDetail:
    b = await _budget(conn, budget_id)
    return BudgetDetail(**b.model_dump(), items=[BudgetItem(**r) for r in await _items(conn, budget_id)])


@router.patch("/budgets/{budget_id}", response_model=Budget)
async def update_budget(budget_id: UUID, body: BudgetUpdate, conn: AsyncConnection = Depends(user_db)) -> Budget:
    b = await _budget(conn, budget_id)
    _require_draft(b)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    await versioned_update(conn, ("budgets", "budgets"), budget_id, body.version, changes, {"name", "notes"})
    return await _budget(conn, budget_id)


@router.delete("/budgets/{budget_id}", status_code=204, summary="Zmazať návrh rozpočtu")
async def delete_budget(budget_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    b = await _budget(conn, budget_id)
    _require_draft(b)
    await _can_write(conn, b.project_id)
    await conn.execute("DELETE FROM budgets.budgets WHERE id = %s", [budget_id])
    return Response(status_code=204)


@router.post("/budgets/{budget_id}/approve", response_model=Budget, summary="Schváliť rozpočet")
async def approve_budget(budget_id: UUID, body: BudgetApprove, conn: AsyncConnection = Depends(user_db)) -> Budget:
    await conn.execute("SELECT budgets.approve_budget(%s, %s)", [budget_id, body.version])
    return await _budget(conn, budget_id)


# --------------------------------------------------------------- položky
@router.post("/budgets/{budget_id}/items", response_model=BudgetItem, status_code=201)
async def create_item(budget_id: UUID, body: BudgetItemCreate, conn: AsyncConnection = Depends(user_db)) -> BudgetItem:
    b = await _budget(conn, budget_id)
    _require_draft(b)
    await _can_write(conn, b.project_id)
    data = body.model_dump(exclude_none=True)
    if "position" not in data:
        row = await (await conn.execute(
            "SELECT coalesce(max(position), 0) + 10 AS p FROM budgets.budget_items WHERE budget_id = %s", [budget_id])).fetchone()
        data["position"] = row["p"]
    new_id = uuid4()
    org = await (await conn.execute("SELECT organization_id FROM budgets.budgets WHERE id = %s", [budget_id])).fetchone()
    cols = ["id", "organization_id", "project_id", "budget_id", *data.keys()]
    await conn.execute(
        sql.SQL("INSERT INTO budgets.budget_items ({}) VALUES ({})").format(
            sql.SQL(", ").join(map(sql.Identifier, cols)), sql.SQL(", ").join(sql.Placeholder() * len(cols))),
        [new_id, org["organization_id"], b.project_id, budget_id, *data.values()])
    return await _item(conn, new_id)


@router.patch("/budget-items/{item_id}", response_model=BudgetItem)
async def update_item(item_id: UUID, body: BudgetItemUpdate, conn: AsyncConnection = Depends(user_db)) -> BudgetItem:
    await _item(conn, item_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for key in ("code", "name", "unit", "quantity", "unit_cost", "unit_price", "cost_type", "position"):
        if key in changes and changes[key] is None:
            raise HTTPException(422, "Povinný údaj položky nemôže byť prázdny.")
    await versioned_update(conn, ("budgets", "budget_items"), item_id, body.version, changes, ITEM_UPDATABLE)
    return await _item(conn, item_id)


@router.delete("/budget-items/{item_id}", status_code=204)
async def delete_item(item_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    item = await _item(conn, item_id)
    b = await _budget(conn, item.budget_id)
    _require_draft(b)
    await _can_write(conn, b.project_id)
    await conn.execute("DELETE FROM budgets.budget_items WHERE id = %s", [item_id])
    return Response(status_code=204)


# --------------------------------------------------------------- import / export
async def insert_items(conn: AsyncConnection, budget_id: UUID, project_id: UUID, items: list) -> None:
    """Vloží načítané položky na koniec rozpočtu (kódy a názvy presne podľa súboru)."""
    start = (await (await conn.execute(
        "SELECT coalesce(max(position), 0) AS p FROM budgets.budget_items WHERE budget_id = %s", [budget_id])).fetchone())["p"]
    org = (await (await conn.execute("SELECT organization_id FROM budgets.budgets WHERE id = %s", [budget_id])).fetchone())
    async with conn.cursor() as cur:
        await cur.executemany(
            "INSERT INTO budgets.budget_items (organization_id, project_id, budget_id, position, code, section, name, unit,"
            " quantity, unit_cost, unit_price, cost_type, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [(org["organization_id"], project_id, budget_id, start + 10 * (n + 1), it.code, it.section, it.name, it.unit,
              it.quantity, it.unit_cost, it.unit_price, it.cost_type.value, it.note) for n, it in enumerate(items)])


@router.post("/budgets/{budget_id}/import", response_model=ImportResult,
             responses={422: {"description": "Chyby v súbore; neimportuje sa nič"}},
             summary="Import položiek z CSV alebo XLSX (všetko alebo nič)")
async def import_items(budget_id: UUID, file: UploadFile = File(...),
                       mode: str = Query("append", pattern="^(append|replace)$"),
                       conn: AsyncConnection = Depends(user_db)):
    b = await _budget(conn, budget_id)
    _require_draft(b)
    await _can_write(conn, b.project_id)
    data = await file.read(budget_io.MAX_BYTES + 1)
    try:
        items = budget_io.parse_items(data, file.filename or "")
    except budget_io.ImportError_ as e:
        return JSONResponse(status_code=422, content={
            "detail": "Súbor obsahuje chyby. Nič nebolo importované.",
            "errors": [{"row": r, "message": m} for r, m in e.errors[:200]]})

    if mode == "replace":
        await conn.execute("DELETE FROM budgets.budget_items WHERE budget_id = %s", [budget_id])
    else:
        existing = {r["code"] for r in await (await conn.execute(
            "SELECT code FROM budgets.budget_items WHERE budget_id = %s", [budget_id])).fetchall()}
        clashes = [(it.row, f"kód {it.code} už v rozpočte existuje") for it in items if it.code in existing]
        if clashes:
            return JSONResponse(status_code=422, content={
                "detail": "Súbor obsahuje chyby. Nič nebolo importované.",
                "errors": [{"row": r, "message": m} for r, m in clashes[:200]]})
    await insert_items(conn, budget_id, b.project_id, items)
    return ImportResult(imported=len(items))


@router.get("/budgets/{budget_id}/export", summary="Export rozpočtu do CSV alebo XLSX")
async def export_items(budget_id: UUID, format: str = Query("xlsx", pattern="^(csv|xlsx)$"),
                       conn: AsyncConnection = Depends(user_db)) -> Response:
    b = await _budget(conn, budget_id)
    items = await _items(conn, budget_id)
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", f"rozpocet-v{b.version_no}").strip("-")
    if format == "csv":
        body, media = budget_io.export_csv(items), "text/csv; charset=utf-8"
    else:
        body = budget_io.export_xlsx(items, b.name)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{base}.{format}"'})
