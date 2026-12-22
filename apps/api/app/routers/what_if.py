"""Simulácia „Čo ak?“: posun termínu, počet ľudí a cena materiálu → vplyv na dokončenie, zisk a hotovosť stavby.

Iba číta a počíta. Harmonogram, rozpočet, náklady ani faktúry sa nemenia a scenár sa neukladá (dá sa zdieľať odkazom)."""
import json
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import AsyncConnection
from pydantic import BaseModel

from ..deps import user_db
from ..schedule_calc import Dep
from ..what_if_calc import (
    TYPES,
    ZERO,
    CashInputs,
    CashResult,
    CostLine,
    Levers,
    Span,
    Task,
    base_spans,
    month_ends,
    scenario_line,
    scenario_spans,
    simulate_cash,
    work_days,
)
from .ai_forecast import DONE, code_progress, cost_lines, load_activities, load_committed, project_activity

router = APIRouter(tags=["Čo ak?"])
D2 = Decimal("0.01")
DEFAULT_TERM = 30


class ActivityOption(BaseModel):
    id: UUID
    name: str
    code: str | None
    start: date
    finish: date
    running: bool


class MovedActivity(BaseModel):
    id: UUID
    name: str
    base_finish: date
    scenario_finish: date
    days: int


class FinishState(BaseModel):
    finish: date
    days_after_deadline: int | None


class FinishImpact(BaseModel):
    available: bool
    reason: str | None = None
    deadline: date | None = None
    base: FinishState | None = None
    scenario: FinishState | None = None
    delta_days: int | None = None
    moved: list[MovedActivity] = []
    activities: list[ActivityOption] = []


class ProfitState(BaseModel):
    cost: Decimal
    penalty: Decimal
    profit: Decimal | None
    profit_pct: Decimal | None


class ProfitImpact(BaseModel):
    available: bool
    reason: str | None = None
    contract_value: Decimal | None = None
    base: ProfitState | None = None
    scenario: ProfitState | None = None
    delta: Decimal | None = None
    # z čoho sa skladá zmena nákladov
    material: Decimal | None = None
    labor: Decimal | None = None
    overhead: Decimal | None = None
    penalty: Decimal | None = None
    material_open: Decimal | None = None        # materiál, ktorého cena sa ešte môže zmeniť


class CashState(BaseModel):
    low: Decimal
    low_date: date
    end: Decimal


class CashMonth(BaseModel):
    month: date
    base: Decimal
    scenario: Decimal


class CashImpact(BaseModel):
    available: bool
    reason: str | None = None
    balance: Decimal | None = None
    base: CashState | None = None
    scenario: CashState | None = None
    delta_low: Decimal | None = None
    months: list[CashMonth] = []


class WhatIf(BaseModel):
    project_id: UUID
    as_of: date
    currency: str
    people_now: int | None              # priemerný počet ľudí na stavbe za deň z dochádzky (posledné 4 týždne)
    supplier_days: int
    customer_days: int
    finish: FinishImpact
    profit: ProfitImpact
    cash: CashImpact
    warnings: list[str]


def _m(v: Decimal) -> Decimal:
    return v.quantize(D2, ROUND_HALF_UP)


