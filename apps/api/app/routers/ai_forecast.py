"""AI predikcia oneskorenia a prekročenia nákladov stavby.

Model je zámerne vysvetliteľný (bod 19: odpovedať iba z dostupných údajov a uviesť zdroj):
  * termín: tempo každej rozpracovanej činnosti (percentá za deň) sa premietne do jej konca a cez závislosti
    harmonogramu do konca stavby; nezačaté činnosti po termíne začiatku sa posunú na dnešok,
  * náklady: pri kódoch rozpočtu s postupom prác (činnosti harmonogramu s rovnakým kódom) sa skutočné náklady
    premietnu na 100 % (náklad ÷ postup); inak sa berie väčšie z plánu a skutočnosti + zaviazaných objednávok.
Každá predikcia uvádza metódu, vstupy, hlavné príčiny a spoľahlivosť. Nie je to záväzný termín ani rozpočet."""
import json
import math
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import AsyncConnection
from pydantic import BaseModel

from ..deps import user_db
from ..schedule_calc import Act, Dep, compute

router = APIRouter(tags=["AI predikcie"])
Level = Literal["low", "medium", "high"]
DONE = ("done", "approved")
D2 = Decimal("0.01")


class ScheduleDriver(BaseModel):
    activity_id: UUID
    name: str
    code: str | None
    planned_end: date
    projected_end: date
    slip_days: int
    progress_pct: Decimal
    critical: bool
    reason: str


class ScheduleForecast(BaseModel):
    available: bool
    reason: str | None = None
    planned_finish: date | None = None
    baseline_finish: date | None = None
    contract_finish: date | None = None
    projected_finish: date | None = None
    delay_days: int | None = None              # oproti aktuálnemu plánu
    delay_vs_baseline_days: int | None = None
    delay_vs_contract_days: int | None = None
    spi: Decimal | None = None                  # dosiahnutý / plánovaný postup k dnešku
    progress_pct: Decimal | None = None
    planned_progress_pct: Decimal | None = None
    risk: Level | None = None
    confidence: Level | None = None
    drivers: list[ScheduleDriver] = []


class CostDriver(BaseModel):
    code: str
    name: str | None
    planned_cost: Decimal
    actual_cost: Decimal
    committed: Decimal
    progress_pct: Decimal | None
    forecast_cost: Decimal
    overrun: Decimal
    method: Literal["progress", "commitments", "plan"]


class CostForecast(BaseModel):
    available: bool
    reason: str | None = None
    currency: str | None = None
    planned_cost: Decimal | None = None
    actual_cost: Decimal | None = None
    committed: Decimal | None = None
    forecast_cost: Decimal | None = None
    overrun: Decimal | None = None
    overrun_pct: Decimal | None = None
    contract_value: Decimal | None = None
    forecast_margin: Decimal | None = None
    forecast_margin_pct: Decimal | None = None
    cpi: Decimal | None = None
    progress_coverage_pct: Decimal | None = None   # podiel plánovaných nákladov, pri ktorých poznáme postup prác
    risk: Level | None = None
    confidence: Level | None = None
    drivers: list[CostDriver] = []


class Forecast(BaseModel):
    project_id: UUID
    as_of: date
    schedule: ScheduleForecast
    cost: CostForecast
    method: list[str]
    note: str


def _level(share: float) -> Level:
    return "high" if share >= 0.6 else "medium" if share >= 0.3 else "low"


# ------------------------------------------------------------ termín
def bridge_milestones(deps: list[dict], milestones: set[UUID]) -> list[dict]:
    """Míľniky do výpočtu nevstupujú, ale nadväznosť cez ne musí zostať: A → míľnik → B sa nahradí A → B.
    Posun je súčet oboch väzieb + 1 deň, ktorý míľnik zaberá aj vo výpočte harmonogramu, aby oba výpočty dali rovnaký termín."""
    out = [dict(d) for d in deps]
    for m in milestones:
        into = [d for d in out if d["successor_id"] == m]
        outof = [d for d in out if d["predecessor_id"] == m]
        out = [d for d in out if m not in (d["predecessor_id"], d["successor_id"])] + [
            {"predecessor_id": i["predecessor_id"], "successor_id": o["successor_id"], "lag_days": i["lag_days"] + o["lag_days"] + 1}
            for i in into for o in outof]
    return out


