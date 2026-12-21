"""Zamestnanci, dochádzka (hodiny na stavbách), schvaľovanie a mesačná uzávierka.

O tom, kto čo vidí a smie meniť, rozhoduje databáza (RLS, stĺpcové práva a funkcie
SECURITY DEFINER). API iba overuje vstupy a prekladá chyby na HTTP kódy."""
import csv
import io
from datetime import date
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from psycopg import AsyncConnection, sql

from ..deps import user_db
from ..schemas import Page
from ..schemas_workforce import (
    Affected,
    ClosedPeriod,
    Decision,
    Employee,
    EmployeeCreate,
    EmployeeUpdate,
    EntryIds,
    EntryStatus,
    HourlyCost,
    MonthlySummary,
    MonthRef,
    SummaryRow,
    TimeEntry,
    TimeEntryCreate,
    TimeEntryUpdate,
)
from ..sqlutil import versioned_update

router = APIRouter(tags=["Zamestnanci a dochádzka"])

EMPLOYEE_COLUMNS = ("id, organization_id, user_id, first_name, last_name, personal_number, position, employment_type,"
                    " is_active, version")
EMPLOYEE_UPDATABLE = {"first_name", "last_name", "personal_number", "position", "employment_type", "user_id", "is_active"}
ENTRY_UPDATABLE = {"work_date", "hours", "work_type", "budget_code", "note"}

ENTRY_SELECT = """
SELECT t.id, t.project_id, p.project_number, p.name AS project_name, t.employee_id,
       CASE WHEN e.id IS NULL THEN NULL ELSE e.last_name || ' ' || e.first_name END AS employee_name,
       t.work_date, t.hours, t.work_type, t.budget_code, t.note, t.status, t.submitted_at, t.approved_at,
       t.rejection_reason, t.version,
       (t.status <> 'approved' AND NOT workforce.is_closed(t.organization_id, t.work_date)
        AND (core.has_project_permission(t.project_id, 'attendance.write')
             OR (workforce.is_own_employee(t.employee_id)
                 AND core.has_permission(t.organization_id, 'attendance.write.own')))) AS can_edit,
       (t.status = 'submitted' AND NOT workforce.is_own_employee(t.employee_id)
        AND core.has_project_permission(t.project_id, 'attendance.approve')) AS can_decide
FROM workforce.time_entries t
LEFT JOIN projects.projects p ON p.id = t.project_id
LEFT JOIN workforce.employees e ON e.id = t.employee_id
"""


async def _org_member(conn: AsyncConnection, org_id: UUID) -> None:
    row = await (await conn.execute("SELECT core.is_member(%s) AS ok", [org_id])).fetchone()
    if not row["ok"]:
        raise HTTPException(404, "Organizácia neexistuje alebo k nej nemáte prístup.")


async def _has(conn: AsyncConnection, org_id: UUID, code: str) -> bool:
    row = await (await conn.execute("SELECT core.has_permission(%s, %s) AS ok", [org_id, code])).fetchone()
    return bool(row["ok"])


