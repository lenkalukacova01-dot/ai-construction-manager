"""Dodávatelia, hodnotenie dodávateľov a objednávky (nákup) so schvaľovaním a príjmom dodávok.

Stav objednávky, číslovanie, limity schvaľovania a príjem menia iba databázové funkcie
(SECURITY DEFINER) so stráženými prechodmi; RLS určuje, kto čo vidí."""
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from psycopg import AsyncConnection

from ..deps import user_db
from ..order_pdf import build_order_pdf
from ..schemas_procurement import (
    CancelIn,
    DecisionIn,
    Evaluation,
    EvaluationIn,
    Line,
    LineIn,
    LineUpdate,
    LinkedInvoice,
    OrderDetail,
    OrderIn,
    OrderSummary,
    OrderUpdate,
    PoStatus,
    ProcurementSettings,
    ProcurementSettingsIn,
    ProjectProcurement,
    Receipt,
    ReceiveIn,
    Supplier,
    SupplierDetail,
    SupplierIn,
    SupplierUpdate,
    VersionIn,
)
from ..sqlutil import versioned_update
from .finance import file_stub
from .workforce import _has, _org_member

router = APIRouter(tags=["Dodávatelia a objednávky"])

SUPPLIER_SELECT = """
SELECT s.id, s.kind, s.name, s.ico, s.dic, s.ic_dph, s.address, s.contact_person, s.email, s.phone, s.iban, s.trades, s.note,
       s.is_active, s.version,
       (SELECT round(avg((e.price_score + e.quality_score + e.deadline_score + e.communication_score) / 4.0), 2)
          FROM procurement.supplier_evaluations e WHERE e.supplier_id = s.id) AS rating,
       (SELECT count(*) FROM procurement.supplier_evaluations e WHERE e.supplier_id = s.id) AS evaluations,
       (SELECT count(*) FROM procurement.purchase_orders o WHERE o.supplier_id = s.id) AS orders
FROM procurement.suppliers s
"""
SUPPLIER_FIELDS = ("kind", "name", "ico", "dic", "ic_dph", "address", "contact_person", "email", "phone", "iban", "trades", "note")

ORDER_SELECT = """
SELECT o.id, o.project_id, p.project_number, p.name AS project_name, o.supplier_id, s.name AS supplier_name, o.number, o.title,
       o.status, o.currency, o.delivery_date, o.total_net, o.total_vat, o.total_gross,
       core.colleague_name(o.organization_id, o.submitted_by) AS submitted_by_name,
       core.colleague_name(o.organization_id, o.approved_by) AS approved_by_name, o.approved_at, o.rejection_reason,
       o.created_at, o.version, procurement.can_approve(o.id) AS can_approve,
       o.delivery_address, o.note, o.cancel_reason
FROM procurement.purchase_orders o
LEFT JOIN projects.projects p ON p.id = o.project_id
LEFT JOIN procurement.suppliers s ON s.id = o.supplier_id
"""
SUMMARY_FIELDS = set(OrderSummary.model_fields)
LINE_SELECT = """
SELECT l.id, l.position, l.material_id, m.code AS material_code, l.description, l.unit, l.quantity, l.unit_price, l.vat_rate,
       l.net_amount, l.budget_code, l.received_qty, l.version
FROM procurement.purchase_order_lines l LEFT JOIN stock.materials m ON m.id = l.material_id
"""
LINE_UPDATABLE = {"material_id", "description", "unit", "quantity", "unit_price", "vat_rate", "budget_code", "position"}


def _summary(row: dict) -> OrderSummary:
    return OrderSummary(**{k: v for k, v in row.items() if k in SUMMARY_FIELDS})


