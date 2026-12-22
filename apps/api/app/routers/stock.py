# ruff: noqa: E501 – dlhé riadky SQL
"""Sklad: sklady, katalóg materiálu, zásoby, príjemky, výdajky na stavbu, inventúra a storno."""
from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import AsyncConnection, sql

from ..deps import user_db
from ..schemas_stock import (
    AdjustIn,
    IssueIn,
    ItemType,
    Material,
    MaterialIn,
    MaterialUpdate,
    Movement,
    ReceiptIn,
    ReverseIn,
    StockRow,
    Warehouse,
    WarehouseIn,
    WarehouseUpdate,
)
from ..sqlutil import versioned_update

router = APIRouter(tags=["Sklad"])
MovementKind = Literal["receipt", "issue", "adjustment", "transfer", "return", "writeoff", "complaint"]
MATERIAL_COLS = {"code", "name", "unit", "cost_type", "min_quantity", "item_type", "category", "manufacturer", "catalog_number", "serial_number",
                 "purchase_price", "supplier_id", "project_id", "default_location_id", "technical_params", "note", "requires_approval"}

WH_SELECT = """
SELECT w.id, w.code, w.name, w.address, w.project_id, p.project_number, w.currency, w.is_active, w.version,
       coalesce((SELECT sum(b.value) FROM stock.balances b WHERE b.warehouse_id = w.id), 0) AS stock_value,
       (SELECT count(*) FROM stock.balances b WHERE b.warehouse_id = w.id AND b.quantity > 0) AS item_count,
       w.kind, w.gps_lat, w.gps_lng, w.keeper_employee_id, stock.person_name(w.organization_id, w.keeper_employee_id) AS keeper_name
FROM stock.warehouses w LEFT JOIN projects.projects p ON p.id = w.project_id
"""
MAT_SELECT = """
SELECT m.id, m.code, m.name, m.unit, m.cost_type, m.min_quantity, m.is_active, m.version,
       coalesce(t.q, 0) AS total_quantity, coalesce(t.v, 0) AS total_value,
       (m.is_active AND m.min_quantity > 0 AND coalesce(t.q_hand, 0) < m.min_quantity) AS below_minimum,
       m.item_type, m.category, m.manufacturer, m.catalog_number, m.serial_number, m.purchase_price, m.supplier_id,
       (SELECT s.name FROM procurement.suppliers s WHERE s.id = m.supplier_id) AS supplier_name, m.project_id, m.default_location_id,
       m.technical_params, m.note, m.requires_approval, qr.token AS qr_token,
       (SELECT f.id FROM stock.files f WHERE f.material_id = m.id AND f.kind = 'photo' AND f.status = 'ready' AND f.record_status = 'active'
         ORDER BY f.created_at DESC LIMIT 1) AS photo_id
FROM stock.materials m
LEFT JOIN stock.qr_codes qr ON qr.material_id = m.id
LEFT JOIN LATERAL (SELECT sum(b.quantity) AS q, sum(b.value) AS v, sum(b.quantity) FILTER (WHERE bw.kind <> 'custody') AS q_hand
                   FROM stock.balances b JOIN stock.warehouses bw ON bw.id = b.warehouse_id WHERE b.material_id = m.id) t ON true
"""
MOVE_SELECT = """
SELECT mv.id, mv.seq, mv.warehouse_id, w.code AS warehouse_code, mv.material_id, m.code AS material_code, m.name AS material_name,
       m.unit, mv.kind, mv.movement_date, mv.quantity, mv.amount, mv.unit_cost, mv.currency, mv.project_id, coalesce(p.project_number, split_part(stock.project_label(mv.organization_id, mv.project_id), ' ', 1)) AS project_number,
       mv.budget_code, mv.supplier_name, mv.document_number, mv.note, mv.reverses_id, mv.reversed_by_id, mv.created_at,
       mv.doc_no, lo.code AS location_code, mv.quantity_before, mv.quantity_after, mv.reason,
       stock.person_name(mv.organization_id, mv.person_employee_id) AS person_name, stock.user_name(mv.organization_id, mv.created_by) AS author_name,
       mv.vehicle_id, (SELECT v.code FROM fleet.vehicles v WHERE v.id = mv.vehicle_id) AS vehicle_code, mv.trip_id, mv.transfer_id, mv.request_id,
       mv.inventory_id, mv.occurred_at, mv.confirmed_at, stock.user_name(mv.organization_id, mv.confirmed_by) AS confirmed_by_name,
       coalesce(stock.can_confirm(mv), false) AS can_confirm,
       coalesce((SELECT array_agg(f.id ORDER BY f.created_at) FROM stock.files f WHERE f.request_id = mv.request_id AND f.status = 'ready'), '{}') AS file_ids
FROM stock.movements mv
LEFT JOIN stock.warehouses w ON w.id = mv.warehouse_id
LEFT JOIN stock.materials m ON m.id = mv.material_id
LEFT JOIN stock.locations lo ON lo.id = mv.location_id
LEFT JOIN projects.projects p ON p.id = mv.project_id
"""


