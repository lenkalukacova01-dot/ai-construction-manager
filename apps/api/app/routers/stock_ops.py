# ruff: noqa: E501 – dlhé riadky SQL
"""Rozšírený sklad: pozície, operácie s ochranou proti dvojitému zápisu, schvaľovanie, inventúry, QR, etikety, prehľady.

Pravidlá (oprávnenia, schválenie, ocenenie, audit) vynucuje databáza v schéme stock."""
from datetime import date, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from .. import labels, storage
from ..config import get_settings
from ..deps import user_db
from ..schemas_hr import DownloadLink, FileUploadTicket
from ..schemas_stock import (
    ApproveInventoryIn,
    CountIn,
    DecisionIn,
    InventoryIn,
    InventoryUpdate,
    LabelsIn,
    LocationIn,
    LocationUpdate,
    NeedIn,
    OperationIn,
    ReopenIn,
    ReverseIn,
    StockFileStart,
    StockSettingsUpdate,
    ZoneIn,
    ZoneUpdate,
)
from ..sqlutil import versioned_update

router = APIRouter(tags=["Sklad"])
Row = dict[str, Any]
MAX_LABELS = 2000


async def _all(conn: AsyncConnection, q: Any, params: Any = None) -> list[Row]:
    return await (await conn.execute(q, params)).fetchall()


async def _one(conn: AsyncConnection, q: Any, params: Any = None) -> Row | None:
    return await (await conn.execute(q, params)).fetchone()


async def _need(conn: AsyncConnection, org_id: UUID, code: str = "stock.read") -> None:
    if not (await _one(conn, "SELECT core.has_permission(%s, %s) AS ok", [org_id, code]))["ok"]:
        raise HTTPException(403, "Na túto časť skladu nemáte oprávnenie.")


def _json(model: Any, **kw: Any) -> Jsonb:
    return Jsonb(model.model_dump(mode="json", **kw))


async def _found(conn: AsyncConnection, q: str, params: list, what: str) -> Row:
    row = await _one(conn, q, params)
    if row is None:
        raise HTTPException(404, f"{what} neexistuje alebo k nej nemáte prístup.")
    return row


# ------------------------------------------------------------ zóny a pozície
LOC_SELECT = """
SELECT l.id, l.warehouse_id, w.code AS warehouse_code, w.name AS warehouse_name, l.zone_id, z.code AS zone_code, z.name AS zone_name, l.rack, l.code, l.note,
       l.is_active, l.version, q.token AS qr_token,
       (SELECT count(*) FROM stock.location_balances b WHERE b.location_id = l.id AND b.quantity > 0) AS item_count
FROM stock.locations l JOIN stock.warehouses w ON w.id = l.warehouse_id LEFT JOIN stock.zones z ON z.id = l.zone_id LEFT JOIN stock.qr_codes q ON q.location_id = l.id
"""


async def _wh_org(conn: AsyncConnection, wh_id: UUID) -> UUID:
    row = await _one(conn, "SELECT organization_id FROM stock.warehouses WHERE id = %s", [wh_id])
    if row is None:
        raise HTTPException(404, "Sklad neexistuje alebo k nemu nemáte prístup.")
    return row["organization_id"]


