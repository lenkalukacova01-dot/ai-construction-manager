"""Čaká na mňa: všetko, čo má prihlásený používateľ schváliť alebo dokončiť, na jednej obrazovke.

Dotazy bežia s právami používateľa (RLS) a každý sa opýta databázy na rovnakú funkciu oprávnenia, akú používa samotné schválenie."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends
from psycopg import AsyncConnection
from pydantic import BaseModel

from ..deps import user_db
from .workforce import _org_member

router = APIRouter(tags=["Čaká na mňa"])
LIMIT = 50


class Item(BaseModel):
    id: str
    title: str
    detail: str | None = None
    link: str
    amount: Decimal | None = None
    currency: str | None = None
    due: date | None = None
    since: datetime | None = None


class Group(BaseModel):
    key: str
    label: str
    count: int
    items: list[Item]


class Waiting(BaseModel):
    total: int
    groups: list[Group]


# kľúč, názov, dotaz. Každý dotaz vracia stĺpce Item a počet všetkých riadkov (total).
QUERIES: list[tuple[str, str, str]] = [
    (
        "orders",
        "Objednávky na schválenie",
        """
        SELECT o.id::text, o.title, concat_ws(' · ', s.name, p.project_number || ' ' || p.name) AS detail, '/orders/' || o.id AS link,
               o.total_net AS amount, o.currency::text, o.delivery_date AS due, o.submitted_at AS since
        FROM procurement.purchase_orders o LEFT JOIN procurement.suppliers s ON s.id = o.supplier_id LEFT JOIN projects.projects p ON
          p.id = o.project_id
        WHERE o.organization_id = %(o)s AND o.status = 'submitted' AND procurement.can_approve(o.id)""",
    ),
    (
        "invoices",
        "Faktúry na schválenie",
        """
        SELECT i.id::text, i.partner_name || coalesce(' · ' || i.number, '') AS title,
               concat_ws(' · ', CASE i.direction WHEN 'received' THEN 'prijatá' ELSE 'na vystavenie' END, p.project_number || ' ' ||
                 p.name) AS detail,
               '/invoices/' || i.id AS link, i.total_gross AS amount, i.currency::text, i.due_date AS due, i.created_at AS since
        FROM finance.invoices i LEFT JOIN projects.projects p ON p.id = i.project_id
        WHERE i.organization_id = %(o)s AND i.status = 'draft' AND i.total_gross > 0 AND core.has_project_permission(i.project_id,
          'invoice.approve')""",
    ),
    (
        "changes",
        "Zmenové listy",
        """
        SELECT m.entity_id::text AS id, 'ZL' || m.number || ' · ' || m.title AS title,
               concat_ws(' · ', m.project_number || ' ' || m.project_name, 'krok ' || m.step_position || '/' || m.steps_total || ': ' ||
                 m.step_label) AS detail,
               '/projects/' || m.project_id || '/changes/' || m.entity_id AS link, m.total_net AS amount, m.currency, NULL::date AS due,
                 m.submitted_at AS since
        FROM workflow.my_pending(%(o)s) m""",
    ),
    (
        "hours",
        "Hodiny na schválenie",
        """
        SELECT p.id::text, p.project_number || ' ' || p.name AS title,
               count(*) || ' zápisov, ' || replace(trim_scale(sum(t.hours))::text, '.', ',') || ' h' AS detail,
               '/projects/' || p.id || '/attendance' AS link, NULL::numeric AS amount, NULL::text AS currency, NULL::date AS due,
                 min(t.submitted_at) AS since
        FROM workforce.time_entries t JOIN projects.projects p ON p.id = t.project_id
        WHERE t.organization_id = %(o)s AND t.status = 'submitted' AND core.has_project_permission(p.id, 'attendance.approve') GROUP BY
          p.id""",
    ),
    (
        "leave",
        "Neprítomnosti",
        """
        SELECT r.id::text, e.first_name || ' ' || e.last_name AS title,
               workforce.leave_label(r.leave_type) || ', ' || replace(trim_scale(r.days)::text, '.', ',') || ' prac. dní' AS detail,
               '/leave' AS link, NULL::numeric AS amount, NULL::text AS currency, r.date_from AS due, r.created_at AS since
        FROM workforce.leave_requests r JOIN workforce.employees e ON e.id = r.employee_id
        WHERE r.organization_id = %(o)s AND r.status = 'pending' AND workforce.can_approve_leave(r.employee_id)""",
    ),
    (
        "transfers",
        "Preloženia na inú stavbu",
        """
        SELECT t.id::text, e.first_name || ' ' || e.last_name AS title, 'na stavbu ' || p.name AS detail, '/attendance/transfers' AS link,
               NULL::numeric AS amount, NULL::text AS currency, t.starts_on AS due, t.created_at AS since
        FROM attendance.transfer_requests t JOIN workforce.employees e ON e.id = t.employee_id JOIN projects.projects p ON p.id =
          t.to_project_id
        WHERE t.organization_id = %(o)s AND t.status = 'pending' AND core.has_project_permission(t.to_project_id, 'attendance.approve')
          AND NOT workforce.is_own_employee(t.employee_id)""",
    ),
    (
        "stock",
        "Skladové pohyby",
        """
        SELECT r.id::text, m.name AS title,
               CASE r.kind WHEN 'receive' THEN 'príjem' WHEN 'issue' THEN 'výdaj' WHEN 'transfer' THEN 'presun' WHEN 'return' THEN
                 'vrátenie'
                 WHEN 'writeoff' THEN 'odpis' WHEN 'complaint' THEN 'reklamácia' ELSE 'pohyb' END
                 || ' ' || replace(trim_scale(r.quantity)::text, '.', ',') || ' ' || m.unit AS detail,
               '/stock/approvals' AS link, NULL::numeric AS amount, NULL::text AS currency, NULL::date AS due, r.created_at AS since
        FROM stock.requests r JOIN stock.materials m ON m.id = r.material_id
        WHERE r.organization_id = %(o)s AND r.status = 'pending' AND core.has_permission(%(o)s, 'stock.approve')""",
    ),
    (
        "inventories",
        "Inventúry",
        """
        SELECT v.id::text, v.name AS title, w.name AS detail, '/stock/inventories/' || v.id AS link, NULL::numeric AS amount, NULL::text
          AS currency,
               v.deadline AS due, v.submitted_at AS since
        FROM stock.inventories v JOIN stock.warehouses w ON w.id = v.warehouse_id
        WHERE v.organization_id = %(o)s AND v.status = 'review' AND core.has_permission(%(o)s, 'stock.approve')""",
    ),
    (
        "diary",
        "Denníky na podpis",
        """
        SELECT e.id::text, 'Denník ' || to_char(e.entry_date, 'DD.MM.YYYY') AS title, p.project_number || ' ' || p.name AS detail,
               '/projects/' || p.id || '/diary' AS link, NULL::numeric AS amount, NULL::text AS currency, NULL::date AS due, e.created_at
                 AS since
        FROM diary.entries e JOIN projects.projects p ON p.id = e.project_id
        WHERE e.organization_id = %(o)s AND e.status = 'draft' AND e.entry_date < current_date AND core.has_project_permission(p.id,
          'diary.sign')""",
    ),
    (
        "tasks",
        "Moje úlohy s termínom do zajtra",
        """
        SELECT t.id::text, t.title, p.project_number || ' ' || p.name AS detail, '/projects/' || p.id || '/tasks' AS link,
               NULL::numeric AS amount, NULL::text AS currency, t.due_date AS due, t.created_at AS since
        FROM tasks.tasks t JOIN projects.projects p ON p.id = t.project_id
        WHERE t.organization_id = %(o)s AND t.assignee_id = auth.uid() AND t.status IN ('open', 'in_progress') AND t.due_date <=
          current_date + 1""",
    ),
]


@router.get("/organizations/{org_id}/waiting", response_model=Waiting, summary="Čaká na mňa: všetky schvaľovania a termíny")
async def waiting(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Waiting:
    await _org_member(conn, org_id)
    groups = []
    for key, label, query in QUERIES:
        rows = await (
            await conn.execute(
                f"SELECT q.*, count(*) OVER () AS total FROM ({query}) q ORDER BY q.due NULLS LAST, q.since NULLS LAST LIMIT {LIMIT}",
                {"o": org_id},
            )
        ).fetchall()
        if rows:
            groups.append(Group(key=key, label=label, count=rows[0]["total"], items=[Item(**r) for r in rows]))
    return Waiting(total=sum(g.count for g in groups), groups=groups)
