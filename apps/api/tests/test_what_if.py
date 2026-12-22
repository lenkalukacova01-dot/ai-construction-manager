"""Simulácia „Čo ak?“: ručne prepočítané termíny, náklady a hotovosť, celý tok cez API, oprávnenia a to, že sa nič nezmení."""
from datetime import date, timedelta
from decimal import Decimal as D
from uuid import uuid4

import psycopg
import pytest

from app.routers.ai_forecast import bridge_milestones
from app.schedule_calc import Dep
from app.what_if_calc import CashInputs, CostLine, Levers, Task, base_spans, scenario_line, scenario_spans, simulate_cash

from .conftest import TEST_DSN, Actor, unique_email
from .test_budget_controlling import add_cost, add_item, approve, make_budget
from .test_core_flows import API, invite_and_join, new_project, register
from .test_finance import add_line, approve_inv, new_invoice, pay
from .test_schedule import act, dep, find, patch
from .test_workforce import add_employee, log

T = date(2026, 12, 20)
d = date.fromisoformat


def finish(tasks, deps, **lv):
    base = base_spans(tasks, deps)
    scen = scenario_spans(tasks, deps, base, Levers(**lv), T)
    return base, scen


def test_schedule_scenarios_exact():
    a = Task(uuid4(), "Základy", None, "271", d("2026-12-11"), 20, "running")     # do 30. 12., zostáva 10 dní po dnešku
    b = Task(uuid4(), "Murivo", None, "311", d("2026-12-31"), 10, "open")         # do 9. 1.
    done = Task(uuid4(), "Výkop", None, None, d("2026-12-01"), 5, "done")
    deps = [Dep(a.id, b.id, 0)]
    base, scen = finish([a, b, done], deps)
    assert base == scen and base[b.id].finish == d("2027-01-09")

    # dvojnásobok ľudí: 10 → 5 dní (25. 12.), murivo sa pritiahne na 26. 12. a trvá 5 dní
    _, s = finish([a, b, done], deps, people_from=4, people_to=8)
    assert (s[a.id].finish, s[b.id].start, s[b.id].finish) == (d("2026-12-25"), d("2026-12-26"), d("2026-12-30"))
    assert s[done.id] == base[done.id]
    # pridaní ľudia s účinnosťou 50 %: 4 + 2 = 6 → 10 × 4/6 = 6,67 → 7 dní; mzdy 8/6
    lv = Levers(people_from=4, people_to=8, efficiency_pct=50)
    _, s = finish([a, b], deps, people_from=4, people_to=8, efficiency_pct=50)
    assert s[a.id].finish == d("2026-12-27") and s[b.id].finish == d("2027-01-03") and round(lv.labor_factor, 4) == D("1.3333")
    # polovica ľudí: dvojnásobný čas
    _, s = finish([a, b], deps, people_from=4, people_to=2)
    assert s[a.id].finish == d("2027-01-09") and s[b.id].finish == d("2027-01-29")
    # presné delenie nepridá deň navyše (10 × 3/2 = 15)
    _, s = finish([a], [], people_from=3, people_to=2)
    assert s[a.id].finish == d("2027-01-04")

    # prerušenie základov o 7 dní posunie aj murivo; posun nezačatých skôr nedovolí predchodca
    _, s = finish([a, b], deps, shift_days=7, shift_activity=a.id)
    assert s[b.id].finish == d("2027-01-16")
    _, s = finish([a, b], deps, shift_days=-5)
    assert s[b.id].finish == d("2027-01-09")
    # voľno 5 dní medzi činnosťami najprv pohltí oneskorenie; pri zrýchlení zostane zachované
    c = Task(b.id, "Murivo", None, "311", d("2027-01-05"), 10, "open")
    _, s = finish([a, c], deps, shift_days=7, shift_activity=a.id)
    assert s[c.id].start == d("2027-01-07")
    _, s = finish([a, c], deps, people_from=4, people_to=8)
    assert s[c.id].start == d("2026-12-31")
    # rozpracovaná činnosť pred dokončením predchodcu sa posúva s ním a bez zmien dáva to isté ako základ
    r = Task(uuid4(), "Omietky", None, None, d("2026-12-15"), 10, "running")
    base, s = finish([a, r], [Dep(a.id, r.id, 0)])
    assert base == s and base[r.id].finish == d("2027-01-09")
    _, s = finish([a, r], [Dep(a.id, r.id, 0)], shift_days=3, shift_activity=a.id)
    assert s[r.id].finish == d("2027-01-12")
    # nezačatá činnosť sa nedá presunúť do minulosti
    _, s = finish([c], [], shift_days=-100)
    assert s[c.id].start == T