async def _warehouse(conn: AsyncConnection, wh_id: UUID) -> Warehouse:
    row = await (await conn.execute(WH_SELECT + " WHERE w.id = %s", [wh_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Sklad neexistuje alebo k nemu nemáte prístup.")
    return Warehouse(**row)


async def _material(conn: AsyncConnection, mat_id: UUID) -> Material:
    row = await (await conn.execute(MAT_SELECT + " WHERE m.id = %s", [mat_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Materiál neexistuje alebo k nemu nemáte prístup.")
    return Material(**row)


async def _movement(conn: AsyncConnection, mv_id: UUID) -> Movement:
    row = await (await conn.execute(MOVE_SELECT + " WHERE mv.id = %s", [mv_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Pohyb neexistuje alebo k nemu nemáte prístup.")
    return Movement(**row)


async def _org_check(conn: AsyncConnection, org_id: UUID, perm: str) -> None:
    row = await (await conn.execute("SELECT core.has_permission(%s, %s) AS ok", [org_id, perm])).fetchone()
    if not row["ok"]:
        raise HTTPException(403, "Na túto časť skladu nemáte oprávnenie.")


# ------------------------------------------------------------ sklady
@router.get("/organizations/{org_id}/warehouses", response_model=list[Warehouse], summary="Sklady firmy")
async def list_warehouses(org_id: UUID, include_inactive: bool = False, conn: AsyncConnection = Depends(user_db)) -> list[Warehouse]:
    where = "w.organization_id = %s" + ("" if include_inactive else " AND w.is_active")
    rows = await (await conn.execute(WH_SELECT + f" WHERE {where} ORDER BY w.code", [org_id])).fetchall()
    return [Warehouse(**r) for r in rows]


@router.post("/organizations/{org_id}/warehouses", response_model=Warehouse, status_code=201, summary="Nový sklad")
async def create_warehouse(org_id: UUID, body: WarehouseIn, conn: AsyncConnection = Depends(user_db)) -> Warehouse:
    await _org_check(conn, org_id, "stock.manage")
    new_id = uuid4()
    await conn.execute("INSERT INTO stock.warehouses (id, organization_id, code, name, address, project_id, kind, gps_lat, gps_lng, keeper_employee_id)"
                       " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                       [new_id, org_id, body.code, body.name, body.address, body.project_id, body.kind, body.gps_lat, body.gps_lng, body.keeper_employee_id])
    return await _warehouse(conn, new_id)


@router.patch("/warehouses/{wh_id}", response_model=Warehouse, summary="Upraviť alebo zrušiť sklad")
async def update_warehouse(wh_id: UUID, body: WarehouseUpdate, conn: AsyncConnection = Depends(user_db)) -> Warehouse:
    await _warehouse(conn, wh_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("code", "name", "is_active", "kind"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Povinné údaje skladu nemôžu byť prázdne.")
    await versioned_update(conn, ("stock", "warehouses"), wh_id, body.version, changes,
                           {"code", "name", "address", "project_id", "is_active", "kind", "gps_lat", "gps_lng", "keeper_employee_id"})
    return await _warehouse(conn, wh_id)


# ------------------------------------------------------------ katalóg materiálu
@router.get("/organizations/{org_id}/materials", response_model=list[Material], summary="Katalóg materiálu so zásobou")
async def list_materials(org_id: UUID, conn: AsyncConnection = Depends(user_db), q: str | None = Query(None, max_length=100),
                         below_minimum: bool = False, include_inactive: bool = False, item_type: ItemType | None = None,
                         category: str | None = Query(None, max_length=100), warehouse_id: UUID | None = None,
                         supplier_id: UUID | None = None) -> list[Material]:
    where = [sql.SQL("m.organization_id = %s")]
    params: list = [org_id]
    if not include_inactive:
        where.append(sql.SQL("m.is_active"))
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(sql.SQL("(m.code ILIKE %s OR m.name ILIKE %s OR m.catalog_number ILIKE %s OR m.manufacturer ILIKE %s)"))
        params += [like] * 4
    for cond, val in (("m.item_type = %s", item_type), ("lower(m.category) = lower(%s)", category), ("m.supplier_id = %s", supplier_id),
                      ("EXISTS (SELECT 1 FROM stock.balances b WHERE b.material_id = m.id AND b.warehouse_id = %s AND b.quantity > 0)", warehouse_id)):
        if val:
            where.append(sql.SQL(cond))
            params.append(val)
    query = sql.SQL("SELECT * FROM (" + MAT_SELECT + " WHERE {}) x" + (" WHERE below_minimum" if below_minimum else "")
                    + " ORDER BY code").format(sql.SQL(" AND ").join(where))
    return [Material(**r) for r in await (await conn.execute(query, params)).fetchall()]


@router.post("/organizations/{org_id}/materials", response_model=Material, status_code=201, summary="Nový materiál")
async def create_material(org_id: UUID, body: MaterialIn, conn: AsyncConnection = Depends(user_db)) -> Material:
    await _org_check(conn, org_id, "stock.manage")
    new_id = uuid4()
    values = body.model_dump() | {"cost_type": body.cost_type.value}
    cols = [c for c in values if c in MATERIAL_COLS]
    await conn.execute(sql.SQL("INSERT INTO stock.materials (id, organization_id, {}) VALUES (%s, %s, {})").format(
        sql.SQL(", ").join(map(sql.Identifier, cols)), sql.SQL(", ").join([sql.Placeholder()] * len(cols))),
        [new_id, org_id, *(values[c] for c in cols)])
    return await _material(conn, new_id)


@router.patch("/materials/{mat_id}", response_model=Material, summary="Upraviť materiál")
async def update_material(mat_id: UUID, body: MaterialUpdate, conn: AsyncConnection = Depends(user_db)) -> Material:
    await _material(conn, mat_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("code", "name", "unit", "cost_type", "min_quantity", "is_active", "item_type", "requires_approval"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Povinné údaje materiálu nemôžu byť prázdne.")
    if "cost_type" in changes:
        changes["cost_type"] = changes["cost_type"].value
    await versioned_update(conn, ("stock", "materials"), mat_id, body.version, changes,
                           MATERIAL_COLS | {"is_active"})
    return await _material(conn, mat_id)


# ------------------------------------------------------------ zásoby a pohyby
@router.get("/organizations/{org_id}/stock", response_model=list[StockRow], summary="Stav zásob po skladoch")
async def stock_levels(org_id: UUID, warehouse_id: UUID | None = None, material_id: UUID | None = None,
                       include_empty: bool = False, conn: AsyncConnection = Depends(user_db)) -> list[StockRow]:
    where = "b.organization_id = %s"
    params: list = [org_id]
    if warehouse_id:
        where += " AND b.warehouse_id = %s"
        params.append(warehouse_id)
    if material_id:
        where += " AND b.material_id = %s"
        params.append(material_id)
    if not include_empty:
        where += " AND b.quantity > 0"
    rows = await (await conn.execute(
        "SELECT b.warehouse_id, w.code AS warehouse_code, b.material_id, m.code AS material_code, m.name AS material_name, m.unit,"
        " b.quantity, b.value, CASE WHEN b.quantity > 0 THEN round(b.value / b.quantity, 4) END AS average_cost"
        " FROM stock.balances b JOIN stock.warehouses w ON w.id = b.warehouse_id JOIN stock.materials m ON m.id = b.material_id"
        f" WHERE {where} ORDER BY w.code, m.code", params)).fetchall()
    return [StockRow(**r) for r in rows]


@router.get("/organizations/{org_id}/stock-movements", response_model=list[Movement], summary="Pohyby skladu")
async def list_movements(org_id: UUID, conn: AsyncConnection = Depends(user_db), warehouse_id: UUID | None = None,
                         material_id: UUID | None = None, project_id: UUID | None = None,
                         kind: MovementKind | None = None, date_from: date | None = None, date_to: date | None = None,
                         person_id: UUID | None = None, vehicle_id: UUID | None = None, inventory_id: UUID | None = None,
                         limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)) -> list[Movement]:
    where = "mv.organization_id = %s"
    params: list = [org_id]
    for cond, val in (("mv.warehouse_id =", warehouse_id), ("mv.material_id =", material_id), ("mv.project_id =", project_id),
                      ("mv.kind =", kind), ("mv.movement_date >=", date_from), ("mv.movement_date <=", date_to),
                      ("mv.person_employee_id =", person_id), ("mv.vehicle_id =", vehicle_id), ("mv.inventory_id =", inventory_id)):
        if val:
            where += f" AND {cond} %s"
            params.append(val)
    rows = await (await conn.execute(MOVE_SELECT + f" WHERE {where} ORDER BY mv.seq DESC LIMIT %s OFFSET %s",
                                     [*params, limit, offset])).fetchall()
    return [Movement(**r) for r in rows]


async def _call(conn: AsyncConnection, fn: str, args: list) -> Movement:
    row = await (await conn.execute(sql.SQL("SELECT stock.{}(" + ", ".join(["%s"] * len(args)) + ") AS id").format(
        sql.Identifier(fn)), args)).fetchone()
    return await _movement(conn, row["id"])


@router.post("/warehouses/{wh_id}/receipts", response_model=Movement, status_code=201, summary="Príjemka materiálu")
async def receive(wh_id: UUID, body: ReceiptIn, conn: AsyncConnection = Depends(user_db)) -> Movement:
    return await _call(conn, "receive", [wh_id, body.material_id, body.quantity, body.unit_price, body.movement_date,
                                         body.supplier_name, body.document_number, body.note])


@router.post("/warehouses/{wh_id}/issues", response_model=Movement, status_code=201, summary="Výdajka materiálu na stavbu")
async def issue(wh_id: UUID, body: IssueIn, conn: AsyncConnection = Depends(user_db)) -> Movement:
    return await _call(conn, "issue", [wh_id, body.material_id, body.quantity, body.project_id, body.budget_code,
                                       body.movement_date, body.note])


@router.post("/warehouses/{wh_id}/adjustments", response_model=Movement, status_code=201, summary="Inventúrny rozdiel")
async def adjust(wh_id: UUID, body: AdjustIn, conn: AsyncConnection = Depends(user_db)) -> Movement:
    return await _call(conn, "adjust", [wh_id, body.material_id, body.counted_quantity, body.unit_price, body.movement_date, body.note])


@router.get("/stock-movements/{mv_id}", response_model=Movement, summary="Detail pohybu")
async def get_movement(mv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Movement:
    return await _movement(conn, mv_id)


@router.get("/materials/{mat_id}", response_model=Material, summary="Karta položky")
async def get_material(mat_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Material:
    return await _material(conn, mat_id)


@router.post("/stock-movements/{mv_id}/reverse", response_model=Movement, status_code=201, summary="Storno pohybu")
async def reverse(mv_id: UUID, body: ReverseIn, conn: AsyncConnection = Depends(user_db)) -> Movement:
    return await _call(conn, "reverse", [mv_id, body.reason])
