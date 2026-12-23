"""Faktúry (prijaté a vydané), úhrady a cash flow.
Výpočty súm, DPH, zámky a oprávnenia sú v databáze; API overuje vstupy a skladá odpovede."""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from psycopg import AsyncConnection, sql

from ..deps import user_db
from ..images import b64, clean_signature
from ..invoice_pdf import build_invoice_pdf
from ..schemas_finance import (
    ApproveBody,
    CancelBody,
    CashFlow,
    CashFlowRow,
    Direction,
    Invoice,
    InvoiceCreate,
    InvoiceDetail,
    InvoiceMarks,
    InvoiceStatus,
    InvoiceUpdate,
    Line,
    LineIn,
    MarksIn,
    Payment,
    PaymentIn,
    VatRow,
)
from ..sqlutil import versioned_update

router = APIRouter(tags=["Faktúry a cash flow"])

INVOICE_SELECT = """
SELECT i.id, i.project_id, p.project_number, p.name AS project_name, i.direction, i.number, i.partner_name, i.partner_ico,
       i.partner_dic, i.partner_ic_dph, i.partner_address, i.issue_date, i.tax_point_date, i.due_date, i.currency, i.vat_mode,
       i.variable_symbol, i.note, i.status, i.approved_at, i.cancel_reason, i.total_net, i.total_vat, i.total_gross,
       i.paid_amount, i.total_gross - i.paid_amount AS remaining,
       CASE WHEN i.status <> 'approved' THEN 'none' WHEN i.paid_amount = 0 THEN 'unpaid'
            WHEN i.paid_amount < i.total_gross THEN 'partial' ELSE 'paid' END AS payment_state,
       (i.status = 'approved' AND i.paid_amount < i.total_gross AND i.due_date < current_date) AS overdue, i.version,
       (i.status = 'draft' AND core.has_project_permission(i.project_id, 'invoice.write')) AS can_edit,
       (core.has_project_permission(i.project_id, 'invoice.approve')) AS can_approve,
       i.purchase_order_id, po.number AS purchase_order_number
FROM finance.invoices i LEFT JOIN projects.projects p ON p.id = i.project_id
LEFT JOIN procurement.purchase_orders po ON po.id = i.purchase_order_id
"""
INVOICE_UPDATABLE = {"number", "partner_name", "partner_ico", "partner_dic", "partner_ic_dph", "partner_address", "issue_date",
                     "tax_point_date", "due_date", "vat_mode", "variable_symbol", "note", "purchase_order_id"}
LINE_COLS = "id, position, description, quantity, unit, unit_price, vat_rate, budget_code, cost_type, net_amount"


def file_stub(value: str) -> str:
    return "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "-" for c in value)[:80]


