"""Jedno hľadanie v celej aplikácii: stavby, faktúry a ľudia.

Dotazy bežia s právami prihláseného používateľa (RLS), takže nájde iba to, čo by videl aj v zoznamoch. Na veľkosti písmen,
dĺžňoch, mäkčeňoch a poradí slov nezáleží."""

from uuid import UUID

from fastapi import APIRouter, Query
from psycopg import AsyncConnection
from pydantic import BaseModel

from ..deps import USER_DB
from .dashboard_ops import _any, _perms

router = APIRouter(tags=["Hľadanie"])
LIMIT = 6
WORDS = 6  # viac slov hľadanie už nespresní


class Hit(BaseModel):
    id: str
    title: str
    detail: str | None = None
    link: str
    status: str | None = None


class HitGroup(BaseModel):
    key: str
    label: str
    count: int
    items: list[Hit]


class SearchResult(BaseModel):
    groups: list[HitGroup]


def _plain(expr: str) -> str:
    return f"translate(lower({expr}), 'áäčďéěíĺľňóôöŕřšťúůüýž', 'aacdeeillnooorrstuuuyz')"


# Každý dotaz vráti stĺpce Hit, text na prehľadanie (hay) a poradie (ord).
PROJECTS = """
    SELECT p.id::text, p.name AS title, concat_ws(', ', p.project_number, p.site_address, p.client_name) AS detail,
           '/projects/' || p.id AS link, p.status::text AS status, p.name AS ord,
           concat_ws(' ', p.project_number, p.name, p.client_name, p.investor_name, p.site_address) AS hay
    FROM projects.projects p WHERE p.organization_id = %(o)s AND p.record_status = 'active'"""
INVOICES = """
    SELECT i.id::text, coalesce(i.number, 'Faktúra bez čísla') || ' ' || i.partner_name AS title,
           concat_ws(', ', CASE i.direction WHEN 'received' THEN 'prijatá' ELSE 'vydaná' END,
             replace(ltrim(to_char(i.total_gross, '999 999 999 990.00')), '.', ',') || ' ' || replace(i.currency, 'EUR', '€'),
             'splatná ' || to_char(i.due_date, 'FMDD. FMMM. YYYY'), p.name) AS detail,
           '/invoices/' || i.id AS link, NULL::text AS status, to_char(current_date - i.issue_date + 100000, 'FM0000000') AS ord,
           concat_ws(' ', i.number, i.partner_name, i.variable_symbol, p.project_number, p.name) AS hay
    FROM finance.invoices i LEFT JOIN projects.projects p ON p.id = i.project_id WHERE i.organization_id = %(o)s"""
EMPLOYEES = """
    SELECT e.id::text, e.last_name || ' ' || e.first_name AS title,
           concat_ws(', ', e.position, CASE WHEN NOT e.is_active THEN 'neaktívny' END) AS detail,
           '/employees/' || e.id AS link, NULL::text AS status, (NOT e.is_active)::text || e.last_name AS ord,
           concat_ws(' ', e.last_name, e.first_name, e.personal_number, e.position) AS hay
    FROM workforce.employees e WHERE e.organization_id = %(o)s"""
USERS = """
    SELECT ur.user_id::text AS id, coalesce(u.full_name, u.email::text) AS title, concat_ws(', ', r.name, u.email::text) AS detail,
           '/settings/users' AS link, NULL::text AS status, 'z' || coalesce(u.full_name, '') AS ord,
           concat_ws(' ', u.full_name, u.email::text) AS hay
    FROM core.user_roles ur JOIN core.roles r ON r.id = ur.role_id JOIN core.users u ON u.id = ur.user_id
    WHERE ur.organization_id = %(o)s AND ur.record_status = 'active' AND ur.status = 'active'"""
NO_EMPLOYEE = """
      AND NOT EXISTS (SELECT 1 FROM workforce.employees e WHERE e.organization_id = ur.organization_id AND e.user_id = ur.user_id)"""


@router.get("/organizations/{org_id}/search", response_model=SearchResult, summary="Hľadanie: stavby, faktúry a ľudia")
async def search(org_id: UUID, q: str = Query(min_length=2, max_length=100), conn: AsyncConnection = USER_DB) -> SearchResult:
    perms = await _perms(conn, org_id)
    people = [EMPLOYEES] if "employees.read" in perms else []
    if "users.read" in perms:
        people.append(USERS + (NO_EMPLOYEE if people else ""))  # zamestnanec s účtom sa neukáže dvakrát
    sources = [("projects", "Stavby", PROJECTS)]
    if _any(perms, "invoice.read"):
        sources.append(("invoices", "Faktúry", INVOICES))
    if people:
        sources.append(("people", "Ľudia", " UNION ALL ".join(people)))

    words = q.split()[:WORDS]
    params: dict = {"o": org_id}
    for n, w in enumerate(words):
        params[f"w{n}"] = "%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    match = " AND ".join(f"{_plain('s.hay')} LIKE {_plain(f'%(w{n})s::text')}" for n in range(len(words)))
    groups = []
    for key, label, query in sources if words else []:
        rows = await (
            await conn.execute(
                f"SELECT s.*, count(*) OVER () AS total FROM ({query}) s WHERE {match} ORDER BY s.ord LIMIT {LIMIT}", params
            )
        ).fetchall()
        if rows:
            groups.append(HitGroup(key=key, label=label, count=rows[0]["total"], items=[Hit(**r) for r in rows]))
    return SearchResult(groups=groups)