def project_activity(a: dict, today: date) -> tuple[date, int, str]:
    """Predpokladaný začiatok a trvanie jednej činnosti podľa doterajšieho tempa (bez závislostí) a dôvod posunu."""
    dur = (a["end_date"] - a["start_date"]).days + 1
    prog = float(a["progress_pct"])
    start = a["actual_start"] or a["start_date"]
    if a["status"] in DONE or prog >= 100:
        end = a["actual_end"] or (a["end_date"] if a["end_date"] <= today else today)
        return start, max(1, (end - start).days + 1), ""
    if today < start:
        return a["start_date"], dur, ""
    if prog <= 0:
        late = (today - a["start_date"]).days
        return today, dur, f"nezačatá, mala začať pred {late} dňami" if late > 0 else "začína dnes bez zapísaného postupu"
    elapsed = (today - start).days + 1
    expected = min(100.0, elapsed / dur * 100)
    reason = f"postup {prog:.0f} % namiesto plánovaných {expected:.0f} %" if prog + 0.5 < expected else "tempo podľa plánu"
    return start, elapsed + math.ceil((100 - prog) / (prog / elapsed)), reason


def forecast_schedule(acts: list[dict], deps: list[dict], today: date, contract_end: date | None) -> ScheduleForecast:
    if not acts:
        return ScheduleForecast(available=False, reason="Stavba nemá harmonogram – predikcia termínu nie je možná.")
    plan_acts, proj_acts, info = [], [], {}
    earned = planned_to_date = 0.0
    known = due = 0
    for a in acts:
        dur = (a["end_date"] - a["start_date"]).days + 1
        plan_acts.append(Act(a["id"], a["start_date"], dur))
        prog = float(a["progress_pct"])
        p_start, p_dur, reason = project_activity(a, today)
        proj_acts.append(Act(a["id"], p_start, max(1, p_dur)))
        info[a["id"]] = (a, dur, reason)
        # postup k dnešku vážený trvaním
        should = 0.0 if today < a["start_date"] else min(1.0, ((today - a["start_date"]).days + 1) / dur)
        planned_to_date += should * dur * 100
        earned += min(prog, 100) * dur
        if should > 0:
            due += dur
            if prog > 0 or a["status"] in DONE:
                known += dur
    plan, _, plan_finish = compute(plan_acts, [Dep(d["predecessor_id"], d["successor_id"], d["lag_days"]) for d in deps])
    proj, _, proj_finish = compute(proj_acts, [Dep(d["predecessor_id"], d["successor_id"], d["lag_days"]) for d in deps])
    total = sum(dur for _, dur, _ in info.values())
    baselines = [a["baseline_end"] for a in acts if a["baseline_end"]]
    baseline_finish = max(baselines) if baselines else None
    drivers = []
    for aid, (a, _dur, reason) in info.items():
        slip = (proj[aid].early_finish - plan[aid].early_finish).days
        if slip > 0 and a["status"] not in DONE:
            drivers.append(ScheduleDriver(activity_id=aid, name=a["name"], code=a["code"], planned_end=plan[aid].early_finish,
                                          projected_end=proj[aid].early_finish, slip_days=slip, progress_pct=a["progress_pct"],
                                          critical=plan[aid].critical, reason=reason or "posun predchádzajúcich činností"))
    drivers.sort(key=lambda d: (-d.slip_days, not d.critical))
    delay = (proj_finish - plan_finish).days if proj_finish and plan_finish else None
    spi = Decimal(earned / planned_to_date).quantize(D2) if planned_to_date > 0 else None
    worst = max([delay or 0] + ([(proj_finish - contract_end).days] if contract_end and proj_finish else []))
    if due == 0:
        conf: Level = "low"
    else:
        conf = _level(known / due)
    return ScheduleForecast(
        available=True, planned_finish=plan_finish, baseline_finish=baseline_finish, contract_finish=contract_end,
        projected_finish=proj_finish, delay_days=delay,
        delay_vs_baseline_days=(proj_finish - baseline_finish).days if baseline_finish and proj_finish else None,
        delay_vs_contract_days=(proj_finish - contract_end).days if contract_end and proj_finish else None,
        spi=spi, progress_pct=Decimal(earned / total).quantize(D2) if total else None,
        planned_progress_pct=Decimal(planned_to_date / total).quantize(D2) if total else None,
        risk="high" if worst > 14 else "medium" if worst > 0 else "low", confidence=conf, drivers=drivers[:10])


# ------------------------------------------------------------ náklady
@dataclass
class CostLines:
    lines: list[CostDriver]     # všetky kódy, nielen tie s prekročením
    total: Decimal              # prognóza spolu vrátane nákladov a záväzkov bez kódu
    covered: Decimal
    earned: Decimal
    covered_actual: Decimal