async def _invoice(conn: AsyncConnection, invoice_id: UUID) -> Invoice:
    row = await (await conn.execute(INVOICE_SELECT + " WHERE i.id = %s", [invoice_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Faktúra neexistuje alebo k nej nemáte prístup.")
    return Invoice(**row)


async def _detail(conn: AsyncConnection, invoice_id: UUID) -> InvoiceDetail:
    inv = await _invoice(conn, invoice_id)
    lines = await (await conn.execute(f"SELECT {LINE_COLS} FROM finance.invoice_lines WHERE invoice_id = %s"
                                      " ORDER BY position, created_at", [invoice_id])).fetchall()
    pays = await (await conn.execute("SELECT id, paid_on, amount, method, note, created_at FROM finance.payments"
                                     " WHERE invoice_id = %s ORDER BY paid_on, created_at", [invoice_id])).fetchall()
    # Rekapitulácia DPH podľa sadzieb (rovnaký výpočet ako databáza).
    by_rate: dict[Decimal, Decimal] = {}
    for ln in lines:
        by_rate[ln["vat_rate"]] = by_rate.get(ln["vat_rate"], Decimal(0)) + ln["net_amount"]
    standard = inv.vat_mode == "standard"
    cent = Decimal("0.01")

    def vat_of(net: Decimal, rate: Decimal) -> Decimal:
        return (net * rate / 100).quantize(cent, rounding=ROUND_HALF_UP) if standard else Decimal("0.00")

    summary = [VatRow(vat_rate=r, net=n, vat=vat_of(n, r)) for r, n in sorted(by_rate.items())]
    detail = InvoiceDetail(**inv.model_dump(), lines=[Line(**ln) for ln in lines], payments=[Payment(**p) for p in pays],
                           vat_summary=summary)
    if inv.direction == Direction.issued and inv.status != InvoiceStatus.draft:
        m = await (await conn.execute(
            "SELECT signature, stamp, created_at, core.colleague_name(organization_id, created_by) AS created_by_name"
            " FROM finance.invoice_marks WHERE invoice_id = %s", [invoice_id])).fetchone()
        if m:
            detail.marks = InvoiceMarks(signature=b64(m["signature"]), stamp=b64(m["stamp"]), created_at=m["created_at"],
                                        created_by_name=m["created_by_name"])
        detail.can_mark = inv.can_approve and inv.status == InvoiceStatus.approved
        if detail.can_mark:
            detail.stamp_available = await (await conn.execute(
                "SELECT 1 FROM core.organization_stamps s JOIN finance.invoices i ON i.organization_id = s.organization_id"
                " WHERE i.id = %s", [invoice_id])).fetchone() is not None
    return detail


async def _draft_invoice_for_lines(conn: AsyncConnection, invoice_id: UUID) -> dict:
    row = await (await conn.execute("SELECT organization_id, status FROM finance.invoices WHERE id = %s", [invoice_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Faktúra neexistuje alebo k nej nemáte prístup.")
    return row


# ------------------------------------------------------------ faktúry
@router.get("/organizations/{org_id}/invoices", response_model=list[Invoice], summary="Faktúry (podľa oprávnení)")
async def list_invoices(org_id: UUID, conn: AsyncConnection = Depends(user_db), project_id: UUID | None = None,
                        direction: Direction | None = None, status: InvoiceStatus | None = None,
                        unpaid: bool = False, overdue: bool = False, q: str | None = Query(None, max_length=100),
                        limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)) -> list[Invoice]:
    where = [sql.SQL("i.organization_id = %s")]
    params: list = [org_id]
    for col, val in (("i.project_id", project_id), ("i.direction", direction.value if direction else None),
                     ("i.status", status.value if status else None)):
        if val is not None:
            where.append(sql.SQL(col + " = %s"))
            params.append(val)
    if unpaid or overdue:
        where.append(sql.SQL("i.status = 'approved' AND i.paid_amount < i.total_gross"))
    if overdue:
        where.append(sql.SQL("i.due_date < current_date"))
    if q:
        where.append(sql.SQL("(i.partner_name ILIKE %s OR i.number ILIKE %s)"))
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        params += [like, like]
    query = sql.SQL(INVOICE_SELECT + " WHERE {} ORDER BY i.issue_date DESC, i.created_at DESC LIMIT %s OFFSET %s").format(
        sql.SQL(" AND ").join(where))
    return [Invoice(**r) for r in await (await conn.execute(query, [*params, limit, offset])).fetchall()]


@router.post("/projects/{project_id}/invoices", response_model=InvoiceDetail, status_code=201, summary="Nová faktúra (návrh)")
async def create_invoice(project_id: UUID, body: InvoiceCreate, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    proj = await (await conn.execute("SELECT organization_id, currency FROM projects.projects WHERE id = %s AND record_status = 'active'",
                                     [project_id])).fetchone()
    if proj is None:
        raise HTTPException(404, "Stavba neexistuje alebo k nej nemáte prístup.")
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO finance.invoices (id, organization_id, project_id, direction, number, partner_name, partner_ico, partner_dic,"
        " partner_ic_dph, partner_address, issue_date, tax_point_date, due_date, currency, vat_mode, variable_symbol, note,"
        " purchase_order_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, proj["organization_id"], project_id, body.direction.value,
         body.number if body.direction == Direction.received else None, body.partner_name, body.partner_ico, body.partner_dic,
         body.partner_ic_dph, body.partner_address, body.issue_date, body.tax_point_date or body.issue_date, body.due_date,
         proj["currency"],
         body.vat_mode.value, body.variable_symbol, body.note, body.purchase_order_id])
    return await _detail(conn, new_id)


@router.get("/invoices/{invoice_id}", response_model=InvoiceDetail, summary="Detail faktúry s riadkami a úhradami")
async def get_invoice(invoice_id: UUID, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    return await _detail(conn, invoice_id)


@router.patch("/invoices/{invoice_id}", response_model=InvoiceDetail, summary="Upraviť návrh faktúry")
async def update_invoice(invoice_id: UUID, body: InvoiceUpdate, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    inv = await _invoice(conn, invoice_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("partner_name", "issue_date", "tax_point_date", "due_date", "vat_mode"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Povinné údaje faktúry nemôžu byť prázdne.")
    if inv.direction == Direction.issued and "number" in changes:
        raise HTTPException(422, "Číslo vystavenej faktúry prideľuje číselná rada pri vystavení.")
    elif "number" in changes and not changes["number"]:
        raise HTTPException(422, "Zadajte číslo faktúry dodávateľa.")
    due, issue = changes.get("due_date", inv.due_date), changes.get("issue_date", inv.issue_date)
    if due < issue:
        raise HTTPException(422, "Splatnosť nemôže byť pred dátumom vystavenia.")
    if "vat_mode" in changes:
        changes["vat_mode"] = changes["vat_mode"].value
    await versioned_update(conn, ("finance", "invoices"), invoice_id, body.version, changes, INVOICE_UPDATABLE)
    return await _detail(conn, invoice_id)


@router.delete("/invoices/{invoice_id}", status_code=204, summary="Zmazať návrh faktúry")
async def delete_invoice(invoice_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _invoice(conn, invoice_id)
    cur = await conn.execute("DELETE FROM finance.invoices WHERE id = %s", [invoice_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Túto faktúru nemáte oprávnenie zmazať.")
    return Response(status_code=204)


@router.post("/invoices/{invoice_id}/lines", response_model=InvoiceDetail, status_code=201, summary="Pridať riadok")
async def add_line(invoice_id: UUID, body: LineIn, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    inv = await _draft_invoice_for_lines(conn, invoice_id)
    pos = await (await conn.execute("SELECT coalesce(max(position), 0) + 10 AS p FROM finance.invoice_lines WHERE invoice_id = %s",
                                    [invoice_id])).fetchone()
    await conn.execute(
        "INSERT INTO finance.invoice_lines (organization_id, invoice_id, position, description, quantity, unit, unit_price,"
        " vat_rate, budget_code, cost_type) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [inv["organization_id"], invoice_id, pos["p"], body.description, body.quantity, body.unit, body.unit_price,
         body.vat_rate, body.budget_code, body.cost_type.value])
    return await _detail(conn, invoice_id)


@router.delete("/invoice-lines/{line_id}", response_model=InvoiceDetail, summary="Zmazať riadok")
async def delete_line(line_id: UUID, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    row = await (await conn.execute("SELECT invoice_id FROM finance.invoice_lines WHERE id = %s", [line_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Riadok neexistuje alebo k nemu nemáte prístup.")
    cur = await conn.execute("DELETE FROM finance.invoice_lines WHERE id = %s", [line_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Tento riadok nemáte oprávnenie zmazať.")
    return await _detail(conn, row["invoice_id"])


@router.post("/invoices/{invoice_id}/approve", response_model=InvoiceDetail,
             summary="Schváliť prijatú (náklad do stavby) alebo vystaviť vydanú faktúru (pridelí číslo)")
async def approve_invoice(invoice_id: UUID, body: ApproveBody, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    await conn.execute("SELECT finance.approve_invoice(%s, %s)", [invoice_id, body.version])
    return await _detail(conn, invoice_id)


@router.post("/invoices/{invoice_id}/cancel", response_model=InvoiceDetail, summary="Stornovať faktúru")
async def cancel_invoice(invoice_id: UUID, body: CancelBody, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    await conn.execute("SELECT finance.cancel_invoice(%s, %s)", [invoice_id, body.reason])
    return await _detail(conn, invoice_id)


# ------------------------------------------------------------ pečiatka, podpis a PDF vydanej faktúry
@router.post("/invoices/{invoice_id}/marks", response_model=InvoiceDetail, status_code=201,
             summary="Pridať pečiatku firmy a vlastnoručný podpis na vystavenú faktúru")
async def add_marks(invoice_id: UUID, body: MarksIn, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    image = await run_in_threadpool(clean_signature, body.signature) if body.signature else None
    await conn.execute("SELECT finance.mark_invoice(%s, %s::bytea, %s)", [invoice_id, image, body.use_stamp])
    return await _detail(conn, invoice_id)


@router.delete("/invoices/{invoice_id}/marks", response_model=InvoiceDetail, summary="Odstrániť pečiatku a podpis z faktúry")
async def delete_marks(invoice_id: UUID, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    await conn.execute("SELECT finance.unmark_invoice(%s)", [invoice_id])
    return await _detail(conn, invoice_id)


async def render_invoice(conn: AsyncConnection, inv: InvoiceDetail) -> tuple[str, bytes]:
    """PDF vydanej faktúry a názov súboru (stiahnutie, odoslanie odberateľovi, balík pre účtovníčku)."""
    if inv.direction != Direction.issued:
        raise HTTPException(409, "PDF sa vytvára iba pre vydané faktúry. Prijatú faktúru nájdete v dokumentoch.")
    row = await (await conn.execute(
        "SELECT coalesce(m.supplier, to_jsonb(o)) AS supplier, l.image AS logo"
        " FROM finance.invoices i JOIN core.organizations o ON o.id = i.organization_id"
        " LEFT JOIN finance.invoice_marks m ON m.invoice_id = i.id"
        " LEFT JOIN core.organization_logos l ON l.organization_id = o.id WHERE i.id = %s", [inv.id])).fetchone()
    body = await run_in_threadpool(build_invoice_pdf, inv, row["supplier"], bytes(row["logo"]) if row["logo"] else None)
    return f"faktura-{file_stub(inv.number or 'navrh')}.pdf", body


@router.get("/invoices/{invoice_id}/pdf", summary="PDF vydanej faktúry s pečiatkou a podpisom", response_class=Response,
            responses={200: {"content": {"application/pdf": {}}}})
async def invoice_pdf(invoice_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    name, body = await render_invoice(conn, await _detail(conn, invoice_id))
    return Response(body, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------ úhrady
@router.post("/invoices/{invoice_id}/payments", response_model=InvoiceDetail, status_code=201, summary="Zapísať úhradu")
async def add_payment(invoice_id: UUID, body: PaymentIn, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    inv = await _draft_invoice_for_lines(conn, invoice_id)
    await conn.execute(
        "INSERT INTO finance.payments (organization_id, invoice_id, paid_on, amount, method, note) VALUES (%s, %s, %s, %s, %s, %s)",
        [inv["organization_id"], invoice_id, body.paid_on, body.amount, body.method.value, body.note])
    return await _detail(conn, invoice_id)


@router.delete("/payments/{payment_id}", response_model=InvoiceDetail, summary="Zrušiť úhradu")
async def delete_payment(payment_id: UUID, conn: AsyncConnection = Depends(user_db)) -> InvoiceDetail:
    row = await (await conn.execute("SELECT invoice_id FROM finance.payments WHERE id = %s", [payment_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Úhrada neexistuje alebo k nej nemáte prístup.")
    cur = await conn.execute("DELETE FROM finance.payments WHERE id = %s", [payment_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Úhrady môže rušiť iba používateľ s oprávnením na úhrady.")
    return await _detail(conn, row["invoice_id"])


# ------------------------------------------------------------ cash flow
@router.get("/organizations/{org_id}/cash-flow", response_model=CashFlow, summary="Cash flow firmy alebo stavby po mesiacoch")
async def cash_flow(org_id: UUID, date_from: date, date_to: date, project_id: UUID | None = None,
                    conn: AsyncConnection = Depends(user_db)) -> CashFlow:
    rows = await (await conn.execute("SELECT * FROM finance.cash_flow(%s, %s, %s, %s)",
                                     [org_id, project_id, date_from, date_to])).fetchall()
    where = "i.organization_id = %s AND i.status = 'approved' AND i.paid_amount < i.total_gross AND i.due_date < current_date"
    params: list = [org_id]
    if project_id:
        where += " AND i.project_id = %s"
        params.append(project_id)
    over = await (await conn.execute(
        f"SELECT i.direction, i.currency, sum(i.total_gross - i.paid_amount) AS s FROM finance.invoices i WHERE {where}"
        " GROUP BY i.direction, i.currency", params)).fetchall()
    return CashFlow(rows=[CashFlowRow(**r) for r in rows],
                    receivables_overdue={r["currency"]: r["s"] for r in over if r["direction"] == "issued"},
                    payables_overdue={r["currency"]: r["s"] for r in over if r["direction"] == "received"})