@router.get("/projects/{project_id}/what-if", response_model=WhatIf, summary="Simulácia „Čo ak?“ (nič nemení)")
async def what_if(project_id: UUID, conn: AsyncConnection = Depends(user_db),
                  shift_days: int = Query(0, ge=-180, le=365), shift_activity: UUID | None = None,
                  people_from: int | None = Query(None, ge=1, le=1000), people_to: int | None = Query(None, ge=1, le=1000),
                  efficiency: int = Query(100, ge=10, le=100),
                  material_pct: Decimal = Query(Decimal(0), ge=-50, le=100),
                  overhead_day: Decimal = Query(Decimal(0), ge=0, le=1_000_000),
                  penalty_day: Decimal = Query(Decimal(0), ge=0, le=1_000_000),
                  supplier_days: int | None = Query(None, ge=0, le=180),
                  customer_days: int | None = Query(None, ge=0, le=180)) -> WhatIf:
    p = await (await conn.execute(
        "SELECT p.currency, coalesce((SELECT d.revised_end FROM changes.revised_deadline(p.id) d), p.end_date) AS deadline,"
        " core.has_project_permission(p.id, 'schedule.read') OR core.has_project_permission(p.id, 'schedule.manage') AS sched,"
        " core.has_project_permission(p.id, 'controlling.read') AS ctrl, core.has_project_permission(p.id, 'purchase.read') AS purch,"
        " core.has_project_permission(p.id, 'cost.read') AS cost, core.has_project_permission(p.id, 'invoice.read') AS inv,"
        " core.has_project_permission(p.id, 'attendance.read') AS att FROM projects.projects p WHERE p.id = %s", [project_id])).fetchone()
    if p is None:
        raise HTTPException(404, "Stavba neexistuje alebo k nej nemáte prístup.")
    if not p["sched"]:
        raise HTTPException(403, "Na simuláciu potrebujete prístup k harmonogramu stavby.")
    today = date.today()
    people_now = await _people_now(conn, project_id, today) if p["att"] else None
    if people_to is not None and people_from is None:
        people_from = people_now
        if people_from is None:
            raise HTTPException(422, "Zadajte, koľko ľudí na stavbe pracuje teraz.")
    lv = Levers(shift_days, shift_activity, people_from, people_to, efficiency, material_pct)
    warnings: list[str] = []

    # ---- termín
    acts, dep_rows = await load_activities(conn, project_id)
    tasks = []
    for a in acts:
        start, dur, _ = project_activity(a, today)
        done = a["status"] in DONE or a["progress_pct"] >= 100
        state = "done" if done else "running" if a["progress_pct"] > 0 and start <= today else "open"
        tasks.append(Task(a["id"], a["name"], a["code"], a["budget_code"], start, max(1, dur), state))
    if shift_activity and not any(t.id == shift_activity and t.state != "done" for t in tasks):
        raise HTTPException(422, "Vybraná činnosť nie je v harmonograme alebo je už dokončená.")
    ids = {t.id for t in tasks}
    deps = [Dep(d["predecessor_id"], d["successor_id"], d["lag_days"]) for d in dep_rows
            if d["predecessor_id"] in ids and d["successor_id"] in ids]
    base = base_spans(tasks, deps)
    scen = scenario_spans(tasks, deps, base, lv, today)
    finish, fin_b, fin_s = _finish(tasks, base, scen, p["deadline"])
    if finish.available and len(tasks) > 1 and not deps:
        warnings.append("Harmonogram nemá nadväznosti medzi činnosťami. Zmena jednej činnosti preto neposunie ostatné.")

    # ---- zisk
    terms = await _terms(conn, project_id) if p["inv"] else {}
    sup = supplier_days if supplier_days is not None else terms.get("received", DEFAULT_TERM)
    cust = customer_days if customer_days is not None else terms.get("issued", DEFAULT_TERM)
    ind = None
    if p["ctrl"]:
        row = await (await conn.execute("SELECT controlling.project_indicators(%s)::text AS j", [project_id])).fetchone()
        ind = json.loads(row["j"], parse_float=Decimal)
    if ind is None:
        profit = ProfitImpact(available=False, reason="Ekonomiku tejto stavby nemáte oprávnenie vidieť.")
    elif ind["approved_budget_id"] is None:
        profit = ProfitImpact(available=False, reason="Stavba nemá schválený rozpočet, preto sa zisk nedá počítať.")
    elif fin_b is None:
        profit = ProfitImpact(available=False, reason="Stavba nemá harmonogram, preto sa zisk nedá počítať.")
    else:
        committed, uncoded = await load_committed(conn, project_id) if p["purch"] else ({}, ZERO)
        lines, cost_total = await _remaining(conn, ind, committed, uncoded, acts)
        contract = ind["revised_contract_value"]
        scen_types, material, labor, material_open = [], ZERO, ZERO, ZERO
        for ln in lines:
            types, dm, dl = scenario_line(ln, lv)
            scen_types.append((ln, types))
            material += dm
            labor += dl
            material_open += max(ln.by_type().get("material", ZERO) - ln.ordered, ZERO)
        overhead = overhead_day * (fin_s - fin_b).days
        pen_b, pen_s = (penalty_day * max(0, (f - p["deadline"]).days) if p["deadline"] else ZERO for f in (fin_b, fin_s))
        cost_s = cost_total + _m(material) + _m(labor) + overhead
        pb, ps = _profit(cost_total, pen_b, contract), _profit(cost_s, pen_s, contract)
        profit = ProfitImpact(
            available=True, contract_value=contract, base=pb, scenario=ps, delta=-(cost_s + pen_s - cost_total - pen_b),
            material=_m(material), labor=_m(labor), overhead=_m(overhead), penalty=_m(pen_s - pen_b), material_open=_m(material_open))
        if contract is None:
            warnings.append("Cena diela nie je zadaná. Zobrazuje sa iba zmena zisku, nie jeho výška.")
        if penalty_day and p["deadline"] is None:
            warnings.append("Stavba nemá zmluvný termín, pokuta za omeškanie sa preto nepočíta.")
        if material_pct and material_open <= 0:
            warnings.append("V rozpočte nezostáva materiál, ktorého cena by sa ešte mohla zmeniť.")

    # ---- hotovosť
    if not profit.available:
        cash = CashImpact(available=False, reason=profit.reason)
    elif not (p["inv"] and p["cost"]):
        cash = CashImpact(available=False, reason="Faktúry a náklady tejto stavby nemáte oprávnenie vidieť.")
    elif contract is None:
        cash = CashImpact(available=False, reason="Cena diela nie je zadaná, preto sa budúce príjmy nedajú odhadnúť.")
    else:
        ci = await _cash_inputs(conn, project_id, contract, cust, sup)
        r_b = simulate_cash(ci, [(ln, ln.by_type()) for ln in lines], work_days(tasks, base, today, fin_b), today, fin_b,
                            [(max(fin_b, today), -pen_b)])
        r_s = simulate_cash(ci, scen_types, work_days(tasks, scen, today, fin_s), today, fin_s,
                            [(max(fin_s, today), -pen_s), *_overhead_flows(fin_b, fin_s, overhead_day, today)])
        cash = _cash(ci, r_b, r_s, today)

    return WhatIf(project_id=project_id, as_of=today, currency=p["currency"], people_now=people_now, supplier_days=sup, customer_days=cust,
                  finish=finish, profit=profit, cash=cash, warnings=warnings)


