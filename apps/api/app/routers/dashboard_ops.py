"""Prevádzkový prehľad pre dashboard: faktúry, cash flow mesiaca, sklad, dochádzka a denník.

Všetky dotazy bežia s právami prihláseného používateľa, takže RLS obmedzí čísla na to, čo smie vidieť.
Sekcia sa vráti iba vtedy, ak má používateľ k modulu oprávnenie (inak null)."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import AsyncConnection
from pydantic import BaseModel

from ..deps import user_db

router = APIRouter(tags=["Dashboard"])


class MoneyByCurrency(BaseModel):
    currency: str
    receivables_open: Decimal
    receivables_overdue: Decimal
    payables_open: Decimal
    payables_overdue: Decimal
    income_month: Decimal
    expense_month: Decimal


class OverdueInvoice(BaseModel):
    id: UUID
    direction: str
    number: str | None
    partner_name: str
    due_date: date
    remaining: Decimal
    currency: str
    project_number: str | None


class InvoicesSection(BaseModel):
    company_wide: bool
    totals: list[MoneyByCurrency]
    drafts_to_approve: int
    overdue: list[OverdueInvoice]


class LowStock(BaseModel):
    material_id: UUID
    code: str
    name: str
    unit: str
    quantity: Decimal
    min_quantity: Decimal


class StockSection(BaseModel):
    value_by_currency: dict[str, Decimal]
    low_stock_count: int
    low_stock: list[LowStock]


class AttendanceSection(BaseModel):
    to_approve_entries: int
    to_approve_hours: Decimal


class DiarySection(BaseModel):
    unsigned_entries: int
    oldest_unsigned: date | None


class HrSection(BaseModel):
    leave_to_approve: int
    absent_today: int
    absent_names: list[str]
    documents_expired: int | None   # iba s oprávnením na personálne doklady
    documents_expiring: int | None


class Operations(BaseModel):
    month: date
    invoices: InvoicesSection | None
    stock: StockSection | None
    attendance: AttendanceSection | None
    diary: DiarySection | None
    hr: HrSection | None = None


async def _perms(conn: AsyncConnection, org_id: UUID) -> set[str]:
    row = await (await conn.execute("SELECT core.is_member(%s) AS m", [org_id])).fetchone()
    if not row["m"]:
        raise HTTPException(403, "Nie ste členom tejto firmy.")
    rows = await (await conn.execute(
        "SELECT code FROM core.permissions p WHERE core.has_permission(%s, p.code)", [org_id])).fetchall()
    return {r["code"] for r in rows}


def _any(perms: set[str], base: str) -> bool:
    return f"{base}.all" in perms or f"{base}.assigned" in perms


@router.get("/organizations/{org_id}/dashboard/operations", response_model=Operations, summary="Prevádzkový prehľad MVP 2")
async def operations(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Operations:
    perms = await _perms(conn, org_id)
    month = date.today().replace(day=1)
    invoices = stock = attendance = diary = None

    if _any(perms, "invoice.read"):
        totals = await (await conn.execute("""
            WITH open AS (
              SELECT i.currency, i.direction, i.total_gross - i.paid_amount AS rem, i.due_date < current_date AS late
              FROM finance.invoices i
              WHERE i.organization_id = %(o)s AND i.status = 'approved' AND i.paid_amount < i.total_gross
            ), paid AS (
              SELECT i.currency, i.direction, p.amount FROM finance.payments p JOIN finance.invoices i ON i.id = p.invoice_id
              WHERE p.organization_id = %(o)s AND i.status = 'approved' AND p.paid_on >= %(m)s
                AND p.paid_on < (%(m)s::date + interval '1 month')
            ), cur AS (SELECT currency FROM open UNION SELECT currency FROM paid)
            SELECT c.currency,
              coalesce((SELECT sum(rem) FROM open WHERE currency = c.currency AND direction = 'issued'), 0) AS receivables_open,
              coalesce((SELECT sum(rem) FROM open WHERE currency = c.currency AND direction = 'issued' AND late), 0) AS receivables_overdue,
              coalesce((SELECT sum(rem) FROM open WHERE currency = c.currency AND direction = 'received'), 0) AS payables_open,
              coalesce((SELECT sum(rem) FROM open WHERE currency = c.currency AND direction = 'received' AND late), 0) AS payables_overdue,
              coalesce((SELECT sum(amount) FROM paid WHERE currency = c.currency AND direction = 'issued'), 0) AS income_month,
              coalesce((SELECT sum(amount) FROM paid WHERE currency = c.currency AND direction = 'received'), 0) AS expense_month
            FROM cur c ORDER BY c.currency""", {"o": org_id, "m": month})).fetchall()
        drafts = await (await conn.execute(
            "SELECT count(*) AS n FROM finance.invoices i WHERE i.organization_id = %s AND i.status = 'draft'"
            " AND core.has_project_permission(i.project_id, 'invoice.approve')"
            " AND EXISTS (SELECT 1 FROM finance.invoice_lines l WHERE l.invoice_id = i.id)", [org_id])).fetchone()
        overdue = await (await conn.execute(
            "SELECT i.id, i.direction, i.number, i.partner_name, i.due_date, i.total_gross - i.paid_amount AS remaining, i.currency,"
            " p.project_number FROM finance.invoices i LEFT JOIN projects.projects p ON p.id = i.project_id"
            " WHERE i.organization_id = %s AND i.status = 'approved' AND i.paid_amount < i.total_gross AND i.due_date < current_date"
            " ORDER BY i.due_date, i.created_at LIMIT 5", [org_id])).fetchall()
        invoices = InvoicesSection(company_wide="invoice.read.all" in perms, totals=[MoneyByCurrency(**r) for r in totals],
                                   drafts_to_approve=drafts["n"], overdue=[OverdueInvoice(**r) for r in overdue])

    if "stock.read" in perms:
        vals = await (await conn.execute(
            "SELECT w.currency, sum(b.value) AS v FROM stock.balances b JOIN stock.warehouses w ON w.id = b.warehouse_id"
            " WHERE b.organization_id = %s GROUP BY w.currency HAVING sum(b.value) > 0", [org_id])).fetchall()
        low = await (await conn.execute(
            "SELECT m.id AS material_id, m.code, m.name, m.unit, coalesce(sum(b.quantity), 0) AS quantity, m.min_quantity"
            " FROM stock.materials m LEFT JOIN stock.balances b ON b.material_id = m.id"
            " WHERE m.organization_id = %s AND m.is_active AND m.min_quantity > 0"
            " GROUP BY m.id HAVING coalesce(sum(b.quantity), 0) < m.min_quantity ORDER BY m.code", [org_id])).fetchall()
        stock = StockSection(value_by_currency={r["currency"]: r["v"] for r in vals}, low_stock_count=len(low),
                             low_stock=[LowStock(**r) for r in low[:5]])

    if _any(perms, "attendance.approve"):
        row = await (await conn.execute(
            "SELECT count(*) AS n, coalesce(sum(t.hours), 0) AS h FROM workforce.time_entries t"
            " WHERE t.organization_id = %s AND t.status = 'submitted' AND core.has_project_permission(t.project_id, 'attendance.approve')",
            [org_id])).fetchone()
        attendance = AttendanceSection(to_approve_entries=row["n"], to_approve_hours=row["h"])

    if _any(perms, "diary.sign"):
        row = await (await conn.execute(
            "SELECT count(*) AS n, min(e.entry_date) AS oldest FROM diary.entries e"
            " WHERE e.organization_id = %s AND e.status = 'draft' AND e.entry_date < current_date"
            " AND core.has_project_permission(e.project_id, 'diary.sign')", [org_id])).fetchone()
        diary = DiarySection(unsigned_entries=row["n"], oldest_unsigned=row["oldest"])

    hr = None
    if _any(perms, "leave.read") or _any(perms, "leave.approve") or "hr.documents.read" in perms:
        todo = await (await conn.execute(
            "SELECT count(*) AS n FROM workforce.leave_requests r WHERE r.organization_id = %s AND r.status = 'pending'"
            " AND workforce.can_approve_leave(r.employee_id)", [org_id])).fetchone()
        absent = await (await conn.execute(
            "SELECT e.last_name || ' ' || e.first_name AS name FROM workforce.leave_requests r"
            " JOIN workforce.employees e ON e.id = r.employee_id WHERE r.organization_id = %s AND r.status = 'approved'"
            " AND current_date BETWEEN r.date_from AND r.date_to ORDER BY 1", [org_id])).fetchall()
        expired = expiring = None
        if "hr.documents.read" in perms:
            docs = await (await conn.execute(
                "SELECT count(*) FILTER (WHERE d.valid_until < current_date) AS expired,"
                " count(*) FILTER (WHERE d.valid_until >= current_date) AS expiring"
                " FROM workforce.employee_documents d JOIN workforce.employees e ON e.id = d.employee_id"
                " WHERE d.organization_id = %s AND d.record_status = 'active' AND e.is_active"
                " AND d.valid_until <= current_date + workforce.warning_days(d.organization_id)", [org_id])).fetchone()
            expired, expiring = docs["expired"], docs["expiring"]
        hr = HrSection(leave_to_approve=todo["n"], absent_today=len(absent), absent_names=[r["name"] for r in absent[:8]],
                       documents_expired=expired, documents_expiring=expiring)

    return Operations(month=month, invoices=invoices, stock=stock, attendance=attendance, diary=diary, hr=hr)