async def _supplier(conn: AsyncConnection, supplier_id: UUID) -> tuple[Supplier, UUID]:
    row = await (await conn.execute(SUPPLIER_SELECT.replace("SELECT s.id,", "SELECT s.organization_id, s.id,", 1)
                                    + " WHERE s.id = %s", [supplier_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Dodávateľ neexistuje alebo k nemu nemáte prístup.")
    org = row.pop("organization_id")
    sup = Supplier(**row, can_manage=await _has(conn, org, "supplier.manage"))
    return sup, org


async def _project(conn: AsyncConnection, project_id: UUID) -> dict:
    row = await (await conn.execute("SELECT id, organization_id, currency FROM projects.projects WHERE id = %s",
                                    [project_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Projekt neexistuje alebo k nemu nemáte prístup.")
    return row


async def _perm(conn: AsyncConnection, project_id: UUID, base: str) -> bool:
    row = await (await conn.execute("SELECT core.has_project_permission(%s, %s) AS ok", [project_id, base])).fetchone()
    return bool(row["ok"])


async def _order(conn: AsyncConnection, order_id: UUID) -> OrderDetail:
    row = await (await conn.execute(ORDER_SELECT + " WHERE o.id = %s", [order_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Objednávka neexistuje alebo k nej nemáte prístup.")
    lines = [Line(**r) for r in await (await conn.execute(
        LINE_SELECT + " WHERE l.order_id = %s ORDER BY l.position, l.created_at", [order_id])).fetchall()]
    receipts = [Receipt(**r) for r in await (await conn.execute(
        """SELECT r.id, r.line_id, l.description, r.quantity, l.unit, r.received_on, r.delivery_note, w.name AS warehouse_name,
                  r.stock_movement_id, core.colleague_name(r.organization_id, r.created_by) AS author_name, r.created_at
           FROM procurement.receipts r JOIN procurement.purchase_order_lines l ON l.id = r.line_id
           LEFT JOIN stock.warehouses w ON w.id = r.warehouse_id
           WHERE r.order_id = %s ORDER BY r.received_on, r.created_at""", [order_id])).fetchall()]
    invoices = [LinkedInvoice(**r) for r in await (await conn.execute(
        "SELECT id, number, status::text AS status, issue_date, total_net, total_gross FROM finance.invoices"
        " WHERE purchase_order_id = %s ORDER BY issue_date", [order_id])).fetchall()]
    invoiced = sum((i.total_net for i in invoices if i.status == "approved"), Decimal("0"))
    received = sum(((ln.received_qty * ln.unit_price).quantize(Decimal("0.01")) for ln in lines), Decimal("0"))
    status, pid = row["status"], row["project_id"]
    write, approve = await _perm(conn, pid, "purchase.write"), await _perm(conn, pid, "purchase.approve")
    receive = await _perm(conn, pid, "purchase.receive")
    return OrderDetail(
        **row, lines=lines, receipts=receipts, invoices=invoices, invoiced_net=invoiced,
        invoice_difference=invoiced - row["total_net"], received_value=received,
        can_edit=status == "draft" and write, can_submit=status == "draft" and write and bool(lines),
        can_cancel=(status in ("draft", "submitted") and write) or (status == "approved" and approve),
        can_receive=status in ("approved", "partially_received") and receive,
        can_close=status in ("approved", "partially_received", "received") and approve)


# ------------------------------------------------------------ dodávatelia
@router.get("/organizations/{org_id}/suppliers", response_model=list[Supplier], summary="Register dodávateľov")
async def list_suppliers(org_id: UUID, q: str | None = Query(None, max_length=100),
                         kind: str | None = Query(None, pattern="^(supplier|subcontractor)$"),
                         include_inactive: bool = False, conn: AsyncConnection = Depends(user_db)) -> list[Supplier]:
    await _org_member(conn, org_id)
    if not await _has(conn, org_id, "supplier.read"):
        raise HTTPException(403, "Register dodávateľov nemáte oprávnenie zobraziť.")
    where, params = ["s.organization_id = %s"], [org_id]
    if not include_inactive:
        where.append("s.is_active")
    if q:
        where.append("(s.name ILIKE %s OR s.ico = %s OR s.trades ILIKE %s)")
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        params += [like, q, like]
    if kind:
        where.append("s.kind IN (%s, 'both')")
        params.append(kind)
    rows = await (await conn.execute(SUPPLIER_SELECT + " WHERE " + " AND ".join(where) + " ORDER BY s.name", params)).fetchall()
    manage = await _has(conn, org_id, "supplier.manage")
    return [Supplier(**r, can_manage=manage) for r in rows]


@router.post("/organizations/{org_id}/suppliers", response_model=Supplier, status_code=201, summary="Pridať dodávateľa")
async def create_supplier(org_id: UUID, body: SupplierIn, conn: AsyncConnection = Depends(user_db)) -> Supplier:
    await _org_member(conn, org_id)
    new_id = uuid4()
    values = body.model_dump()
    values["kind"] = body.kind.value
    values["name"] = body.name.strip()
    cols = ["id", "organization_id", *SUPPLIER_FIELDS]
    await conn.execute(f"INSERT INTO procurement.suppliers ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
                       [new_id, org_id, *[values[c] for c in SUPPLIER_FIELDS]])
    return (await _supplier(conn, new_id))[0]


@router.get("/suppliers/{supplier_id}", response_model=SupplierDetail, summary="Detail dodávateľa")
async def get_supplier(supplier_id: UUID, conn: AsyncConnection = Depends(user_db)) -> SupplierDetail:
    sup, _ = await _supplier(conn, supplier_id)
    evals = [Evaluation(**r) for r in await (await conn.execute(
        """SELECT e.id, e.project_id, p.project_number, e.price_score, e.quality_score, e.deadline_score, e.communication_score,
                  round((e.price_score + e.quality_score + e.deadline_score + e.communication_score) / 4.0, 2) AS average,
                  e.comment, core.colleague_name(e.organization_id, e.created_by) AS author_name, e.created_at,
                  e.created_by = auth.uid() AS own
           FROM procurement.supplier_evaluations e LEFT JOIN projects.projects p ON p.id = e.project_id
           WHERE e.supplier_id = %s ORDER BY e.created_at DESC""", [supplier_id])).fetchall()]
    orders = [_summary(r) for r in await (await conn.execute(
        ORDER_SELECT + " WHERE o.supplier_id = %s ORDER BY o.created_at DESC LIMIT 200", [supplier_id])).fetchall()]
    return SupplierDetail(**sup.model_dump(), evaluation_list=evals, order_list=orders)


@router.patch("/suppliers/{supplier_id}", response_model=Supplier, summary="Upraviť alebo deaktivovať dodávateľa")
async def update_supplier(supplier_id: UUID, body: SupplierUpdate, conn: AsyncConnection = Depends(user_db)) -> Supplier:
    await _supplier(conn, supplier_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("kind", "name", "is_active"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Názov, typ a stav dodávateľa sú povinné.")
    if "kind" in changes:
        changes["kind"] = changes["kind"].value
    await versioned_update(conn, ("procurement", "suppliers"), supplier_id, body.version, changes, {*SUPPLIER_FIELDS, "is_active"})
    return (await _supplier(conn, supplier_id))[0]


@router.post("/suppliers/{supplier_id}/evaluations", response_model=SupplierDetail, summary="Ohodnotiť dodávateľa")
async def evaluate_supplier(supplier_id: UUID, body: EvaluationIn, conn: AsyncConnection = Depends(user_db)) -> SupplierDetail:
    _, org = await _supplier(conn, supplier_id)
    if body.project_id:
        await _project(conn, body.project_id)
    existing = await (await conn.execute(
        "SELECT id FROM procurement.supplier_evaluations WHERE supplier_id = %s AND project_id IS NOT DISTINCT FROM %s"
        " AND created_by = auth.uid()", [supplier_id, body.project_id])).fetchone()
    scores = [body.price_score, body.quality_score, body.deadline_score, body.communication_score, body.comment]
    if existing:
        await conn.execute(
            "UPDATE procurement.supplier_evaluations SET price_score = %s, quality_score = %s, deadline_score = %s,"
            " communication_score = %s, comment = %s WHERE id = %s", [*scores, existing["id"]])
    else:
        await conn.execute(
            "INSERT INTO procurement.supplier_evaluations (organization_id, supplier_id, project_id, price_score, quality_score,"
            " deadline_score, communication_score, comment) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            [org, supplier_id, body.project_id, *scores])
    return await get_supplier(supplier_id, conn)


# ------------------------------------------------------------ nastavenia
@router.get("/organizations/{org_id}/procurement/settings", response_model=ProcurementSettings, summary="Nastavenia schvaľovania")
async def get_settings(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ProcurementSettings:
    await _org_member(conn, org_id)
    row = await (await conn.execute("SELECT approval_limit, allow_self_approval FROM procurement.settings WHERE organization_id = %s",
                                    [org_id])).fetchone()
    return ProcurementSettings(approval_limit=row["approval_limit"] if row else None,
                               allow_self_approval=row["allow_self_approval"] if row else False,
                               can_manage=await _has(conn, org_id, "procurement.settings.manage"))


@router.put("/organizations/{org_id}/procurement/settings", response_model=ProcurementSettings, summary="Zmeniť nastavenia schvaľovania")
async def put_settings(org_id: UUID, body: ProcurementSettingsIn, conn: AsyncConnection = Depends(user_db)) -> ProcurementSettings:
    await _org_member(conn, org_id)
    if not await _has(conn, org_id, "procurement.settings.manage"):
        raise HTTPException(403, "Na zmenu nastavení nákupu nemáte oprávnenie.")
    await conn.execute(
        "INSERT INTO procurement.settings (organization_id, approval_limit, allow_self_approval) VALUES (%s, %s, %s)"
        " ON CONFLICT (organization_id) DO UPDATE SET approval_limit = EXCLUDED.approval_limit,"
        " allow_self_approval = EXCLUDED.allow_self_approval", [org_id, body.approval_limit, body.allow_self_approval])
    return await get_settings(org_id, conn)


# ------------------------------------------------------------ objednávky
@router.get("/organizations/{org_id}/purchase-orders", response_model=list[OrderSummary], summary="Objednávky firmy")
async def list_orders(org_id: UUID, status: PoStatus | None = None, scope: str = Query("all", pattern="^(all|approve)$"),
                      supplier_id: UUID | None = None, conn: AsyncConnection = Depends(user_db)) -> list[OrderSummary]:
    await _org_member(conn, org_id)
    where, params = ["o.organization_id = %s"], [org_id]
    if status:
        where.append("o.status = %s")
        params.append(status.value)
    if scope == "approve":
        where.append("procurement.can_approve(o.id)")
    if supplier_id:
        where.append("o.supplier_id = %s")
        params.append(supplier_id)
    rows = await (await conn.execute(ORDER_SELECT + " WHERE " + " AND ".join(where) + " ORDER BY o.created_at DESC LIMIT 500",
                                     params)).fetchall()
    return [_summary(r) for r in rows]


@router.get("/projects/{project_id}/procurement", response_model=ProjectProcurement,
            summary="Objednávky stavby a zaviazané náklady")
async def project_procurement(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ProjectProcurement:
    proj = await _project(conn, project_id)
    if not await _perm(conn, project_id, "purchase.read"):
        raise HTTPException(403, "Objednávky tejto stavby nemáte oprávnenie zobraziť.")
    rows = await (await conn.execute(ORDER_SELECT + " WHERE o.project_id = %s ORDER BY o.created_at DESC", [project_id])).fetchall()
    orders = [_summary(r) for r in rows]
    # Zaviazané náklady: schválené objednávky mínus to, čo k nim už bolo vyfakturované (po objednávkach, nie pod nulu).
    agg = await (await conn.execute(
        """SELECT coalesce(sum(o.total_net), 0) AS ordered, coalesce(sum(least(inv.net, o.total_net)), 0) AS invoiced,
                  coalesce(sum(greatest(o.total_net - inv.net, 0)), 0) AS committed
           FROM procurement.purchase_orders o
           CROSS JOIN LATERAL (SELECT coalesce(sum(i.total_net), 0) AS net FROM finance.invoices i
                               WHERE i.purchase_order_id = o.id AND i.status = 'approved') inv
           WHERE o.project_id = %s AND o.status IN ('approved', 'partially_received', 'received', 'closed')""",
        [project_id])).fetchone()
    # Uzavretá objednávka už nič nezaväzuje (zvyšok sa nedodá).
    closed = await (await conn.execute(
        """SELECT coalesce(sum(greatest(o.total_net - coalesce((SELECT sum(i.total_net) FROM finance.invoices i
                     WHERE i.purchase_order_id = o.id AND i.status = 'approved'), 0), 0)), 0) AS rest
           FROM procurement.purchase_orders o WHERE o.project_id = %s AND o.status = 'closed'""", [project_id])).fetchone()
    return ProjectProcurement(currency=proj["currency"], ordered_net=agg["ordered"], invoiced_net=agg["invoiced"],
                              committed_net=agg["committed"] - closed["rest"],
                              waiting_approval=sum(1 for o in orders if o.status == PoStatus.submitted), orders=orders)


async def _insert_line(conn: AsyncConnection, order_id: UUID, org_id: UUID, ln: LineIn, position: int) -> None:
    await conn.execute(
        "INSERT INTO procurement.purchase_order_lines (organization_id, order_id, position, material_id, description, unit, quantity,"
        " unit_price, vat_rate, budget_code) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [org_id, order_id, ln.position if ln.position is not None else position, ln.material_id, ln.description.strip(),
         ln.unit.strip(), ln.quantity, ln.unit_price, ln.vat_rate, ln.budget_code])


@router.post("/projects/{project_id}/purchase-orders", response_model=OrderDetail, status_code=201, summary="Nová objednávka (návrh)")
async def create_order(project_id: UUID, body: OrderIn, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    proj = await _project(conn, project_id)
    sup = await (await conn.execute("SELECT organization_id FROM procurement.suppliers WHERE id = %s", [body.supplier_id])).fetchone()
    if sup is None or sup["organization_id"] != proj["organization_id"]:
        raise HTTPException(422, "Dodávateľ neexistuje alebo k nemu nemáte prístup.")
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO procurement.purchase_orders (id, organization_id, project_id, supplier_id, title, delivery_date, delivery_address,"
        " note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, proj["organization_id"], project_id, body.supplier_id, body.title.strip(), body.delivery_date,
         body.delivery_address, body.note])
    for i, ln in enumerate(body.lines):
        await _insert_line(conn, new_id, proj["organization_id"], ln, (i + 1) * 10)
    return await _order(conn, new_id)


@router.get("/purchase-orders/{order_id}", response_model=OrderDetail, summary="Detail objednávky")
async def get_order(order_id: UUID, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    return await _order(conn, order_id)


async def render_order(conn: AsyncConnection, o: OrderDetail) -> tuple[str, bytes]:
    row = await (await conn.execute(
        "SELECT to_jsonb(g) AS org, to_jsonb(s) AS supplier, l.image AS logo FROM procurement.purchase_orders o"
        " JOIN core.organizations g ON g.id = o.organization_id LEFT JOIN procurement.suppliers s ON s.id = o.supplier_id"
        " LEFT JOIN core.organization_logos l ON l.organization_id = g.id WHERE o.id = %s", [o.id])).fetchone()
    body = await run_in_threadpool(build_order_pdf, o, row["org"], row["supplier"] or {"name": o.supplier_name},
                                   bytes(row["logo"]) if row["logo"] else None)
    return f"objednavka-{file_stub(o.number or 'navrh')}.pdf", body


@router.get("/purchase-orders/{order_id}/pdf", summary="Objednávka v PDF pre dodávateľa", response_class=Response,
            responses={200: {"content": {"application/pdf": {}}}})
async def order_pdf(order_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    name, body = await render_order(conn, await _order(conn, order_id))
    return Response(body, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.patch("/purchase-orders/{order_id}", response_model=OrderDetail, summary="Upraviť návrh objednávky")
async def update_order(order_id: UUID, body: OrderUpdate, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    await _order(conn, order_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if ("supplier_id" in changes and changes["supplier_id"] is None) or ("title" in changes and changes["title"] is None):
        raise HTTPException(422, "Dodávateľ a názov objednávky sú povinné.")
    await versioned_update(conn, ("procurement", "purchase_orders"), order_id, body.version, changes,
                           {"supplier_id", "title", "delivery_date", "delivery_address", "note"})
    return await _order(conn, order_id)


@router.delete("/purchase-orders/{order_id}", status_code=204, summary="Zmazať návrh objednávky")
async def delete_order(order_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _order(conn, order_id)
    cur = await conn.execute("DELETE FROM procurement.purchase_orders WHERE id = %s", [order_id])
    if cur.rowcount == 0:
        raise HTTPException(403, "Na zmazanie tejto objednávky nemáte oprávnenie.")
    return Response(status_code=204)


@router.post("/purchase-orders/{order_id}/lines", response_model=OrderDetail, status_code=201, summary="Pridať položku")
async def add_line(order_id: UUID, body: LineIn, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    order = await _order(conn, order_id)
    org = await (await conn.execute("SELECT organization_id FROM procurement.purchase_orders WHERE id = %s", [order_id])).fetchone()
    await _insert_line(conn, order_id, org["organization_id"], body, (max((ln.position for ln in order.lines), default=0) + 10))
    return await _order(conn, order_id)


@router.patch("/purchase-order-lines/{line_id}", response_model=OrderDetail, summary="Upraviť položku")
async def update_line(line_id: UUID, body: LineUpdate, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    row = await (await conn.execute("SELECT order_id FROM procurement.purchase_order_lines WHERE id = %s", [line_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Položka neexistuje alebo k nej nemáte prístup.")
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("description", "unit", "quantity", "unit_price", "vat_rate", "position"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Popis, jednotka, množstvo, cena a sadzba DPH sú povinné.")
    await versioned_update(conn, ("procurement", "purchase_order_lines"), line_id, body.version, changes, LINE_UPDATABLE)
    return await _order(conn, row["order_id"])


@router.delete("/purchase-order-lines/{line_id}", response_model=OrderDetail, summary="Zmazať položku")
async def delete_line(line_id: UUID, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    row = await (await conn.execute("SELECT order_id FROM procurement.purchase_order_lines WHERE id = %s", [line_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Položka neexistuje alebo k nej nemáte prístup.")
    cur = await conn.execute("DELETE FROM procurement.purchase_order_lines WHERE id = %s", [line_id])
    if cur.rowcount == 0:
        raise HTTPException(403, "Na úpravu tejto objednávky nemáte oprávnenie.")
    return await _order(conn, row["order_id"])


@router.post("/purchase-orders/{order_id}/submit", response_model=OrderDetail, summary="Odoslať na schválenie")
async def submit_order(order_id: UUID, body: VersionIn, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    await conn.execute("SELECT procurement.submit_order(%s, %s)", [order_id, body.version])
    return await _order(conn, order_id)


@router.post("/purchase-orders/{order_id}/decide", response_model=OrderDetail, summary="Schváliť alebo zamietnuť objednávku")
async def decide_order(order_id: UUID, body: DecisionIn, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    await conn.execute("SELECT procurement.decide_order(%s, %s, %s, %s)", [order_id, body.approve, body.reason, body.version])
    return await _order(conn, order_id)


@router.post("/purchase-orders/{order_id}/cancel", response_model=OrderDetail, summary="Stornovať objednávku")
async def cancel_order(order_id: UUID, body: CancelIn, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    await conn.execute("SELECT procurement.cancel_order(%s, %s, %s)", [order_id, body.reason, body.version])
    return await _order(conn, order_id)


@router.post("/purchase-orders/{order_id}/close", response_model=OrderDetail, summary="Uzavrieť objednávku")
async def close_order(order_id: UUID, body: VersionIn, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    await conn.execute("SELECT procurement.close_order(%s, %s)", [order_id, body.version])
    return await _order(conn, order_id)


@router.post("/purchase-orders/{order_id}/receive", response_model=OrderDetail, summary="Prijať dodávku (aj na sklad)")
async def receive(order_id: UUID, body: ReceiveIn, conn: AsyncConnection = Depends(user_db)) -> OrderDetail:
    order = await _order(conn, order_id)
    by_id = {ln.id: ln for ln in order.lines}
    for item in body.lines:
        line = by_id.get(item.line_id)
        if line is None:
            raise HTTPException(422, "Položka nepatrí k tejto objednávke.")
        # Sklad sa použije iba pre materiálové položky; ostatné (služby, priama dodávka na stavbu) sa len evidujú.
        warehouse = body.warehouse_id if line.material_id else None
        await conn.execute("SELECT procurement.receive_line(%s, %s, %s, %s, %s, %s)",
                           [item.line_id, item.quantity, body.received_on, warehouse, body.delivery_note, body.note])
    return await _order(conn, order_id)
