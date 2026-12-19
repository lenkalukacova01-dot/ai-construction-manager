"""MVP 2 / modul 1: zamestnanci a dochádzka.
Overuje tok zápis -> odoslanie -> schválenie -> náklad v ukazovateľoch -> uzávierka,
limity (24 h, budúcnosť, uzavretý mesiac), oddelenie povinností a skrytie sadzieb."""
import asyncio
from decimal import Decimal as D

import psycopg
import pytest

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio


async def add_employee(client, actor, org_id, first, last, user=None, expect=201, **extra):
    r = await client.post(f"{API}/organizations/{org_id}/employees", headers=actor.headers, json={
        "first_name": first, "last_name": last, **({"user_id": str(user.id)} if user else {}), **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def set_rate(client, actor, emp_id, rate, expect=200):
    r = await client.put(f"{API}/employees/{emp_id}/hourly-cost", headers=actor.headers, json={"hourly_cost": rate})
    assert r.status_code == expect, r.text
    return r.json()


async def log(client, actor, project_id, emp_id, day, hours, expect=201, **extra):
    r = await client.post(f"{API}/projects/{project_id}/time-entries", headers=actor.headers, json={
        "employee_id": emp_id, "work_date": day, "hours": hours, **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def submit(client, actor, ids, expect=200):
    r = await client.post(f"{API}/time-entries/submit", headers=actor.headers, json={"ids": ids})
    assert r.status_code == expect, r.text
    return r.json()


async def decide(client, actor, ids, approve=True, reason=None, expect=200):
    r = await client.post(f"{API}/time-entries/decide", headers=actor.headers,
                          json={"ids": ids, "approve": approve, "reason": reason})
    assert r.status_code == expect, r.text
    return r.json()


async def indicators(client, actor, project_id):
    r = await client.get(f"{API}/projects/{project_id}/indicators", headers=actor.headers)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------ hlavný tok a náklady
async def test_attendance_flow_posts_labor_cost(client):
    owner = Actor(unique_email("wf-owner"))
    org = await register(client, owner, 5000001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "D-001", contract_value="20000.00", status="in_progress")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    sm = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])

    jan = await add_employee(client, owner, oid, "Ján", "Murár", personal_number="M-01", position="murár")
    eva = await add_employee(client, owner, oid, "Eva", "Tesárka")
    await set_rate(client, owner, jan["id"], "12.35")

    # Majster zapíše hodiny svojho tímu na pridelenej stavbe.
    e1 = await log(client, foreman, p["id"], jan["id"], "2026-11-10", "8", budget_code="001")
    e2 = await log(client, foreman, p["id"], jan["id"], "2026-11-11", "2.5", work_type="overtime", budget_code="001")
    e3 = await log(client, foreman, p["id"], eva["id"], "2026-11-10", "7.75")
    assert e1["status"] == "draft" and e1["can_edit"] and not e1["can_decide"]
    # Stav sa nedá podvrhnúť pri zápise ani úprave (pole nie je v schéme).
    r = await client.post(f"{API}/projects/{p['id']}/time-entries", headers=foreman.headers, json={
        "employee_id": jan["id"], "work_date": "2026-11-12", "hours": "1", "status": "approved"})
    assert r.status_code == 422

    assert (await submit(client, foreman, [e1["id"], e2["id"], e3["id"]]))["affected"] == 3
    # Majster nemá právo schvaľovať.
    await decide(client, foreman, [e1["id"]], expect=403)
    # Eva nemá sadzbu -> schválenie celej dávky zlyhá a nič sa nezmení (všetko alebo nič).
    await decide(client, sm, [e1["id"], e3["id"]], expect=422)
    lst = (await client.get(f"{API}/organizations/{oid}/time-entries", headers=sm.headers,
                            params={"project_id": p["id"]})).json()["items"]
    assert {x["status"] for x in lst} == {"submitted"}
    assert all(x["can_decide"] for x in lst)

    assert (await decide(client, sm, [e1["id"], e2["id"]]))["affected"] == 2
    # Zamietnutie bez dôvodu nie je možné.
    await decide(client, sm, [e3["id"]], approve=False, reason="", expect=422)
    await decide(client, sm, [e3["id"]], approve=False, reason="Eva bola na inej stavbe")

    # 8 × 12,35 = 98,80 ; 2,5 × 12,35 = 30,875 -> 30,88
    ind = await indicators(client, owner, p["id"])
    assert D(ind["actual_cost"]) == D("129.68")
    costs = (await client.get(f"{API}/projects/{p['id']}/costs", headers=owner.headers)).json()["items"]
    assert sorted(D(c["amount"]) for c in costs) == [D("30.88"), D("98.80")]
    assert {c["source"] for c in costs} == {"timesheet"} and {c["cost_type"] for c in costs} == {"labor"}

    # Náklad z dochádzky sa nedá upraviť ani stornovať ručne.
    c = costs[0]
    r = await client.patch(f"{API}/costs/{c['id']}", headers=owner.headers, json={"amount": "1", "version": c["version"]})
    assert r.status_code == 409

    # Schválené hodiny sú uzamknuté; zamietnuté sa po úprave vrátia do návrhu.
    got = (await client.get(f"{API}/organizations/{oid}/time-entries", headers=owner.headers,
                            params={"project_id": p["id"], "status": "approved"})).json()["items"]
    a = next(x for x in got if x["id"] == e1["id"])
    assert not a["can_edit"]
    r = await client.patch(f"{API}/time-entries/{a['id']}", headers=foreman.headers, json={"hours": "9", "version": a["version"]})
    assert r.status_code == 409
    assert (await client.delete(f"{API}/time-entries/{a['id']}", headers=owner.headers)).status_code == 409
    rej = (await client.get(f"{API}/organizations/{oid}/time-entries", headers=foreman.headers,
                            params={"status": "rejected"})).json()["items"][0]
    assert rej["rejection_reason"] == "Eva bola na inej stavbe"
    r = await client.patch(f"{API}/time-entries/{rej['id']}", headers=foreman.headers,
                           json={"hours": "6", "version": rej["version"]})
    assert r.status_code == 200 and r.json()["status"] == "draft" and r.json()["rejection_reason"] is None

    # Vrátenie na opravu stornuje náklad; po opätovnom schválení vznikne nový so sadzbou platnou v tom čase.
    r = await client.post(f"{API}/time-entries/{e1['id']}/reopen", headers=sm.headers)
    assert r.status_code == 200 and r.json()["status"] == "submitted"
    assert D((await indicators(client, owner, p["id"]))["actual_cost"]) == D("30.88")
    await set_rate(client, owner, jan["id"], "13.00")
    await decide(client, sm, [e1["id"]])
    assert D((await indicators(client, owner, p["id"]))["actual_cost"]) == D("134.88")

    # Mesačný prehľad pre mzdy: iba schválené hodiny, neschválené zvlášť.
    s = (await client.get(f"{API}/organizations/{oid}/attendance/summary", headers=owner.headers,
                          params={"month": "2026-11"})).json()
    rows = {r["last_name"]: r for r in s["rows"]}
    assert D(rows["Murár"]["regular"]) == D("8") and D(rows["Murár"]["overtime"]) == D("2.5")
    assert D(rows["Murár"]["total_hours"]) == D("10.5") and D(rows["Murár"]["cost_amount"]) == D("134.88")
    assert D(rows["Tesárka"]["total_hours"]) == 0 and D(rows["Tesárka"]["pending_hours"]) == D("6")
    r = await client.get(f"{API}/organizations/{oid}/attendance/summary.csv", headers=owner.headers,
                         params={"month": "2026-11"})
    assert r.status_code == 200 and r.content.startswith("\ufeff".encode())
    text = r.content.decode("utf-8-sig")
    assert "M-01;Murár;Ján;8,00;2,50;0;0;0;0;10,50;0;134,88" in text

    # Uzávierka: nie s neschválenými záznamami, nie aktuálny mesiac; potom je mesiac nemenný.
    r = await client.post(f"{API}/organizations/{oid}/attendance/close", headers=owner.headers, json={"month": "2026-11"})
    assert r.status_code == 409
    eva_e = (await client.get(f"{API}/organizations/{oid}/time-entries", headers=owner.headers,
                              params={"employee_id": eva["id"]})).json()["items"][0]
    assert (await client.delete(f"{API}/time-entries/{eva_e['id']}", headers=foreman.headers)).status_code == 204
    r = await client.post(f"{API}/organizations/{oid}/attendance/close", headers=owner.headers, json={"month": "2026-12"})
    assert r.status_code == 422
    r = await client.post(f"{API}/organizations/{oid}/attendance/close", headers=foreman.headers, json={"month": "2026-11"})
    assert r.status_code == 403
    r = await client.post(f"{API}/organizations/{oid}/attendance/close", headers=owner.headers, json={"month": "2026-11"})
    assert r.status_code == 201
    await log(client, foreman, p["id"], jan["id"], "2026-11-20", "4", expect=409)
    assert (await client.post(f"{API}/time-entries/{e1['id']}/reopen", headers=sm.headers)).status_code == 409
    s = (await client.get(f"{API}/organizations/{oid}/attendance/summary", headers=owner.headers,
                          params={"month": "2026-11"})).json()
    assert s["closed"] is True


# ------------------------------------------------------------ limity
async def test_daily_limit_future_dates_and_inactive(client):
    owner = Actor(unique_email("wf-lim"))
    org = await register(client, owner, 5000002)
    oid = org["id"]
    p1 = await new_project(client, owner, oid, "L-001")
    p2 = await new_project(client, owner, oid, "L-002")
    emp = await add_employee(client, owner, oid, "Peter", "Limit")

    await log(client, owner, p1["id"], emp["id"], "2026-12-01", "16")
    # 16 + 9 > 24 naprieč stavbami.
    r = await client.post(f"{API}/projects/{p2['id']}/time-entries", headers=owner.headers, json={
        "employee_id": emp["id"], "work_date": "2026-12-01", "hours": "9"})
    assert r.status_code == 422 and "24 h" in r.json()["detail"]
    e = await log(client, owner, p2["id"], emp["id"], "2026-12-01", "8")
    # Ani úpravou sa limit nedá prekročiť.
    r = await client.patch(f"{API}/time-entries/{e['id']}", headers=owner.headers, json={"hours": "8.5", "version": e["version"]})
    assert r.status_code == 422
    # Neplatné hodnoty: 0 h, viac ako 24 h, tri desatinné miesta.
    for bad in ("0", "24.5", "1.125"):
        await log(client, owner, p1["id"], emp["id"], "2026-12-02", bad, expect=422)
    # Do budúcnosti nie.
    await log(client, owner, p1["id"], emp["id"], "2027-01-05", "8", expect=422)

    # Súbežné zápisy nesmú spolu prekročiť 24 h.
    other = await add_employee(client, owner, oid, "Súbežný", "Test")
    results = await asyncio.gather(*[client.post(f"{API}/projects/{p1['id']}/time-entries", headers=owner.headers, json={
        "employee_id": other["id"], "work_date": "2026-12-03", "hours": "10"}) for _ in range(4)])
    assert sorted(r.status_code for r in results) == [201, 201, 422, 422]

    # Neaktívny zamestnanec: nové hodiny nie.
    r = await client.patch(f"{API}/employees/{emp['id']}", headers=owner.headers,
                           json={"is_active": False, "version": emp["version"]})
    assert r.status_code == 200 and r.json()["is_active"] is False
    await log(client, owner, p1["id"], emp["id"], "2026-12-04", "1", expect=422)
    act = (await client.get(f"{API}/organizations/{oid}/employees", headers=owner.headers)).json()
    assert emp["id"] not in {x["id"] for x in act}


# ------------------------------------------------------------ oddelenie povinností a vlastné hodiny
async def test_own_hours_and_no_self_approval(client):
    owner = Actor(unique_email("wf-own"))
    org = await register(client, owner, 5000003)
    oid = org["id"]
    p = await new_project(client, owner, oid, "O-001")
    p_other = await new_project(client, owner, oid, "O-002")
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    sm = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])

    w = await add_employee(client, owner, oid, "Robo", "Robotník", user=worker)
    s = await add_employee(client, owner, oid, "Stavby", "Vedúci", user=sm)
    stranger = await add_employee(client, owner, oid, "Cudzí", "Kolega")
    for e in (w, s, stranger):
        await set_rate(client, owner, e["id"], "10")

    me = (await client.get(f"{API}/organizations/{oid}/employees/me", headers=worker.headers)).json()
    assert me["id"] == w["id"] and me["hourly_cost"] is None  # sadzbu nevidí
    # Zamestnanec zapisuje iba sebe a iba na pridelenú stavbu.
    own = await log(client, worker, p["id"], w["id"], "2026-12-01", "8")
    await log(client, worker, p["id"], stranger["id"], "2026-12-01", "8", expect=403)
    await log(client, worker, p_other["id"], w["id"], "2026-12-02", "8", expect=404)
    assert (await submit(client, worker, [own["id"]]))["affected"] == 1
    await decide(client, worker, [own["id"]], expect=403)

    # Zoznam zamestnancov ani cudzie hodiny nevidí.
    emps = (await client.get(f"{API}/organizations/{oid}/employees", headers=worker.headers)).json()
    assert [x["id"] for x in emps] == [w["id"]]
    foreign = await log(client, owner, p["id"], stranger["id"], "2026-12-01", "4")
    seen = (await client.get(f"{API}/organizations/{oid}/time-entries", headers=worker.headers)).json()["items"]
    assert [x["id"] for x in seen] == [own["id"]]
    assert (await client.get(f"{API}/organizations/{oid}/attendance/summary", headers=worker.headers,
                             params={"month": "2026-12"})).status_code == 403
    r = await client.patch(f"{API}/time-entries/{foreign['id']}", headers=worker.headers, json={"hours": "1", "version": 1})
    assert r.status_code == 404

    # Stavbyvedúci si nemôže schváliť vlastné hodiny, hodiny podriadeného áno.
    mine = await log(client, sm, p["id"], s["id"], "2026-12-01", "9")
    await submit(client, sm, [mine["id"]])
    await decide(client, sm, [mine["id"]], expect=403)
    got = (await client.get(f"{API}/organizations/{oid}/time-entries", headers=sm.headers,
                            params={"employee_id": s["id"]})).json()["items"][0]
    assert got["can_decide"] is False
    await decide(client, sm, [own["id"]])
    await decide(client, owner, [mine["id"]])

    # Sadzba v EUR sa bez kurzu nepoužije na stavbu v CZK.
    pcz = await new_project(client, owner, oid, "O-CZ", currency="CZK")
    cz = await log(client, owner, pcz["id"], stranger["id"], "2026-12-02", "3")
    await submit(client, owner, [cz["id"]])
    r = await client.post(f"{API}/time-entries/decide", headers=owner.headers, json={"ids": [cz["id"]], "approve": True})
    assert r.status_code == 422 and "CZK" in r.json()["detail"]

    # Prepojiť možno iba člena organizácie.
    outsider = Actor(unique_email("wf-outsider"))
    await add_employee(client, owner, oid, "Mimo", "Firmy", user=outsider, expect=422)