async def _employee(conn: AsyncConnection, employee_id: UUID) -> Employee:
    row = await (await conn.execute(f"SELECT {EMPLOYEE_COLUMNS} FROM workforce.employees WHERE id = %s",
                                    [employee_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Zamestnanec neexistuje alebo k nemu nemáte prístup.")
    emp = Employee(**row)
    if await _has(conn, emp.organization_id, "employees.rates.read"):
        rate = await (await conn.execute(
            "SELECT hourly_cost FROM workforce.employee_rates(%s) WHERE employee_id = %s",
            [emp.organization_id, employee_id])).fetchone()
        emp.hourly_cost = rate["hourly_cost"] if rate else None
    return emp


async def _entry(conn: AsyncConnection, entry_id: UUID) -> TimeEntry:
    row = await (await conn.execute(ENTRY_SELECT + " WHERE t.id = %s", [entry_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Záznam dochádzky neexistuje alebo k nemu nemáte prístup.")
    return TimeEntry(**row)


# ------------------------------------------------------------ zamestnanci
@router.get("/organizations/{org_id}/employees", response_model=list[Employee], summary="Zamestnanci firmy")
async def list_employees(org_id: UUID, include_inactive: bool = False,
                         conn: AsyncConnection = Depends(user_db)) -> list[Employee]:
    await _org_member(conn, org_id)
    where = "organization_id = %s" + ("" if include_inactive else " AND is_active")
    rows = await (await conn.execute(
        f"SELECT {EMPLOYEE_COLUMNS} FROM workforce.employees WHERE {where} ORDER BY last_name, first_name",
        [org_id])).fetchall()
    items = [Employee(**r) for r in rows]
    if items and await _has(conn, org_id, "employees.rates.read"):
        rates = {r["employee_id"]: r["hourly_cost"] for r in await (await conn.execute(
            "SELECT employee_id, hourly_cost FROM workforce.employee_rates(%s)", [org_id])).fetchall()}
        for it in items:
            it.hourly_cost = rates.get(it.id)
    return items


@router.get("/organizations/{org_id}/employees/me", response_model=Employee | None,
            summary="Môj záznam zamestnanca (pre zápis vlastných hodín)")
async def my_employee(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Employee | None:
    await _org_member(conn, org_id)
    row = await (await conn.execute("SELECT workforce.my_employee_id(%s) AS id", [org_id])).fetchone()
    return await _employee(conn, row["id"]) if row["id"] else None


@router.get("/employees/{employee_id}", response_model=Employee, summary="Detail zamestnanca")
async def get_employee(employee_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Employee:
    return await _employee(conn, employee_id)


@router.post("/organizations/{org_id}/employees", response_model=Employee, status_code=201, summary="Pridať zamestnanca")
async def create_employee(org_id: UUID, body: EmployeeCreate, conn: AsyncConnection = Depends(user_db)) -> Employee:
    await _org_member(conn, org_id)
    if not await _has(conn, org_id, "employees.manage"):
        raise HTTPException(403, "Na správu zamestnancov nemáte oprávnenie.")
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO workforce.employees (id, organization_id, user_id, first_name, last_name, personal_number, position,"
        " employment_type) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, org_id, body.user_id, body.first_name, body.last_name, body.personal_number, body.position,
         body.employment_type.value])
    return await _employee(conn, new_id)


@router.patch("/employees/{employee_id}", response_model=Employee, summary="Upraviť alebo deaktivovať zamestnanca")
async def update_employee(employee_id: UUID, body: EmployeeUpdate, conn: AsyncConnection = Depends(user_db)) -> Employee:
    await _employee(conn, employee_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("first_name", "last_name", "employment_type", "is_active"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Povinné údaje zamestnanca nemôžu byť prázdne.")
    if "employment_type" in changes:
        changes["employment_type"] = changes["employment_type"].value
    await versioned_update(conn, ("workforce", "employees"), employee_id, body.version, changes, EMPLOYEE_UPDATABLE)
    return await _employee(conn, employee_id)


@router.put("/employees/{employee_id}/hourly-cost", response_model=Employee, summary="Nastaviť internú hodinovú sadzbu")
async def set_hourly_cost(employee_id: UUID, body: HourlyCost, conn: AsyncConnection = Depends(user_db)) -> Employee:
    await conn.execute("SELECT workforce.set_hourly_cost(%s, %s)", [employee_id, body.hourly_cost])
    return await _employee(conn, employee_id)


# ------------------------------------------------------------ dochádzka
@router.get("/organizations/{org_id}/time-entries", response_model=Page[TimeEntry], summary="Záznamy dochádzky")
async def list_entries(org_id: UUID, conn: AsyncConnection = Depends(user_db),
                       project_id: UUID | None = None, employee_id: UUID | None = None,
                       status: EntryStatus | None = None, date_from: date | None = None, date_to: date | None = None,
                       mine: bool = False,
                       limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)) -> Page[TimeEntry]:
    await _org_member(conn, org_id)
    where = [sql.SQL("t.organization_id = %s")]
    params: list = [org_id]
    for col, val in (("t.project_id", project_id), ("t.employee_id", employee_id),
                     ("t.status", status.value if status else None)):
        if val is not None:
            where.append(sql.SQL(col + " = %s"))
            params.append(val)
    if date_from:
        where.append(sql.SQL("t.work_date >= %s"))
        params.append(date_from)
    if date_to:
        where.append(sql.SQL("t.work_date <= %s"))
        params.append(date_to)
    if mine:
        where.append(sql.SQL("workforce.is_own_employee(t.employee_id)"))
    query = sql.SQL(ENTRY_SELECT + " WHERE {} ORDER BY t.work_date DESC, employee_name, t.created_at LIMIT %s OFFSET %s"
                    ).format(sql.SQL(" AND ").join(where))
    rows = await (await conn.execute(query, [*params, limit, offset])).fetchall()
    return Page[TimeEntry](items=[TimeEntry(**r) for r in rows], limit=limit, offset=offset)


@router.post("/projects/{project_id}/time-entries", response_model=TimeEntry, status_code=201, summary="Zapísať hodiny")
async def create_entry(project_id: UUID, body: TimeEntryCreate, conn: AsyncConnection = Depends(user_db)) -> TimeEntry:
    proj = await (await conn.execute(
        "SELECT organization_id, status FROM projects.projects WHERE id = %s AND record_status = 'active'",
        [project_id])).fetchone()
    if proj is None:
        raise HTTPException(404, "Stavba neexistuje alebo k nej nemáte prístup.")
    if proj["status"] == "archived":
        raise HTTPException(409, "Na archivovanú stavbu nie je možné zapisovať hodiny.")
    new_id = uuid4()
    # Oprávnenie (tím na stavbe alebo vlastné hodiny) overí RLS politika pri INSERT.
    await conn.execute(
        "INSERT INTO workforce.time_entries (id, organization_id, project_id, employee_id, work_date, hours, work_type,"
        " budget_code, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, proj["organization_id"], project_id, body.employee_id, body.work_date, body.hours, body.work_type.value,
         body.budget_code, body.note])
    return await _entry(conn, new_id)


@router.patch("/time-entries/{entry_id}", response_model=TimeEntry, summary="Upraviť záznam dochádzky")
async def update_entry(entry_id: UUID, body: TimeEntryUpdate, conn: AsyncConnection = Depends(user_db)) -> TimeEntry:
    await _entry(conn, entry_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("work_date", "hours", "work_type"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Dátum, hodiny a druh práce sú povinné.")
    if "work_type" in changes:
        changes["work_type"] = changes["work_type"].value
    await versioned_update(conn, ("workforce", "time_entries"), entry_id, body.version, changes, ENTRY_UPDATABLE)
    return await _entry(conn, entry_id)


@router.delete("/time-entries/{entry_id}", status_code=204, summary="Zmazať neschválený záznam")
async def delete_entry(entry_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _entry(conn, entry_id)
    cur = await conn.execute("DELETE FROM workforce.time_entries WHERE id = %s", [entry_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Tento záznam nemáte oprávnenie zmazať.")
    return Response(status_code=204)


@router.post("/time-entries/submit", response_model=Affected, summary="Odoslať hodiny na schválenie")
async def submit_entries(body: EntryIds, conn: AsyncConnection = Depends(user_db)) -> Affected:
    await _all_visible(conn, body.ids)
    row = await (await conn.execute("SELECT workforce.submit_entries(%s) AS n", [body.ids])).fetchone()
    return Affected(affected=row["n"])


@router.post("/time-entries/decide", response_model=Affected, summary="Schváliť alebo zamietnuť odoslané hodiny")
async def decide_entries(body: Decision, conn: AsyncConnection = Depends(user_db)) -> Affected:
    await _all_visible(conn, body.ids)
    row = await (await conn.execute("SELECT workforce.decide_entries(%s, %s, %s) AS n",
                                    [body.ids, body.approve, body.reason])).fetchone()
    return Affected(affected=row["n"])


@router.post("/time-entries/{entry_id}/reopen", response_model=TimeEntry, summary="Vrátiť schválené hodiny na opravu")
async def reopen_entry(entry_id: UUID, conn: AsyncConnection = Depends(user_db)) -> TimeEntry:
    await _entry(conn, entry_id)
    await conn.execute("SELECT workforce.reopen_entry(%s)", [entry_id])
    return await _entry(conn, entry_id)


async def _all_visible(conn: AsyncConnection, ids: list[UUID]) -> None:
    unique = list(dict.fromkeys(ids))
    row = await (await conn.execute("SELECT count(*) AS n FROM workforce.time_entries WHERE id = ANY(%s)", [unique])).fetchone()
    if row["n"] != len(unique):
        raise HTTPException(404, "Niektoré záznamy neexistujú alebo k nim nemáte prístup.")


# ------------------------------------------------------------ mesačný prehľad a uzávierka
async def _summary(conn: AsyncConnection, org_id: UUID, ref: MonthRef) -> MonthlySummary:
    first = ref.first_day()
    rows = await (await conn.execute("SELECT * FROM workforce.monthly_summary(%s, %s)", [org_id, first])).fetchall()
    closed = await (await conn.execute("SELECT workforce.is_closed(%s, %s) AS c", [org_id, first])).fetchone()
    return MonthlySummary(month=ref.month, closed=closed["c"], rows=[SummaryRow(**r) for r in rows])


@router.get("/organizations/{org_id}/attendance/summary", response_model=MonthlySummary,
            summary="Mesačný prehľad hodín pre mzdy")
async def monthly_summary(org_id: UUID, month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
                          conn: AsyncConnection = Depends(user_db)) -> MonthlySummary:
    await _org_member(conn, org_id)
    return await _summary(conn, org_id, MonthRef(month=month))


@router.get("/organizations/{org_id}/attendance/summary.csv", summary="Export mesačného prehľadu do CSV")
async def monthly_summary_csv(org_id: UUID, month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
                              conn: AsyncConnection = Depends(user_db)) -> Response:
    await _org_member(conn, org_id)
    s = await _summary(conn, org_id, MonthRef(month=month))
    with_cost = any(r.cost_amount is not None for r in s.rows)
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    head = ["osobne_cislo", "priezvisko", "meno", "bezne", "nadcas", "nocna", "vikend", "sviatok", "cesta", "spolu",
            "neschvalene"]
    w.writerow(head + (["naklad"] if with_cost else []))
    for r in s.rows:
        vals = [_cell(r.personal_number), _cell(r.last_name), _cell(r.first_name)] + [
            _num(v) for v in (r.regular, r.overtime, r.night, r.weekend, r.holiday, r.travel, r.total_hours, r.pending_hours)]
        w.writerow(vals + ([_num(r.cost_amount)] if with_cost else []))
    body = ("\ufeff" + out.getvalue()).encode("utf-8")
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="dochadzka-{month}.csv"'})


def _cell(v: str | None) -> str:
    if v and v[0] in "=+-@\t\r":
        return "'" + v
    return v or ""


def _num(v) -> str:
    return "" if v is None else format(v, "f").replace(".", ",")


@router.get("/organizations/{org_id}/attendance/closed-periods", response_model=list[ClosedPeriod],
            summary="Uzavreté mesiace")
async def closed_periods(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[ClosedPeriod]:
    await _org_member(conn, org_id)
    rows = await (await conn.execute(
        "SELECT month, closed_at FROM workforce.closed_periods WHERE organization_id = %s ORDER BY month DESC",
        [org_id])).fetchall()
    return [ClosedPeriod(**r) for r in rows]


@router.post("/organizations/{org_id}/attendance/close", response_model=ClosedPeriod, status_code=201,
             summary="Uzavrieť mesiac dochádzky")
async def close_period(org_id: UUID, body: MonthRef, conn: AsyncConnection = Depends(user_db)) -> ClosedPeriod:
    await _org_member(conn, org_id)
    await conn.execute("SELECT workforce.close_period(%s, %s)", [org_id, body.first_day()])
    row = await (await conn.execute(
        "SELECT month, closed_at FROM workforce.closed_periods WHERE organization_id = %s AND month = %s",
        [org_id, body.first_day()])).fetchone()
    return ClosedPeriod(**row)