def cost_lines(ind: dict, committed: dict[str, Decimal], progress: dict[str, Decimal], uncoded_committed: Decimal) -> CostLines:
    drivers: list[CostDriver] = []
    covered = Decimal(0)
    ev = Decimal(0)        # zarobená hodnota (plán × postup) pri kódoch s postupom
    ac_cov = Decimal(0)
    fc_total = Decimal(0)
    for it in ind["items"]:
        code = it["code"]
        planned, actual = Decimal(it["planned_cost"]), Decimal(it["actual_cost"])
        comm = committed.get(code, Decimal(0))
        prog = progress.get(code)
        if prog is not None and prog > 0 and actual > 0 and it["in_budget"]:
            fc = max(actual / (prog / 100), actual + comm).quantize(D2, ROUND_HALF_UP)
            method = "progress"
            covered += planned
            ev += planned * prog / 100
            ac_cov += actual
        elif actual + comm > planned:
            fc, method = (actual + comm).quantize(D2), "commitments"
        else:
            fc, method = planned, "plan"
        if prog is not None and it["in_budget"] and not (prog > 0 and actual > 0):
            covered += planned if prog > 0 else 0
        fc_total += fc
        drivers.append(CostDriver(code=code, name=it["name"], planned_cost=planned, actual_cost=actual, committed=comm, progress_pct=prog,
                                  forecast_cost=fc, overrun=(fc - planned).quantize(D2), method=method))
    # náklady a záväzky bez kódu rozpočtu idú do prognózy celou sumou
    uncoded_actual = Decimal(ind["unbudgeted_cost"] or 0) - sum((d.actual_cost for d in drivers if d.planned_cost == 0), Decimal(0))
    fc_total += max(uncoded_actual, Decimal(0)) + uncoded_committed
    return CostLines(drivers, fc_total, covered, ev, ac_cov)


def forecast_cost(ind: dict, committed: dict[str, Decimal], progress: dict[str, Decimal], uncoded_committed: Decimal) -> CostForecast:
    if ind.get("approved_budget_id") is None:
        return CostForecast(available=False, reason="Stavba nemá schválený rozpočet – predikcia nákladov nie je možná.",
                            currency=ind.get("currency"), actual_cost=ind.get("actual_cost"))
    planned_total = Decimal(ind["planned_cost"] or 0)
    cl = cost_lines(ind, committed, progress, uncoded_committed)
    drivers, fc_total, covered, ev, ac_cov = cl.lines, cl.total, cl.covered, cl.earned, cl.covered_actual
    overrun = (fc_total - planned_total).quantize(D2)
    contract = ind.get("contract_value")
    margin = (Decimal(contract) - fc_total).quantize(D2) if contract is not None else None
    pct = (overrun / planned_total * 100).quantize(Decimal("0.1")) if planned_total > 0 else None
    coverage = float(covered / planned_total) if planned_total > 0 else 0.0
    drivers = sorted([d for d in drivers if d.overrun > 0], key=lambda d: -d.overrun)
    risk: Level = "high" if (margin is not None and margin < 0) or (pct is not None and pct > 10) else \
        "medium" if overrun > 0 else "low"
    return CostForecast(
        available=True, currency=ind["currency"], planned_cost=planned_total, actual_cost=Decimal(ind["actual_cost"]),
        committed=sum(committed.values(), Decimal(0)) + uncoded_committed, forecast_cost=fc_total.quantize(D2), overrun=overrun,
        overrun_pct=pct, contract_value=contract, forecast_margin=margin,
        forecast_margin_pct=(margin / Decimal(contract) * 100).quantize(Decimal("0.1")) if margin is not None and Decimal(contract) > 0
        else None,
        cpi=(ev / ac_cov).quantize(D2) if ac_cov > 0 else None, progress_coverage_pct=Decimal(coverage * 100).quantize(Decimal("0.1")),
        risk=risk, confidence=_level(coverage), drivers=drivers[:10])


# ------------------------------------------------------------ načítanie (spoločné so simuláciou „Čo ak?“)
async def load_activities(conn: AsyncConnection, project_id: UUID) -> tuple[list[dict], list[dict]]:
    rows = await (await conn.execute(
        "SELECT id, code, name, start_date, end_date, progress_pct, status::text AS status, budget_code, baseline_end, actual_start,"
        " actual_end, is_milestone FROM schedule.activities WHERE project_id = %s ORDER BY start_date, name", [project_id])).fetchall()
    deps = await (await conn.execute("SELECT predecessor_id, successor_id, lag_days FROM schedule.dependencies WHERE project_id = %s",
                                     [project_id])).fetchall()
    return [r for r in rows if not r["is_milestone"]], bridge_milestones(deps, {r["id"] for r in rows if r["is_milestone"]})