def test_milestones_keep_links():
    a, m1, m2, b = uuid4(), uuid4(), uuid4(), uuid4()
    link = lambda p, s, lag=0: {"predecessor_id": p, "successor_id": s, "lag_days": lag}   # noqa: E731
    assert bridge_milestones([link(a, m1, 2), link(m1, m2), link(m2, b, 1)], {m1, m2}) == [link(a, b, 5)]
    assert bridge_milestones([link(a, m1)], {m1}) == []


def test_cost_line_and_cash_exact():
    ln = CostLine("271", D(1000), D(200), {"material": D("0.6"), "labor": D("0.4")})
    types, mat, lab = scenario_line(ln, Levers(material_pct=D(10), people_from=4, people_to=8, efficiency_pct=50))
    assert mat == D(40) and round(lab, 2) == D("133.33") and types["material"] == D(640)        # 10 % zo 600 − 200 objednaných

    ln = CostLine("271", D(1000), D(0), {"material": D("0.6"), "labor": D("0.4")})
    ci = CashInputs(D(500), [(d("2026-12-01"), D(300)), (d("2027-01-15"), D(-100))], D(2000), customer_days=30, supplier_days=10)
    days = {"271": [d("2026-12-30"), d("2027-01-02")], None: [T]}
    r = simulate_cash(ci, [(ln, ln.by_type())], days, T, d("2027-01-02"), [(d("2027-01-02"), D(-50))])
    assert r.flows == {T: D(300), d("2026-12-30"): D(-200), d("2027-01-02"): D(-250), d("2027-01-09"): D(-300), d("2027-01-12"): D(-300),
                       d("2027-01-15"): D(-100), d("2027-01-30"): D(1000), d("2027-02-01"): D(1000)}
    assert (r.low, r.low_date, r.end) == (D(-350), d("2027-01-15"), D(1650))


async def sim(client, actor, pid, expect=200, **params):
    r = await client.get(f"{API}/projects/{pid}/what-if", headers=actor.headers, params=params)
    assert r.status_code == expect, r.text
    return r.json()


def snapshot():
    """Počty riadkov a verzie vo všetkých tabuľkách, ktorých sa simulácia dotýka, a počet záznamov auditu."""
    with psycopg.connect(TEST_DSN) as c:
        return c.execute("SELECT (SELECT count(*) FROM core.audit_logs), (SELECT sum(version) FROM schedule.activities),"
                         " (SELECT count(*) FROM controlling.cost_entries), (SELECT sum(version) FROM finance.invoices)").fetchone()