@router.get("/organizations/{org_id}/stock/zones", summary="Zóny skladov")
async def list_zones(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    return await _all(conn, "SELECT id, warehouse_id, code, name, is_active, version FROM stock.zones WHERE organization_id = %s ORDER BY code", [org_id])


@router.post("/warehouses/{wh_id}/zones", status_code=201, summary="Nová zóna")
async def create_zone(wh_id: UUID, body: ZoneIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    org = await _wh_org(conn, wh_id)
    await _need(conn, org, "stock.manage")
    new_id = uuid4()
    await conn.execute("INSERT INTO stock.zones (id, organization_id, warehouse_id, code, name) VALUES (%s, %s, %s, %s, %s)", [new_id, org, wh_id, body.code, body.name])
    return {"id": new_id}


@router.patch("/stock/zones/{zone_id}", status_code=204, summary="Upraviť zónu")
async def update_zone(zone_id: UUID, body: ZoneUpdate, conn: AsyncConnection = Depends(user_db)) -> None:
    changes = {k: v for k, v in body.model_dump(exclude_unset=True, exclude={"version"}).items() if v is not None}
    await versioned_update(conn, ("stock", "zones"), zone_id, body.version, changes, {"code", "name", "is_active"})


@router.get("/organizations/{org_id}/stock/locations", summary="Pozície v skladoch")
async def list_locations(org_id: UUID, warehouse_id: UUID | None = None, include_inactive: bool = False, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    return await _all(conn, LOC_SELECT + " WHERE l.organization_id = %s AND (%s::uuid IS NULL OR l.warehouse_id = %s) AND (%s OR l.is_active) ORDER BY w.code, z.code NULLS LAST, l.rack NULLS LAST, l.code",
                      [org_id, warehouse_id, warehouse_id, include_inactive])


@router.post("/warehouses/{wh_id}/locations", status_code=201, summary="Nová pozícia (automaticky dostane QR kód)")
async def create_location(wh_id: UUID, body: LocationIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    org = await _wh_org(conn, wh_id)
    await _need(conn, org, "stock.manage")
    new_id = uuid4()
    await conn.execute("INSERT INTO stock.locations (id, organization_id, warehouse_id, zone_id, rack, code, note) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                       [new_id, org, wh_id, body.zone_id, body.rack, body.code, body.note])
    return await _one(conn, LOC_SELECT + " WHERE l.id = %s", [new_id])


@router.patch("/stock/locations/{loc_id}", summary="Upraviť alebo zrušiť pozíciu")
async def update_location(loc_id: UUID, body: LocationUpdate, conn: AsyncConnection = Depends(user_db)) -> Row:
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for req in ("code", "is_active"):
        if req in changes and changes[req] is None:
            raise HTTPException(422, "Kód pozície nemôže byť prázdny.")
    await versioned_update(conn, ("stock", "locations"), loc_id, body.version, changes, {"code", "zone_id", "rack", "note", "is_active"})
    return await _one(conn, LOC_SELECT + " WHERE l.id = %s", [loc_id])


PLACES = """
SELECT b.material_id, b.warehouse_id, w.code AS warehouse_code, w.name AS warehouse_name, w.kind AS warehouse_kind, x.location_id, l.code AS location_code, x.quantity, w.currency
FROM stock.balances b JOIN stock.warehouses w ON w.id = b.warehouse_id
CROSS JOIN LATERAL (
  SELECT lb.location_id, lb.quantity FROM stock.location_balances lb WHERE lb.warehouse_id = b.warehouse_id AND lb.material_id = b.material_id AND lb.quantity > 0
  UNION ALL
  SELECT NULL, b.quantity - coalesce((SELECT sum(lb.quantity) FROM stock.location_balances lb WHERE lb.warehouse_id = b.warehouse_id AND lb.material_id = b.material_id), 0)) x
LEFT JOIN stock.locations l ON l.id = x.location_id
WHERE x.quantity > 0
"""


@router.get("/materials/{mat_id}/places", summary="Kde položka leží (sklad a pozícia) a kto ju má vypožičanú")
async def material_places(mat_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    m = await _found(conn, "SELECT organization_id FROM stock.materials WHERE id = %s", [mat_id], "Položka")
    places = await _all(conn, PLACES + " AND b.material_id = %s ORDER BY w.code, l.code NULLS LAST", [mat_id])
    holders = await _all(conn, "SELECT m.person_employee_id AS employee_id, stock.person_name(m.organization_id, m.person_employee_id) AS name, sum(m.quantity) AS quantity, max(m.movement_date) AS since"
                               " FROM stock.movements m JOIN stock.warehouses w ON w.id = m.warehouse_id WHERE w.kind = 'custody' AND m.material_id = %s AND m.organization_id = %s"
                               " GROUP BY m.organization_id, m.person_employee_id HAVING sum(m.quantity) > 0 ORDER BY 2", [mat_id, m["organization_id"]])
    return {"places": places, "holders": holders}


@router.get("/organizations/{org_id}/stock/loans", summary="Vypožičané náradie podľa osôb")
async def loans(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    await _need(conn, org_id)
    return await _all(conn, "SELECT m.person_employee_id AS employee_id, stock.person_name(m.organization_id, m.person_employee_id) AS name, x.id AS material_id, x.code, x.name AS material_name, x.unit,"
                            " sum(m.quantity) AS quantity, max(m.movement_date) FILTER (WHERE m.quantity > 0) AS since FROM stock.movements m JOIN stock.warehouses w ON w.id = m.warehouse_id"
                            " JOIN stock.materials x ON x.id = m.material_id WHERE w.kind = 'custody' AND m.organization_id = %s"
                            " GROUP BY m.organization_id, m.person_employee_id, x.id HAVING sum(m.quantity) > 0 ORDER BY 2, x.code", [org_id])


# ------------------------------------------------------------ QR a mobilný katalóg
@router.get("/stock/qr/{token}", summary="Rozpoznať QR kód položky alebo pozície")
async def resolve_qr(token: str, conn: AsyncConnection = Depends(user_db)) -> Row:
    row = await _one(conn, "SELECT * FROM stock.resolve_qr(%s)", [token[:64]])
    if row is None:
        raise HTTPException(404, "QR kód nepatrí do žiadneho skladu, ku ktorému máte prístup.")
    return row


@router.get("/organizations/{org_id}/stock/catalog", summary="Katalóg pre mobilné skenovanie (funguje aj bez signálu)")
async def catalog(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    await _need(conn, org_id)
    perms = (await _one(conn, "SELECT core.my_permissions(%s) AS p", [org_id]))["p"]
    return {
        "generated_at": (await _one(conn, "SELECT now() AS t"))["t"],
        "permissions": [p for p in perms if p.startswith("stock.")],
        "materials": await _all(conn, "SELECT m.id, q.token, m.code, m.name, m.unit, m.item_type, m.category, m.catalog_number, m.min_quantity, m.default_location_id, m.purchase_price,"
                                      " (SELECT f.id FROM stock.files f WHERE f.material_id = m.id AND f.kind = 'photo' AND f.status = 'ready' AND f.record_status = 'active' ORDER BY f.created_at DESC LIMIT 1) AS photo_id, v.last_movement"
                                      " FROM stock.materials m JOIN stock.qr_codes q ON q.material_id = m.id LEFT JOIN (SELECT material_id, max(movement_date) AS last_movement FROM stock.movements WHERE organization_id = %s"
                                      " GROUP BY material_id) v ON v.material_id = m.id WHERE m.organization_id = %s AND m.is_active ORDER BY m.code", [org_id, org_id]),
        "warehouses": await _all(conn, "SELECT id, code, name, kind FROM stock.warehouses WHERE organization_id = %s AND is_active AND kind <> 'custody' ORDER BY code", [org_id]),
        "locations": await _all(conn, "SELECT l.id, l.warehouse_id, l.code, l.rack, q.token FROM stock.locations l JOIN stock.qr_codes q ON q.location_id = l.id"
                                      " WHERE l.organization_id = %s AND l.is_active ORDER BY l.code", [org_id]),
        "places": await _all(conn, "SELECT p.material_id, p.warehouse_id, p.location_id, p.quantity FROM (" + PLACES + " AND b.organization_id = %s) p WHERE p.warehouse_kind <> 'custody'", [org_id]),
        "projects": await _all(conn, "SELECT id, project_number, name FROM stock.issue_projects(%s)", [org_id]),
        "people": await _all(conn, "SELECT * FROM stock.people(%s)", [org_id]),
        "vehicles": await _all(conn, "SELECT id, code, name FROM fleet.vehicles WHERE organization_id = %s AND is_active ORDER BY code", [org_id]),
        "inventories": await _all(conn, "SELECT i.id, i.name, i.warehouse_id, i.scope, i.scope_location_id, i.blind, i.deadline FROM stock.inventories i WHERE i.organization_id = %s AND i.status = 'counting'"
                                        " AND stock.can_count(i) ORDER BY i.deadline", [org_id]),
    }


@router.get("/organizations/{org_id}/stock/options", summary="Osoby a stavby na výber pri skladovej operácii")
async def options(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    await _need(conn, org_id)
    return {"people": await _all(conn, "SELECT * FROM stock.people(%s)", [org_id]), "projects": await _all(conn, "SELECT * FROM stock.issue_projects(%s)", [org_id]),
            "categories": [r["category"] for r in await _all(conn, "SELECT DISTINCT category FROM stock.materials WHERE organization_id = %s AND category IS NOT NULL ORDER BY 1", [org_id])],
            "manufacturers": [r["manufacturer"] for r in await _all(conn, "SELECT DISTINCT manufacturer FROM stock.materials WHERE organization_id = %s AND manufacturer IS NOT NULL ORDER BY 1", [org_id])]}


# ------------------------------------------------------------ operácie a schvaľovanie
@router.post("/organizations/{org_id}/stock/operations", summary="Príjem, výdaj, presun, vrátenie, odpis, reklamácia, výpožička")
async def operate(org_id: UUID, body: OperationIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    # Ten istý zápis odoslaný viackrát naraz: bez zámku sa dva pokusy môžu zablokovať na dvoch unikátnych indexoch (deadlock).
    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 35))", [str(body.id)])
    return (await _one(conn, "SELECT stock.operate(%s, %s, %s) AS r", [org_id, body.id, _json(body, exclude={"id"}, exclude_none=True)]))["r"]


REQ_SELECT = """
SELECT r.id, r.kind, r.status, r.quantity, m.code AS material_code, m.name AS material_name, m.unit, r.material_id, w.code AS warehouse_code, stock.project_label(r.organization_id, r.project_id) AS project,
       r.payload ->> 'reason' AS reason, r.payload ->> 'note' AS note, r.approval_reason, r.doc_no, r.source, r.created_at, stock.user_name(r.organization_id, r.created_by) AS author_name,
       r.created_by = auth.uid() AS mine, r.decided_at, stock.user_name(r.organization_id, r.decided_by) AS decided_by_name, r.decision_note,
       round(r.quantity * coalesce(b.value / nullif(b.quantity, 0), m.purchase_price, 0), 2) AS estimated_value, b.quantity AS stock_quantity,
       coalesce((SELECT array_agg(f.id) FROM stock.files f WHERE f.request_id = r.id AND f.status = 'ready'), '{}') AS file_ids
FROM stock.requests r JOIN stock.materials m ON m.id = r.material_id JOIN stock.warehouses w ON w.id = r.warehouse_id
LEFT JOIN stock.balances b ON b.warehouse_id = r.warehouse_id AND b.material_id = r.material_id
"""


@router.get("/organizations/{org_id}/stock/requests", summary="Žiadosti o schválenie skladových operácií")
async def list_requests(org_id: UUID, pending: bool = True, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    await _need(conn, org_id)
    cond = "r.status = 'pending'" if pending else "r.status <> 'pending' AND r.approval_reason IS NOT NULL"
    return await _all(conn, REQ_SELECT + f" WHERE r.organization_id = %s AND {cond} ORDER BY r.created_at DESC LIMIT 200", [org_id])


@router.post("/stock/requests/{req_id}/decide", summary="Schváliť alebo zamietnuť skladovú operáciu")
async def decide(req_id: UUID, body: DecisionIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    return (await _one(conn, "SELECT stock.decide(%s, %s, %s) AS r", [req_id, body.approve, body.note]))["r"]


@router.post("/stock/requests/{req_id}/cancel", status_code=204, summary="Stiahnuť vlastnú žiadosť")
async def cancel_request(req_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT stock.cancel_request(%s)", [req_id])


@router.get("/stock/receipts/{mv_id}", summary="Výdajka na potvrdenie prevzatia")
async def my_receipt(mv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    return await _found(conn, "SELECT * FROM stock.my_receipt(%s)", [mv_id], "Výdajka")


@router.post("/stock/receipts/{mv_id}/confirm", status_code=204, summary="Potvrdiť prevzatie materiálu")
async def confirm(mv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT stock.confirm_issue(%s)", [mv_id])


@router.get("/stock-movements/{mv_id}/document", summary="Doklad pohybu v PDF")
async def movement_document(mv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    rows = await _all(conn, """
        SELECT m.kind::text AS kind, m.doc_no, m.movement_date, m.quantity, m.amount, m.unit_cost, m.currency, m.supplier_name, m.document_number, m.reason, m.note, m.organization_id,
               w.name AS warehouse_name, l.code AS location_code, x.code AS material_code, x.name AS material_name, x.unit, stock.project_label(m.organization_id, m.project_id) AS project,
               stock.person_name(m.organization_id, m.person_employee_id) AS person_name, stock.user_name(m.organization_id, m.created_by) AS author_name,
               (SELECT v.code || ' ' || v.name FROM fleet.vehicles v WHERE v.id = m.vehicle_id) AS vehicle_code, m.confirmed_at, stock.user_name(m.organization_id, m.confirmed_by) AS confirmed_by_name,
               to_char(m.confirmed_at AT TIME ZONE 'Europe/Bratislava', 'DD.MM.YYYY HH24:MI') AS confirmed_local
        FROM stock.movements t JOIN stock.movements m ON m.id = t.id OR (t.transfer_id IS NOT NULL AND m.transfer_id = t.transfer_id)
        JOIN stock.warehouses w ON w.id = m.warehouse_id JOIN stock.materials x ON x.id = m.material_id LEFT JOIN stock.locations l ON l.id = m.location_id
        WHERE t.id = %s ORDER BY m.seq""", [mv_id])
    if not rows:
        raise HTTPException(404, "Doklad neexistuje alebo k nemu nemáte prístup.")
    org = await _one(conn, "SELECT name, ico FROM core.organizations WHERE id = %s", [rows[0]["organization_id"]])
    pdf = await run_in_threadpool(labels.document_pdf, org or {"name": ""}, rows)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{rows[0]["doc_no"] or "doklad"}.pdf"'})


# ------------------------------------------------------------ inventúry
INV_SELECT = """
SELECT i.id, i.organization_id, i.name, i.kind, i.scope, i.scope_category, i.scope_materials, i.scope_zone_id, i.scope_location_id, i.warehouse_id, w.code AS warehouse_code, w.name AS warehouse_name, w.currency,
       i.starts_on, i.deadline, i.blind, i.repeat_months, i.note, i.status, i.started_at, i.submitted_at, stock.user_name(i.organization_id, i.submitted_by) AS submitted_by_name,
       i.decided_at, stock.user_name(i.organization_id, i.decided_by) AS decided_by_name, i.decision_note, i.version, stock.can_count(i) AS can_count,
       coalesce((SELECT jsonb_agg(jsonb_build_object('id', x.employee_id, 'name', stock.person_name(i.organization_id, x.employee_id))) FROM stock.inventory_workers x WHERE x.inventory_id = i.id), '[]') AS workers,
       (i.status = 'planned' AND i.starts_on < current_date) OR (i.status IN ('counting', 'review') AND i.deadline < current_date) AS overdue
FROM stock.inventories i JOIN stock.warehouses w ON w.id = i.warehouse_id
"""


def _summary(lines: list[Row]) -> Row:
    states = {s: [x for x in lines if x["state"] == s] for s in ("match", "shortage", "surplus", "not_found", "unchecked", "counted")}
    return {"total": len(lines), **{s: len(v) for s, v in states.items()},
            "shortage_value": sum((-x["diff_value"] for x in states["shortage"] + states["not_found"]), start=0) if lines else 0,
            "surplus_value": sum((x["diff_value"] for x in states["surplus"]), start=0) if lines else 0}


@router.get("/organizations/{org_id}/stock/inventories", summary="Inventúry")
async def list_inventories(org_id: UUID, status: Literal["planned", "counting", "review", "approved", "cancelled"] | None = None, warehouse_id: UUID | None = None,
                           conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    await _need(conn, org_id)
    return await _all(conn, INV_SELECT + " WHERE i.organization_id = %s AND (%s::text IS NULL OR i.status = %s) AND (%s::uuid IS NULL OR i.warehouse_id = %s)"
                                         " ORDER BY i.status IN ('approved', 'cancelled'), i.deadline DESC LIMIT 300", [org_id, status, status, warehouse_id, warehouse_id])


@router.post("/organizations/{org_id}/stock/inventories", status_code=201, summary="Naplánovať inventúru")
async def create_inventory(org_id: UUID, body: InventoryIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    return await _one(conn, "SELECT stock.save_inventory(%s, NULL, NULL, %s) AS id", [org_id, _json(body)])


@router.get("/stock/inventories/{inv_id}", summary="Inventúra s riadkami a súhrnom")
async def get_inventory(inv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    inv = await _found(conn, INV_SELECT + " WHERE i.id = %s", [inv_id], "Inventúra")
    lines = await _all(conn, "SELECT * FROM stock.inventory_lines_view(%s)", [inv_id])
    return {**inv, "lines": lines, "summary": _summary(lines)}


@router.get("/stock/inventories/{inv_id}/lines/{line_id}/counts", summary="História počítania riadka")
async def line_counts(inv_id: UUID, line_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    await _found(conn, "SELECT id FROM stock.inventories WHERE id = %s", [inv_id], "Inventúra")
    return await _all(conn, "SELECT * FROM stock.line_counts(%s, %s)", [inv_id, line_id])


@router.put("/stock/inventories/{inv_id}", summary="Upraviť naplánovanú inventúru")
async def update_inventory(inv_id: UUID, body: InventoryUpdate, conn: AsyncConnection = Depends(user_db)) -> Row:
    return await _one(conn, "SELECT stock.save_inventory(NULL, %s, %s, %s) AS id", [inv_id, body.version, _json(body, exclude={"version"})])


@router.post("/stock/inventories/{inv_id}/start", summary="Spustiť počítanie (uloží evidovaný stav)")
async def start_inventory(inv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    return await _one(conn, "SELECT stock.start_inventory(%s) AS lines", [inv_id])


@router.post("/stock/inventories/{inv_id}/counts", summary="Zapísať napočítané množstvo (nemení stav skladu)")
async def count(inv_id: UUID, body: CountIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    return (await _one(conn, "SELECT stock.count_item(%s, %s, %s, %s, %s, %s, %s, %s) AS r",
                       [inv_id, body.id, body.material_id, body.location_id, body.mode, body.quantity, body.counted_at, body.note]))["r"]


@router.post("/stock/inventories/{inv_id}/submit", status_code=204, summary="Odoslať inventúru na schválenie")
async def submit_inventory(inv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT stock.submit_inventory(%s)", [inv_id])


@router.post("/stock/inventories/{inv_id}/reopen", status_code=204, summary="Vrátiť na prepočítanie")
async def reopen_inventory(inv_id: UUID, body: ReopenIn, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT stock.reopen_inventory(%s, %s, %s)", [inv_id, body.line_ids, body.note])


@router.post("/stock/inventories/{inv_id}/approve", summary="Schváliť rozdiely a zapísať opravné pohyby")
async def approve_inventory(inv_id: UUID, body: ApproveInventoryIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    return (await _one(conn, "SELECT stock.approve_inventory(%s, %s, %s, %s) AS r", [inv_id, body.version, body.missing_as_zero, body.note]))["r"]


@router.post("/stock/inventories/{inv_id}/cancel", status_code=204, summary="Zrušiť inventúru")
async def cancel_inventory(inv_id: UUID, body: ReverseIn, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT stock.cancel_inventory(%s, %s)", [inv_id, body.reason])


# ------------------------------------------------------------ nastavenia, upozornenia, návrh objednávok, potreba stavieb
@router.get("/organizations/{org_id}/stock/settings", summary="Pravidlá skladu")
async def get_stock_settings(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    return await _found(conn, "SELECT approval_value, approve_writeoff, approve_complaint, separate_approver, inventory_diff_value, unusual_factor, unused_days, confirm_days, horizon_days, version"
                              " FROM stock.settings WHERE organization_id = %s", [org_id], "Firma")


@router.patch("/organizations/{org_id}/stock/settings", summary="Zmeniť pravidlá skladu")
async def update_stock_settings(org_id: UUID, body: StockSettingsUpdate, conn: AsyncConnection = Depends(user_db)) -> Row:
    row = await _found(conn, "SELECT id FROM stock.settings WHERE organization_id = %s", [org_id], "Firma")
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if any(v is None for k, v in changes.items() if k not in ("approval_value", "confirm_days")):
        raise HTTPException(422, "Povinná hodnota nemôže byť prázdna.")
    await versioned_update(conn, ("stock", "settings"), row["id"], body.version, changes, set(StockSettingsUpdate.model_fields) - {"version"})
    return await get_stock_settings(org_id, conn)


@router.get("/organizations/{org_id}/stock/alerts", summary="Upozornenia skladu")
async def stock_alerts(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    await _need(conn, org_id)
    return await _all(conn, "SELECT * FROM stock.alerts(%s)", [org_id])


@router.get("/organizations/{org_id}/stock/suggestions", summary="Spotreba a návrh doobjednania (nič sa neodosiela)")
async def suggestions(org_id: UUID, only_needed: bool = True, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    await _need(conn, org_id)
    return await _all(conn, "SELECT s.*, (SELECT x.name FROM procurement.suppliers x WHERE x.id = s.supplier_id) AS supplier_name FROM stock.suggestions(%s) s WHERE NOT %s OR s.suggested > 0", [org_id, only_needed])


NEED_SELECT = """
SELECT n.id, n.project_id, n.material_id, m.code, m.name, m.unit, n.activity_id, a.name AS activity_name, n.quantity, coalesce(a.start_date, n.needed_on) AS needed_on, n.note, n.version,
       coalesce((SELECT -sum(v.quantity) FROM stock.movements v WHERE v.project_id = n.project_id AND v.material_id = n.material_id AND v.kind IN ('issue', 'return')), 0) AS issued,
       coalesce((SELECT sum(b.quantity) FROM stock.balances b JOIN stock.warehouses w ON w.id = b.warehouse_id WHERE b.material_id = n.material_id AND w.kind <> 'custody'), 0) AS on_stock
FROM stock.needs n JOIN stock.materials m ON m.id = n.material_id LEFT JOIN schedule.activities a ON a.id = n.activity_id
"""


@router.get("/projects/{project_id}/material-needs", summary="Plánovaná potreba materiálu stavby")
async def list_needs(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    return await _all(conn, NEED_SELECT + " WHERE n.project_id = %s AND n.record_status = 'active' ORDER BY needed_on, m.code", [project_id])


@router.post("/projects/{project_id}/material-needs", status_code=201, summary="Naplánovať potrebu materiálu")
async def create_need(project_id: UUID, body: NeedIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    p = await _found(conn, "SELECT organization_id FROM projects.projects WHERE id = %s", [project_id], "Stavba")
    new_id = uuid4()
    await conn.execute("INSERT INTO stock.needs (id, organization_id, project_id, material_id, activity_id, quantity, needed_on, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                       [new_id, p["organization_id"], project_id, body.material_id, body.activity_id, body.quantity, body.needed_on, body.note])
    return {"id": new_id}


@router.delete("/stock/needs/{need_id}", status_code=204, summary="Zrušiť plánovanú potrebu")
async def archive_need(need_id: UUID, version: int, conn: AsyncConnection = Depends(user_db)) -> None:
    await versioned_update(conn, ("stock", "needs"), need_id, version, {"record_status": "archived"}, {"record_status"})


# ------------------------------------------------------------ súbory
@router.get("/materials/{mat_id}/files", summary="Fotky a dokumenty položky")
async def list_files(mat_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    return await _all(conn, "SELECT id, kind, title, file_name, mime_type, size_bytes, created_at FROM stock.files WHERE material_id = %s AND status = 'ready' AND record_status = 'active'"
                            " AND kind <> 'movement' ORDER BY created_at DESC", [mat_id])


@router.post("/materials/{mat_id}/files", response_model=FileUploadTicket, status_code=201, summary="Začať nahrávanie fotky alebo dokladu")
async def start_file(mat_id: UUID, body: StockFileStart, conn: AsyncConnection = Depends(user_db)) -> FileUploadTicket:
    storage.ensure_configured()
    name = body.file_name.replace("\\", "_").replace("/", "_").strip() or "subor"
    row = await _one(conn, "SELECT * FROM stock.begin_upload(%s, %s, %s, %s, %s, %s, %s)", [mat_id, body.kind, body.request_id, body.title, name, body.mime_type, body.size_bytes])
    t = storage.presign_upload(row["storage_key"], body.mime_type, body.size_bytes)
    return FileUploadTicket(file_id=row["file_id"], upload_url=t["url"], method=t["method"], headers=t["headers"], expires_in=get_settings().s3_url_ttl_seconds)


@router.post("/stock/files/{file_id}/complete", summary="Dokončiť nahrávanie (overí súbor v úložisku)")
async def finish_file(file_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Any:
    storage.ensure_configured()
    f = await _found(conn, "SELECT * FROM stock.files WHERE id = %s", [file_id], "Príloha")
    obj = await run_in_threadpool(storage.stat_object, f["storage_key"])
    if obj is None:
        raise HTTPException(409, "Súbor sa v úložisku zatiaľ nenachádza. Nahrajte ho a skúste to znova.")
    ok = obj["size"] == f["size_bytes"]
    await conn.execute("SELECT stock.finish_upload(%s, %s)", [file_id, ok])
    return {"id": file_id, "status": "ready"} if ok else JSONResponse(status_code=422, content={"detail": "Nahratý súbor nezodpovedá ohlásenej veľkosti. Nahrajte ho znova."})


@router.get("/stock/files/{file_id}/download", response_model=DownloadLink, summary="Krátkodobý odkaz na súbor")
async def download_file(file_id: UUID, conn: AsyncConnection = Depends(user_db)) -> DownloadLink:
    storage.ensure_configured()
    f = await _found(conn, "SELECT * FROM stock.files WHERE id = %s", [file_id], "Príloha")
    if f["status"] != "ready" or f["record_status"] != "active":
        raise HTTPException(409, "Súbor nie je dostupný.")
    url = storage.presign_view(f["storage_key"], f["mime_type"]) if f["mime_type"].startswith("image/") else storage.presign_download(f["storage_key"], f["file_name"], f["mime_type"])
    return DownloadLink(url=url, expires_in=get_settings().s3_url_ttl_seconds)


@router.post("/stock/files/{file_id}/archive", status_code=204, summary="Odstrániť súbor z karty")
async def archive_file(file_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT stock.archive_file(%s)", [file_id])


# ------------------------------------------------------------ tlač QR etikiet
def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def _label_rows(conn: AsyncConnection, org_id: UUID, f: LabelsIn) -> list[Row]:
    base = get_settings().public_app_url.rstrip("/")
    where, params = [], [org_id]

    def add(cond: str, *vals: Any) -> None:
        if vals[0] not in (None, ""):
            where.append(cond)
            params.extend(vals)

    if f.target == "locations":
        add("l.id = ANY (%s)", f.ids)
        if f.q:
            add("(l.code ILIKE %s OR z.name ILIKE %s)", _like(f.q), _like(f.q))
        add("l.warehouse_id = %s", f.warehouse_id)
        add("l.zone_id = %s", f.zone_id)
        add("l.rack = %s", f.rack)
        add("l.id = %s", f.location_id)
        if f.address:
            add("w.address ILIKE %s", _like(f.address))
        rows = await _all(conn, "SELECT l.id, l.code, coalesce(z.name, 'Pozícia') AS name, w.code || coalesce(' / ' || z.code, '') || coalesce(' / ' || l.rack, '') AS place, q.token"
                                " FROM stock.locations l JOIN stock.warehouses w ON w.id = l.warehouse_id JOIN stock.qr_codes q ON q.location_id = l.id LEFT JOIN stock.zones z ON z.id = l.zone_id"
                                " WHERE l.organization_id = %s AND l.is_active" + "".join(f" AND {c}" for c in where) + f" ORDER BY w.code, z.code, l.rack, l.code LIMIT {MAX_LABELS + 1}", params)
    else:
        add("m.id = ANY (%s)", f.ids)
        if f.q:
            add("(m.code ILIKE %s OR m.name ILIKE %s)", _like(f.q), _like(f.q))
        add("m.item_type = %s", f.item_type)
        add("lower(m.category) = lower(%s)", f.category)
        add("lower(m.manufacturer) = lower(%s)", f.manufacturer)
        # Umiestnenie: položka sa vypíše, ak v zvolenom sklade alebo na pozícii leží.
        place, pparams = "", []
        for cond, val in (("p.warehouse_id = %s", f.warehouse_id), ("p.location_id = %s", f.location_id), ("l.zone_id = %s", f.zone_id), ("l.rack = %s", f.rack),
                          ("w.address ILIKE %s", _like(f.address) if f.address else None)):
            if val:
                place += f" AND {cond}"
                pparams.append(val)
        state = {"all": "", "in_stock": " AND coalesce(t.q, 0) > 0", "empty": " AND coalesce(t.q, 0) = 0", "below_minimum": " AND m.min_quantity > 0 AND coalesce(t.q, 0) < m.min_quantity"}[f.stock_state]
        rows = await _all(conn, "SELECT m.id, m.code, m.name, m.unit, q.token, x.place FROM stock.materials m JOIN stock.qr_codes q ON q.material_id = m.id"
                                " LEFT JOIN LATERAL (SELECT sum(b.quantity) AS q FROM stock.balances b JOIN stock.warehouses bw ON bw.id = b.warehouse_id WHERE b.material_id = m.id AND bw.kind <> 'custody'"
                                " AND (%s::uuid IS NULL OR b.warehouse_id = %s)) t ON true"
                                " LEFT JOIN LATERAL (SELECT w.code || coalesce(' / ' || l.code, '') AS place FROM (" + PLACES + " AND b.material_id = m.id) p JOIN stock.warehouses w ON w.id = p.warehouse_id"
                                " LEFT JOIN stock.locations l ON l.id = p.location_id WHERE w.kind <> 'custody'" + place + " ORDER BY p.location_id IS NULL, p.quantity DESC LIMIT 1) x ON true"
                                " WHERE m.organization_id = %s AND m.is_active" + "".join(f" AND {c}" for c in where) + (" AND x.place IS NOT NULL" if place else "") + state
                                + f" ORDER BY m.code LIMIT {MAX_LABELS + 1}", [f.warehouse_id, f.warehouse_id, *pparams, *params])
    if len(rows) * f.copies > MAX_LABELS:
        raise HTTPException(422, f"Naraz sa dá vytlačiť najviac {MAX_LABELS} etikiet. Zúžte filter.")
    return [{**r, "url": f"{base}/q/{r['token']}"} for r in rows]


def _layout(f: LabelsIn) -> labels.Layout:
    layout = labels.Layout(f.printer, f.width, f.height, f.margin_top, f.margin_left, f.gap_x, f.gap_y, f.skip, f.border)
    if 0 in layout.grid:
        raise HTTPException(422, "Etiketa sa s týmito rozmermi a okrajmi na stranu A4 nezmestí.")
    return layout


@router.post("/organizations/{org_id}/stock/labels", summary="Náhľad etikiet podľa filtra (zoznam, počet, strany)")
async def labels_preview(org_id: UUID, body: LabelsIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    await _need(conn, org_id)
    layout = _layout(body)
    rows = await _label_rows(conn, org_id, body)
    count_ = len(rows) * body.copies
    cols, per_col = layout.grid
    # Obrázok QR kódu iba pri prvých položkách, aby náhľad veľkého výberu ostal rýchly.
    rows = [{**r, "qr": labels.qr_uri(r["url"]) if i < 60 else None} for i, r in enumerate(rows)]
    return {"items": rows, "count": count_, "pages": layout.pages(count_), "columns": cols, "rows": per_col}


@router.post("/organizations/{org_id}/stock/labels/pdf", summary="PDF s QR etiketami (hárok A4 alebo termotlačiareň)")
async def labels_pdf(org_id: UUID, body: LabelsIn, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _need(conn, org_id)
    layout = _layout(body)
    rows = await _label_rows(conn, org_id, body)
    if not rows:
        raise HTTPException(422, "Filtru nezodpovedá žiadna položka.")
    pdf = await run_in_threadpool(labels.labels_pdf, [r for r in rows for _ in range(body.copies)], layout)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="qr-etikety.pdf"'})


# ------------------------------------------------------------ prehľady
@router.get("/organizations/{org_id}/stock/dashboard", summary="Prehľad skladu")
async def dashboard(org_id: UUID, date_from: date | None = None, date_to: date | None = None, warehouse_id: UUID | None = None, project_id: UUID | None = None,
                    person_id: UUID | None = None, vehicle_id: UUID | None = None, category: str | None = Query(None, max_length=100), conn: AsyncConnection = Depends(user_db)) -> Row:
    await _need(conn, org_id)
    to = date_to or date.today()
    frm = date_from or to - timedelta(days=29)
    if frm > to or (to - frm).days > 1100:
        raise HTTPException(422, "Neplatné obdobie (najviac 3 roky).")
    p = {"o": org_id, "f": frm, "t": to, "w": warehouse_id, "p": project_id, "e": person_id, "v": vehicle_id, "c": category}
    mv = """ FROM stock.movements m JOIN stock.materials x ON x.id = m.material_id WHERE m.organization_id = %(o)s AND m.movement_date BETWEEN %(f)s AND %(t)s
             AND (%(w)s::uuid IS NULL OR m.warehouse_id = %(w)s) AND (%(p)s::uuid IS NULL OR m.project_id = %(p)s) AND (%(e)s::uuid IS NULL OR m.person_employee_id = %(e)s)
             AND (%(v)s::uuid IS NULL OR m.vehicle_id = %(v)s) AND (%(c)s::text IS NULL OR lower(x.category) = lower(%(c)s))"""
    warehouses = await _all(conn, "SELECT w.id, w.code, w.name, w.kind, w.currency, coalesce(sum(b.value), 0) AS value, count(b.material_id) FILTER (WHERE b.quantity > 0) AS items"
                                  " FROM stock.warehouses w LEFT JOIN stock.balances b ON b.warehouse_id = w.id AND (%(c)s::text IS NULL OR EXISTS (SELECT 1 FROM stock.materials x WHERE x.id = b.material_id"
                                  " AND lower(x.category) = lower(%(c)s))) WHERE w.organization_id = %(o)s AND w.is_active AND (%(w)s::uuid IS NULL OR w.id = %(w)s) GROUP BY w.id ORDER BY w.code", p)
    flows = await _all(conn, "SELECT m.kind::text AS kind, m.currency, count(*) FILTER (WHERE m.reverses_id IS NULL) AS count, sum(m.amount) FILTER (WHERE m.quantity > 0 AND m.reverses_id IS NULL AND m.reversed_by_id IS NULL) AS value_in,"
                             " -sum(m.amount) FILTER (WHERE m.quantity < 0 AND m.reverses_id IS NULL AND m.reversed_by_id IS NULL) AS value_out" + mv + " GROUP BY 1, 2 ORDER BY 1", p)
    months = await _all(conn, "SELECT date_trunc('month', m.movement_date)::date AS month, m.currency, sum(m.amount) FILTER (WHERE m.kind = 'receipt') AS received, -sum(m.amount) FILTER (WHERE m.kind IN ('issue', 'return')) AS issued"
                        + mv + " GROUP BY 1, 2 ORDER BY 1", p)
    projects = await _all(conn, "SELECT m.project_id, stock.project_label(m.organization_id, m.project_id) AS project, m.currency, -sum(m.amount) AS value" + mv
                          + " AND m.kind IN ('issue', 'return') AND m.project_id IS NOT NULL GROUP BY 1, 2, 3 HAVING sum(m.amount) <> 0 ORDER BY 4 DESC LIMIT 20", p)
    inv = await _one(conn, "SELECT coalesce(-sum(l.diff_value) FILTER (WHERE l.diff_value < 0), 0) AS shortage_value, coalesce(sum(l.diff_value) FILTER (WHERE l.diff_value > 0), 0) AS surplus_value,"
                           " count(*) FILTER (WHERE l.diff <> 0) AS differences FROM stock.inventory_lines_done(%(o)s, %(f)s, %(t)s, %(w)s) l", p)
    counts = await _one(conn, "SELECT (SELECT count(*) FROM stock.materials WHERE organization_id = %(o)s AND is_active AND (%(c)s::text IS NULL OR lower(category) = lower(%(c)s))) AS item_count,"
                              " (SELECT count(*) FROM stock.warehouses WHERE organization_id = %(o)s AND is_active AND kind <> 'custody') AS warehouse_count,"
                              " (SELECT count(*) FROM stock.alerts(%(o)s) WHERE kind IN ('below_minimum', 'out_of_stock')) AS below_minimum,"
                              " (SELECT count(*) FROM stock.inventories WHERE organization_id = %(o)s AND status = 'review') AS inventories_waiting,"
                              " (SELECT count(*) FROM stock.requests WHERE organization_id = %(o)s AND status = 'pending') AS requests_waiting", p)
    return {"date_from": frm, "date_to": to, "warehouses": warehouses, "flows": flows, "months": months, "projects": projects, "inventory": inv, **counts}


@router.get("/projects/{project_id}/logistics", summary="Doprava, mechanizácia a materiál stavby")
async def logistics(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    pr = await _found(conn, "SELECT id, currency, core.has_project_permission(id, 'cost.read') AS ok FROM projects.projects WHERE id = %s", [project_id], "Stavba")
    if not pr["ok"]:
        raise HTTPException(403, "Na náklady tejto stavby nemáte oprávnenie.")
    vehicles = await _all(conn, """
        SELECT v.id, v.code, v.name, v.category, coalesce(v.category IN ('machine', 'forklift', 'excavator'), false) AS machine, sum(e.amount) AS amount,
               (SELECT coalesce(sum(t.distance_km), 0) FROM fleet.trips t WHERE t.vehicle_id = v.id AND t.project_id = %(p)s AND t.status <> 'cancelled') AS km,
               (SELECT count(*) FROM fleet.trips t WHERE t.vehicle_id = v.id AND t.project_id = %(p)s AND t.status <> 'cancelled') AS trips,
               (SELECT coalesce(sum(w.hours), 0) FROM fleet.work_logs w WHERE w.vehicle_id = v.id AND w.project_id = %(p)s AND w.record_status = 'active') AS hours
        FROM (SELECT DISTINCT x.vehicle_id FROM (SELECT vehicle_id FROM fleet.trips WHERE project_id = %(p)s AND status <> 'cancelled' UNION ALL SELECT vehicle_id FROM fleet.work_logs WHERE project_id = %(p)s AND record_status = 'active'
              UNION ALL SELECT c.vehicle_id FROM fleet.cost_allocations a JOIN fleet.costs c ON c.id = a.cost_id WHERE a.project_id = %(p)s AND a.record_status = 'active') x) u
        JOIN fleet.vehicles v ON v.id = u.vehicle_id
        LEFT JOIN (SELECT c.vehicle_id, a.amount FROM fleet.cost_allocations a JOIN fleet.costs c ON c.id = a.cost_id WHERE a.project_id = %(p)s AND a.record_status = 'active') e ON e.vehicle_id = v.id
        GROUP BY v.id ORDER BY v.code""", {"p": project_id})
    materials = await _all(conn, """
        SELECT m.material_id, x.code, x.name, x.unit, -sum(m.quantity) FILTER (WHERE m.kind = 'issue') AS issued, coalesce(sum(m.quantity) FILTER (WHERE m.kind = 'return'), 0) AS returned,
               -sum(m.amount) AS amount FROM stock.movements m LEFT JOIN stock.materials x ON x.id = m.material_id
        WHERE m.project_id = %s AND m.kind IN ('issue', 'return') GROUP BY m.material_id, x.code, x.name, x.unit HAVING sum(m.quantity) <> 0 OR sum(m.amount) <> 0 ORDER BY x.code""", [project_id])
    total = await _one(conn, "SELECT coalesce(sum(amount) FILTER (WHERE source = 'fleet'), 0) AS fleet, coalesce(sum(amount) FILTER (WHERE source = 'warehouse'), 0) AS stock,"
                             " coalesce(sum(amount), 0) AS all_costs FROM controlling.cost_entries WHERE project_id = %s AND record_status = 'active'", [project_id])
    machine = sum((v["amount"] or 0 for v in vehicles if v["machine"]), start=0)
    waiting = await _all(conn, "SELECT m.id, m.doc_no, m.movement_date, x.name, x.unit, -m.quantity AS quantity, coalesce(stock.can_confirm(m), false) AS can_confirm FROM stock.movements m JOIN stock.materials x ON x.id = m.material_id"
                               " WHERE m.project_id = %s AND m.kind = 'issue' AND m.request_id IS NOT NULL AND m.confirmed_at IS NULL AND m.reverses_id IS NULL AND m.reversed_by_id IS NULL ORDER BY m.seq DESC LIMIT 100", [project_id])
    return {"currency": pr["currency"], "transport_cost": total["fleet"] - machine, "machinery_cost": machine, "material_cost": total["stock"], "total_cost": total["all_costs"],
            "vehicles": vehicles, "materials": materials, "waiting": waiting}