async def load_committed(conn: AsyncConnection, project_id: UUID) -> tuple[dict[str, Decimal], Decimal]:
    """Zvyšok objednávok, ktorý ešte nie je vyfakturovaný, rozdelený na kódy podľa podielu riadkov."""
    committed: dict[str, Decimal] = {}
    uncoded = Decimal(0)
    rows = await (await conn.execute("""
        SELECT l.budget_code, l.net_amount, o.total_net,
               greatest(o.total_net - coalesce((SELECT sum(i.total_net) FROM finance.invoices i
                        WHERE i.purchase_order_id = o.id AND i.status = 'approved'), 0), 0) AS remaining
        FROM procurement.purchase_order_lines l JOIN procurement.purchase_orders o ON o.id = l.order_id
        WHERE o.project_id = %s AND o.status::text IN ('approved', 'partially_received', 'received') AND o.total_net > 0""",
        [project_id])).fetchall()
    for r in rows:
        share = (r["remaining"] * r["net_amount"] / r["total_net"]).quantize(D2)
        if r["budget_code"]:
            committed[r["budget_code"]] = committed.get(r["budget_code"], Decimal(0)) + share
        else:
            uncoded += share
    return committed, uncoded


def code_progress(acts: list[dict]) -> dict[str, Decimal]:
    """Postup prác podľa kódu rozpočtu z harmonogramu (vážený trvaním)."""
    agg: dict[str, list[float]] = {}
    for a in acts:
        if a["budget_code"]:
            dur = (a["end_date"] - a["start_date"]).days + 1
            prog = 100.0 if a["status"] in DONE else float(a["progress_pct"])
            agg.setdefault(a["budget_code"], [0.0, 0.0])
            agg[a["budget_code"]][0] += prog * dur
            agg[a["budget_code"]][1] += dur
    return {k: Decimal(v[0] / v[1]).quantize(D2) for k, v in agg.items() if v[1] > 0}


# ------------------------------------------------------------ endpoint
@router.get("/projects/{project_id}/ai-forecast", response_model=Forecast, summary="AI predikcia oneskorenia a prekročenia nákladov")
async def forecast(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Forecast:
    p = await (await conn.execute(
        "SELECT coalesce((SELECT d.revised_end FROM changes.revised_deadline(p.id) d), p.end_date) AS end_date,"
        " core.has_project_permission(p.id, 'schedule.read') OR core.has_project_permission(p.id, 'schedule.manage')"
        " AS sched, core.has_project_permission(p.id, 'controlling.read') AS ctrl,"
        " core.has_project_permission(p.id, 'purchase.read') AS purch FROM projects.projects p WHERE p.id = %s",
        [project_id])).fetchone()
    if p is None:
        raise HTTPException(404, "Stavba neexistuje alebo k nej nemáte prístup.")
    if not p["sched"] and not p["ctrl"]:
        raise HTTPException(403, "Na predikciu potrebujete prístup k harmonogramu alebo k ekonomike stavby.")
    today = date.today()
    acts = []
    if p["sched"]:
        acts, deps = await load_activities(conn, project_id)
        sched = forecast_schedule(acts, deps, today, p["end_date"])
    else:
        sched = ScheduleForecast(available=False, reason="Harmonogram tejto stavby nemáte oprávnenie vidieť.")

    if p["ctrl"]:
        row = await (await conn.execute("SELECT controlling.project_indicators(%s)::text AS j", [project_id])).fetchone()
        ind = json.loads(row["j"], parse_float=Decimal)
        committed: dict[str, Decimal] = {}
        uncoded = Decimal(0)
        if p["purch"]:
            committed, uncoded = await load_committed(conn, project_id)
        cost = forecast_cost(ind, committed, code_progress(acts), uncoded)
    else:
        cost = CostForecast(available=False, reason="Ekonomiku tejto stavby nemáte oprávnenie vidieť.")

    return Forecast(
        project_id=project_id, as_of=today, schedule=sched, cost=cost,
        method=[
            "Termín: tempo rozpracovaných činností (percentá za deň) sa premietne do ich konca a cez závislosti do konca stavby; "
            "nezačaté činnosti po plánovanom začiatku sa posunú na dnešok.",
            "Náklady: pri kódoch rozpočtu s postupom prác v harmonograme sa skutočné náklady premietnu na 100 % (náklad ÷ postup); "
            "inak väčšie z plánu a skutočnosti + nevyfakturovaných objednávok. Náklady bez kódu idú do prognózy celou sumou.",
        ],
        note="Predikcia vychádza iba z údajov v aplikácii (harmonogram, rozpočet, náklady, objednávky). Je to odhad na riadenie "
             "rizík, nie záväzný termín ani rozpočet. Presnosť rastie so zapisovaním postupu prác a nákladov s kódom rozpočtu.")