# ------------------------------------------------------------ sadzby a izolácia
async def test_rates_hidden_and_org_isolation(client):
    owner = Actor(unique_email("wf-rates"))
    org = await register(client, owner, 5000004)
    oid = org["id"]
    p = await new_project(client, owner, oid, "S-001")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    hr = await invite_and_join(client, owner, oid, "hr")
    acc = await invite_and_join(client, owner, oid, "accountant")

    emp = await add_employee(client, hr, oid, "Tajná", "Sadzba")
    await set_rate(client, hr, emp["id"], "15.50")
    await set_rate(client, acc, emp["id"], "1", expect=403)  # účtovník sadzbu vidí, ale nemení
    await set_rate(client, foreman, emp["id"], "1", expect=403)
    await add_employee(client, foreman, oid, "Nový", "Človek", expect=403)
    assert (await client.get(f"{API}/organizations/{oid}/employees", headers=acc.headers)).json()[0]["hourly_cost"] == "15.50"
    lst = (await client.get(f"{API}/organizations/{oid}/employees", headers=foreman.headers)).json()
    assert lst[0]["hourly_cost"] is None

    # Ani priamym dotazom do databázy rola majstra stĺpec sadzby nevidí.
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, true)", [f'{{"sub": "{foreman.id}"}}'])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT hourly_cost FROM workforce.employees")
        conn.rollback()
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, true)", [f'{{"sub": "{foreman.id}"}}'])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT cost_amount FROM workforce.time_entries")

    # HR schvaľuje na všetkých stavbách a uzatvára mesiac.
    e = await log(client, foreman, p["id"], emp["id"], "2026-10-05", "4")
    await submit(client, foreman, [e["id"]])
    await decide(client, hr, [e["id"]])
    r = await client.post(f"{API}/organizations/{oid}/attendance/close", headers=hr.headers, json={"month": "2026-10"})
    assert r.status_code == 201
    r = await client.post(f"{API}/organizations/{oid}/attendance/close", headers=hr.headers, json={"month": "2026-10"})
    assert r.status_code == 409

    # Iná firma nevidí nič a nemôže zapisovať na cudziu stavbu ani pre cudzieho zamestnanca.
    rival = Actor(unique_email("wf-rival"))
    rorg = await register(client, rival, 5000005)
    rp = await new_project(client, rival, rorg["id"], "X-001")
    assert (await client.get(f"{API}/organizations/{oid}/employees", headers=rival.headers)).status_code == 404
    assert (await client.get(f"{API}/organizations/{oid}/time-entries", headers=rival.headers)).status_code == 404
    await log(client, rival, p["id"], emp["id"], "2026-12-01", "1", expect=404)
    await log(client, rival, rp["id"], emp["id"], "2026-12-01", "1", expect=422)
    await decide(client, rival, [e["id"]], expect=404)
    await set_rate(client, rival, emp["id"], "99", expect=403)