@pytest.mark.asyncio
async def test_what_if_api(client):
    owner = Actor(unique_email("wi-owner"))
    org = await register(client, owner, 8900301)
    oid, today = org["id"], date.today()
    p = await new_project(client, owner, oid, "WI-1", contract_value="20000", end_date=str(today + timedelta(days=20)))
    pid = p["id"]
    site = await invite_and_join(client, owner, oid, "site_manager", [pid])
    sub = await invite_and_join(client, owner, oid, "subcontractor", [pid])
    outsider = Actor(unique_email("wi-out"))
    await register(client, outsider, 8900302, "Iná s.r.o.")

    r = await sim(client, owner, pid)
    assert not r["finish"]["available"] and not r["profit"]["available"] and not r["cash"]["available"]

    s = await act(client, owner, pid, "Základy", str(today - timedelta(days=9)), str(today + timedelta(days=10)), budget_code="271")
    s = await act(client, owner, pid, "Murivo", str(today + timedelta(days=11)), str(today + timedelta(days=20)), budget_code="311")
    s = await dep(client, owner, pid, find(s, "Základy")["id"], find(s, "Murivo")["id"])
    s = await patch(client, owner, s, "Základy", progress_pct="50", actual_start=str(today - timedelta(days=9)))
    r = await sim(client, owner, pid)
    assert r["finish"]["available"] and "schválený rozpočet" in r["profit"]["reason"]

    b = await make_budget(client, owner, pid)
    await add_item(client, owner, b["id"], "271", "1", "6000", ctype="material")
    await add_item(client, owner, b["id"], "311", "1", "4000", ctype="material")
    await add_item(client, owner, b["id"], "312", "1", "2000", ctype="labor", name="Murárske práce")
    await approve(client, owner, b["id"])
    await add_cost(client, owner, pid, "3000", "material", code="271", entry_date=str(today - timedelta(days=5)))
    before = snapshot()

    # základ = predikcia: 271 je 3000 ÷ 50 % = 6000, spolu 12000, zisk 8000; bez DPH sa konečná hotovosť rovná zisku
    r = await sim(client, owner, pid)
    f = (await client.get(f"{API}/projects/{pid}/ai-forecast", headers=owner.headers)).json()
    assert r["finish"]["base"] == r["finish"]["scenario"] == {"finish": f["schedule"]["projected_finish"], "days_after_deadline": 0}
    assert r["profit"]["base"]["cost"] == f["cost"]["forecast_cost"] == "12000.00" and r["profit"]["base"]["profit"] == "8000.00"
    assert D(r["profit"]["delta"]) == 0 and D(r["cash"]["delta_low"]) == 0 and r["cash"]["balance"] == "-3000.00"
    assert r["cash"]["base"]["end"] == "8000.00" and r["cash"]["months"][-1]["base"] == "8000.00"
    assert r["people_now"] is None and r["supplier_days"] == r["customer_days"] == 30

    # +10 % materiál: zvyšok 3000 + 4000 → 700
    r = await sim(client, owner, pid, material_pct="10")
    assert (r["profit"]["material"], r["profit"]["delta"], r["profit"]["material_open"]) == ("700.00", "-700.00", "7000.00")
    assert r["profit"]["scenario"]["profit"] == "7300.00" and r["finish"]["delta_days"] == 0 and r["cash"]["scenario"]["end"] == "7300.00"

    # posun muriva o 6 dní: 6 × 100 réžia + 6 × 50 pokuta (termín bol presne posledný deň)
    r = await sim(client, owner, pid, shift_days=6, shift_activity=find(s, "Murivo")["id"], overhead_day="100", penalty_day="50")
    assert r["finish"]["delta_days"] == 6 and r["finish"]["scenario"]["days_after_deadline"] == 6
    assert (r["profit"]["overhead"], r["profit"]["penalty"], r["profit"]["delta"]) == ("600.00", "300.00", "-900.00")
    assert r["cash"]["scenario"]["end"] == "7100.00" and [m["name"] for m in r["finish"]["moved"]] == ["Murivo"]

    # dvojnásobok ľudí: 10 + 10 dní → 5 + 5; mzdy sa pri plnej účinnosti nemenia, pri 50 % je to 2000 × (8/6 − 1)
    r = await sim(client, owner, pid, people_from=4, people_to=8, overhead_day="100")
    assert r["finish"]["delta_days"] == -10 and D(r["profit"]["labor"]) == 0 and r["profit"]["delta"] == "1000.00"
    r = await sim(client, owner, pid, people_from=4, people_to=8, efficiency=50)
    assert r["profit"]["labor"] == "666.67" and r["profit"]["scenario"]["profit"] == "7333.33"

    assert snapshot() == before                                               # simulácia nič nezapísala

    # vstupy: chýbajúci počet ľudí, mimo rozsahu, cudzia činnosť
    assert "koľko ľudí" in (await sim(client, owner, pid, 422, people_to=5))["detail"]
    await sim(client, owner, pid, 422, material_pct="101")
    await sim(client, owner, pid, 422, shift_days=3, shift_activity=str(uuid4()))
    # počet ľudí z dochádzky
    for n in ("Ján", "Peter"):
        e = await add_employee(client, owner, oid, n, "Novák")
        await log(client, owner, pid, e["id"], str(today - timedelta(days=1)), "8")
    assert (await sim(client, owner, pid, people_to=4))["people_now"] == 2

    # faktúry: vydaná 5000 (reverse charge) uhradená do 2000 a prijatá 1000 neuhradená zmenia zostatok, nie konečný stav
    i1 = await new_invoice(client, owner, pid, direction="issued", vat_mode="reverse_charge")
    await add_line(client, owner, i1["id"], "1", "5000", "0")
    await approve_inv(client, owner, i1["id"])
    await pay(client, owner, i1["id"], "2000")
    i2 = await new_invoice(client, owner, pid, vat_mode="reverse_charge")
    await add_line(client, owner, i2["id"], "1", "1000", "0", budget_code="311")
    await approve_inv(client, owner, i2["id"])
    r = await sim(client, owner, pid)
    assert r["cash"]["balance"] == "-1000.00" and r["cash"]["base"]["end"] == r["profit"]["base"]["profit"] == "8000.00"

    # oprávnenia
    assert (await sim(client, site, pid))["profit"]["available"] is True
    r = await sim(client, sub, pid)                                            # subdodávateľ vidí iba termín
    assert r["finish"]["available"] and r["profit"]["base"] is None and r["cash"]["base"] is None and r["people_now"] is None
    await sim(client, outsider, pid, 404)