def _finish(tasks: list[Task], base: dict[UUID, Span], scen: dict[UUID, Span],
            deadline: date | None) -> tuple[FinishImpact, date | None, date | None]:
    if not tasks:
        return FinishImpact(available=False, reason="Stavba nemá harmonogram, termín sa nedá simulovať."), None, None
    fb, fs = max(s.finish for s in base.values()), max(s.finish for s in scen.values())
    moved = [MovedActivity(id=t.id, name=t.name, base_finish=base[t.id].finish, scenario_finish=scen[t.id].finish,
                           days=(scen[t.id].finish - base[t.id].finish).days) for t in tasks if base[t.id].finish != scen[t.id].finish]
    moved.sort(key=lambda m: (-abs(m.days), m.base_finish))

    def state(f: date) -> FinishState:
        return FinishState(finish=f, days_after_deadline=(f - deadline).days if deadline else None)
    return FinishImpact(
        available=True, deadline=deadline, base=state(fb), scenario=state(fs), delta_days=(fs - fb).days, moved=moved[:10],
        activities=[ActivityOption(id=t.id, name=t.name, code=t.code, start=base[t.id].start, finish=base[t.id].finish,
                                   running=t.state == "running") for t in tasks if t.state != "done"]), fb, fs


def _profit(cost: Decimal, penalty: Decimal, contract: Decimal | None) -> ProfitState:
    value = contract - cost - penalty if contract is not None else None
    return ProfitState(cost=_m(cost), penalty=_m(penalty), profit=_m(value) if value is not None else None,
                       profit_pct=(value / contract * 100).quantize(Decimal("0.1"), ROUND_HALF_UP) if contract else None)


def _overhead_flows(fin_b: date, fin_s: date, per_day: Decimal, today: date) -> list[tuple[date, Decimal]]:
    sign = -1 if fin_s > fin_b else 1
    first = min(fin_b, fin_s)
    return [(max(first + timedelta(days=i + 1), today), sign * per_day) for i in range(abs((fin_s - fin_b).days))] if per_day else []


def _cash(ci: CashInputs, b: CashResult, s: CashResult, today: date) -> CashImpact:
    def state(r: CashResult) -> CashState:
        return CashState(low=_m(r.low), low_date=r.low_date, end=_m(r.end))
    def month(e: date) -> CashMonth:
        return CashMonth(month=e.replace(day=1), base=_m(b.balance_at(ci.balance, e)), scenario=_m(s.balance_at(ci.balance, e)))
    last = max([today, *b.flows, *s.flows])
    return CashImpact(available=True, balance=_m(ci.balance), base=state(b), scenario=state(s), delta_low=_m(s.low) - _m(b.low),
                      months=[month(e) for e in month_ends(today, last)])


async def _people_now(conn: AsyncConnection, project_id: UUID, today: date) -> int | None:
    row = await (await conn.execute(
        "SELECT round(avg(n))::int AS n FROM (SELECT count(DISTINCT employee_id) AS n FROM workforce.time_entries"
        " WHERE project_id = %s AND work_date > %s AND work_date <= %s AND status <> 'rejected' GROUP BY work_date) d",
        [project_id, today - timedelta(days=28), today])).fetchone()
    return row["n"]


async def _terms(conn: AsyncConnection, project_id: UUID) -> dict[str, int]:
    """Obvyklá splatnosť faktúr stavby v dňoch, zvlášť prijaté a vydané."""
    rows = await (await conn.execute(
        "SELECT direction::text AS d, least(round(avg(due_date - issue_date)), 180)::int AS n FROM finance.invoices"
        " WHERE project_id = %s AND status = 'approved' GROUP BY direction", [project_id])).fetchall()
    return {r["d"]: r["n"] for r in rows}


async def _remaining(conn: AsyncConnection, ind: dict, committed: dict[str, Decimal], uncoded: Decimal,
                     acts: list[dict]) -> tuple[list[CostLine], Decimal]:
    """Zvyšné náklady po kódoch a prognóza spolu. Plán obsahuje aj schválené zmenové listy (rovnako ako Ekonomika stavby)."""
    changed = ZERO
    items = []
    for it in ind["items"]:
        ch = Decimal(it["change_cost"])
        changed += ch
        items.append({**it, "planned_cost": it["revised_planned_cost"], "in_budget": it["in_budget"] or ch > 0})
    cl = cost_lines({**ind, "items": items}, committed, code_progress(acts), uncoded)
    rows = await (await conn.execute(
        "SELECT code, cost_type::text AS t, sum(total_cost) AS s FROM budgets.budget_items WHERE budget_id = %s GROUP BY code, cost_type",
        [ind["approved_budget_id"]])).fetchall()
    by_code: dict[str, dict[str, Decimal]] = {}
    for r in rows:
        by_code.setdefault(r["code"], {})[r["t"]] = r["s"]
    overall = _shares({t: Decimal(ind["by_cost_type"][t]["planned_cost"]) for t in TYPES})
    lines = []
    for d in cl.lines:
        rest = d.forecast_cost - d.actual_cost
        if rest > 0:
            lines.append(CostLine(d.code, rest, min(d.committed, rest), _shares(by_code.get(d.code, {})) or overall))
    changes_uncoded = Decimal(ind["changes"]["approved_cost"]) - changed
    if uncoded > 0:
        lines.append(CostLine(None, uncoded, uncoded, {}))
    if changes_uncoded > 0:
        lines.append(CostLine(None, changes_uncoded, ZERO, overall))
    return lines, cl.total + max(changes_uncoded, ZERO)


def _shares(sums: dict[str, Decimal]) -> dict[str, Decimal]:
    total = sum(sums.values(), ZERO)
    return {t: v / total for t, v in sums.items() if v > 0} if total > 0 else {}


async def _cash_inputs(conn: AsyncConnection, project_id: UUID, contract: Decimal, customer_days: int, supplier_days: int) -> CashInputs:
    row = await (await conn.execute("""
        SELECT coalesce((SELECT sum(CASE WHEN direction = 'issued' THEN paid_amount ELSE -paid_amount END) FROM finance.invoices
                         WHERE project_id = %(p)s AND status = 'approved'), 0)
             - coalesce((SELECT sum(amount) FROM controlling.cost_entries
                         WHERE project_id = %(p)s AND record_status = 'active' AND invoice_id IS NULL), 0) AS balance,
               coalesce((SELECT sum(total_net) FROM finance.invoices
                         WHERE project_id = %(p)s AND status = 'approved' AND direction = 'issued'), 0) AS issued""",
        {"p": project_id})).fetchone()
    open_rows = await (await conn.execute(
        "SELECT due_date, CASE WHEN direction = 'issued' THEN total_gross - paid_amount ELSE paid_amount - total_gross END AS amount"
        " FROM finance.invoices WHERE project_id = %s AND status = 'approved' AND total_gross > paid_amount", [project_id])).fetchall()
    return CashInputs(row["balance"], [(r["due_date"], r["amount"]) for r in open_rows], max(contract - row["issued"], ZERO),
                      customer_days, supplier_days)
