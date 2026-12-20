"""HR: personálna karta, doklady s platnosťou, sviatky, nárok na dovolenku a žiadosti o neprítomnosť.
Overuje výpočet pracovných dní, prekrývanie, schvaľovanie (nie vlastné), skrytie citlivých údajov,
konflikty kapacít, podklady pre mzdy a izoláciu medzi firmami."""
from datetime import date, timedelta

import psycopg
import pytest

from app.routers.hr import _easter, slovak_days_off

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_workforce import add_employee, log


def test_easter_and_slovak_days_off():
    assert _easter(2026) == date(2026, 4, 5) and _easter(2027) == date(2027, 3, 28)
    d26 = {d for d, _ in slovak_days_off(2026)}
    d27 = {d for d, _ in slovak_days_off(2027)}
    assert date(2026, 5, 8) not in d26 and date(2026, 9, 15) not in d26 and date(2026, 4, 3) in d26
    assert date(2027, 5, 8) in d27 and date(2027, 9, 15) in d27 and date(2027, 9, 1) not in d27 and date(2027, 11, 17) not in d27
    assert len(d27) == 13


async def leave(client, actor, oid, kind, d_from, d_to, expect=201, **extra):
    r = await client.post(f"{API}/organizations/{oid}/leave-requests", headers=actor.headers,
                          json={"leave_type": kind, "date_from": d_from, "date_to": d_to, **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def listing(client, actor, oid, expect=200, **params):
    r = await client.get(f"{API}/organizations/{oid}/leave-requests", headers=actor.headers, params=params)
    assert r.status_code == expect, r.text
    return r.json()


async def decide(client, actor, leave_id, approve=True, reason=None, expect=200):
    r = await client.post(f"{API}/leave-requests/{leave_id}/decide", headers=actor.headers,
                          json={"approve": approve, **({"reason": reason} if reason else {})})
    assert r.status_code == expect, r.text
    return r.json()


@pytest.mark.asyncio
async def test_hr_cards_documents_leave_flow(client):
    owner = Actor(unique_email("hr-owner"))
    org = await register(client, owner, 8400001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "HR-1")
    q = await new_project(client, owner, oid, "HR-2")
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    worker2 = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    hr = await invite_and_join(client, owner, oid, "hr")
    other_site = await invite_and_join(client, owner, oid, "site_manager", [q["id"]])
    e_worker = await add_employee(client, owner, oid, "Peter", "Murár", worker, personal_number="M-01")
    e_worker2 = await add_employee(client, owner, oid, "Jana", "Tesárová", worker2)
    e_site = await add_employee(client, owner, oid, "Ivan", "Vedúci", site)
    await add_employee(client, owner, oid, "Fero", "Majster", foreman)
    wid = e_worker["id"]

    # --- personálna karta: iba HR a samotný zamestnanec
    r = await client.put(f"{API}/employees/{wid}/card", headers=hr.headers, json={
        "department": "Murári", "supervisor_id": e_site["id"], "hire_date": "2024-03-01", "contract_type": "na dobu neurčitú",
        "work_fraction": "1", "weekly_hours": "40", "phone": "+421 900 123 456", "email": "peter@example.sk"})
    assert r.status_code == 200, r.text
    card = r.json()["card"]
    assert card["supervisor_name"] == "Vedúci Ivan" and card["version"] == 1
    r = await client.put(f"{API}/employees/{wid}/card", headers=hr.headers, json={"employment_status": "ended"})
    assert r.status_code == 422  # skončený pomer bez dátumu skončenia
    r = await client.put(f"{API}/employees/{wid}/card", headers=hr.headers,
                         json={"phone": "+421 900 999 999", "hire_date": "2024-03-01", "version": 1})
    assert r.status_code == 200 and r.json()["card"]["department"] is None  # PUT nahrádza celú kartu
    r = await client.put(f"{API}/employees/{wid}/card", headers=hr.headers, json={"phone": "+421 900 111 111", "version": 1})
    assert r.status_code == 409
    assert (await client.get(f"{API}/employees/{wid}/card", headers=worker.headers)).json()["card"]["phone"] == "+421 900 999 999"
    for who in (foreman, site):
        assert (await client.get(f"{API}/employees/{wid}/card", headers=who.headers)).status_code == 403
    assert (await client.put(f"{API}/employees/{wid}/card", headers=site.headers, json={})).status_code == 403

    # --- doklady s platnosťou
    today = date.today()
    docs = [("medical_exam", "Lekárska prehliadka", today + timedelta(days=10)),
            ("bozp_training", "Školenie BOZP", today - timedelta(days=1)),
            ("employment_contract", "Pracovná zmluva", None)]
    ids = {}
    for kind, title, valid in docs:
        r = await client.post(f"{API}/employees/{wid}/documents", headers=hr.headers, json={
            "doc_type": kind, "title": title, "issued_on": "2024-03-01", **({"valid_until": str(valid)} if valid else {})})
        assert r.status_code == 201, r.text
        ids[title] = r.json()
    assert ids["Lekárska prehliadka"]["expiry"] == "expiring" and ids["Lekárska prehliadka"]["days_left"] == 10
    assert ids["Školenie BOZP"]["expiry"] == "expired" and ids["Pracovná zmluva"]["expiry"] is None
    r = await client.post(f"{API}/employees/{wid}/documents", headers=hr.headers,
                          json={"doc_type": "ppe", "title": "OOPP", "issued_on": "2025-01-10", "valid_until": "2025-01-01"})
    assert r.status_code == 422
    r = await client.post(f"{API}/employees/{wid}/documents", headers=site.headers, json={"doc_type": "ppe", "title": "OOPP"})
    assert r.status_code == 403
    own = (await client.get(f"{API}/employees/{wid}/documents", headers=worker.headers)).json()
    assert len(own["items"]) == 3 and own["can_manage"] is False
    assert (await client.get(f"{API}/employees/{wid}/documents", headers=foreman.headers)).status_code == 403
    exp = (await client.get(f"{API}/organizations/{oid}/hr/expiring", headers=hr.headers)).json()
    assert [d["title"] for d in exp] == ["Školenie BOZP", "Lekárska prehliadka"] and exp[0]["employee_name"] == "Murár Peter"
    assert (await client.get(f"{API}/organizations/{oid}/hr/expiring", headers=site.headers)).status_code == 403
    # Hranica upozornenia je nastaviteľná; archivovaný doklad sa nehlási.
    r = await client.put(f"{API}/organizations/{oid}/hr/settings", headers=hr.headers, json={"expiry_warning_days": 5})
    assert r.status_code == 200
    assert (await client.put(f"{API}/organizations/{oid}/hr/settings", headers=site.headers,
                             json={"expiry_warning_days": 90})).status_code == 403
    exp = (await client.get(f"{API}/organizations/{oid}/hr/expiring", headers=hr.headers)).json()
    assert [d["title"] for d in exp] == ["Školenie BOZP"]
    bozp = ids["Školenie BOZP"]
    r = await client.patch(f"{API}/employee-documents/{bozp['id']}", headers=hr.headers, json={"archived": True, "version": 1})
    assert r.status_code == 200 and r.json()["archived"] is True
    assert (await client.get(f"{API}/organizations/{oid}/hr/expiring", headers=hr.headers)).json() == []

    # --- sviatky a nárok
    r = await client.post(f"{API}/organizations/{oid}/holidays/suggest", headers=hr.headers, params={"year": 2027})
    assert r.status_code == 200 and len(r.json()) == 13
    assert (await client.post(f"{API}/organizations/{oid}/holidays/suggest", headers=worker.headers,
                              params={"year": 2027})).status_code == 403
    r = await client.post(f"{API}/organizations/{oid}/holidays", headers=hr.headers, json={"day": "2027-03-22", "name": "Firemné voľno"})
    assert r.status_code == 201
    firm_day = r.json()["id"]
    assert (await client.delete(f"{API}/holidays/{firm_day}", headers=worker.headers)).status_code == 404
    assert (await client.delete(f"{API}/holidays/{firm_day}", headers=hr.headers)).status_code == 204
    r = await client.put(f"{API}/employees/{wid}/leave-balance", headers=hr.headers,
                         json={"year": 2027, "entitlement_days": "25", "carried_over_days": "2.5"})
    assert r.status_code == 200 and r.json()["remaining_days"] == "27.5"
    assert (await client.put(f"{API}/employees/{wid}/leave-balance", headers=site.headers,
                             json={"year": 2027, "entitlement_days": "40"})).status_code == 403
    assert (await client.get(f"{API}/employees/{wid}/leave-balance", headers=foreman.headers,
                             params={"year": 2027})).status_code == 403

    # --- žiadosti: pracovné dni bez víkendov a sviatkov (Veľký piatok 26. 3., Veľkonočný pondelok 29. 3. 2027)
    vac = await leave(client, worker, oid, "vacation", "2027-03-22", "2027-03-31")
    assert vac["days"] == "6.0" and vac["status"] == "pending" and vac["own"] and vac["can_edit"]
    await leave(client, worker, oid, "vacation", "2027-03-30", "2027-04-02", expect=409)  # prekrytie
    await leave(client, worker, oid, "vacation", "2027-04-03", "2027-04-04", expect=422)  # iba víkend
    await leave(client, worker, oid, "vacation", "2027-12-30", "2028-01-03", expect=422)  # prelom rokov
    await leave(client, worker, oid, "doctor", "2027-04-05", "2027-04-06", half_day=True, expect=422)
    doc = await leave(client, worker, oid, "doctor", "2027-04-05", "2027-04-05", half_day=True, note="kardiológ")
    assert doc["days"] == "0.5" and doc["note"] == "kardiológ"
    await leave(client, worker, oid, "vacation", "2027-05-03", "2027-05-04", employee_id=e_worker2["id"], expect=403)
    await leave(client, worker2, oid, "vacation", "2027-03-24", "2027-03-25")

    # Stavbyvedúci vidí žiadosti tímu na schválenie, konflikt kapacít a zostatok; dôvod nie.
    queue = await listing(client, site, oid, scope="approve")
    mine = {x["id"]: x for x in queue}
    assert vac["id"] in mine and doc["id"] in mine and len(queue) == 3
    v = mine[vac["id"]]
    assert v["can_decide"] and v["team_overlap"] == 1 and v["overlap_names"] == ["Tesárová Jana"]
    assert v["balance_after"] == "21.5" and mine[doc["id"]]["note"] is None
    hr_view = {x["id"]: x for x in await listing(client, hr, oid)}
    assert hr_view[doc["id"]]["note"] == "kardiológ"
    assert await listing(client, other_site, oid) == []  # iná stavba
    assert await listing(client, foreman, oid, scope="approve") == []

    await decide(client, foreman, vac["id"], expect=403)
    await decide(client, other_site, vac["id"], expect=404)
    await decide(client, worker, vac["id"], expect=403)
    approved = await decide(client, site, vac["id"])
    assert approved["status"] == "approved" and approved["decided_by_name"] and approved["can_cancel"] is True
    await decide(client, site, vac["id"], expect=409)
    bal = (await client.get(f"{API}/employees/{wid}/leave-balance", headers=worker.headers, params={"year": 2027})).json()
    assert (bal["used_days"], bal["pending_days"], bal["remaining_days"]) == ("6.0", "0", "21.5")
    r = await client.patch(f"{API}/leave-requests/{vac['id']}", headers=worker.headers,
                           json={"date_to": "2027-03-30", "version": approved["version"]})
    assert r.status_code == 422
    r = await client.post(f"{API}/leave-requests/{vac['id']}/cancel", headers=worker.headers, json={"version": approved["version"]})
    assert r.status_code == 403

    await decide(client, site, doc["id"], approve=False, expect=422)
    rej = await decide(client, site, doc["id"], approve=False, reason="Termín koliduje s betonážou")
    assert rej["status"] == "rejected" and rej["rejection_reason"] == "Termín koliduje s betonážou"

    # Úprava a zrušenie čakajúcej žiadosti žiadateľom.
    w2 = (await listing(client, worker2, oid, scope="mine"))[0]
    r = await client.patch(f"{API}/leave-requests/{w2['id']}", headers=worker2.headers,
                           json={"date_to": "2027-03-26", "version": w2["version"]})
    assert r.status_code == 200 and r.json()["days"] == "2.0"  # 24., 25. (26. je sviatok)
    r = await client.post(f"{API}/leave-requests/{w2['id']}/cancel", headers=worker2.headers, json={"version": r.json()["version"]})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"

    # Vlastnú žiadosť stavbyvedúceho schvaľuje HR, nie on sám.
    own_req = await leave(client, site, oid, "paid_leave", "2027-06-01", "2027-06-01")
    await decide(client, site, own_req["id"], expect=403)
    assert (await decide(client, hr, own_req["id"]))["status"] == "approved"

    # Priamo v databáze: zamestnanec si sám neschváli a dôvod iných nevidí.
    pending = await leave(client, worker, oid, "unpaid", "2027-07-05", "2027-07-06")
    with psycopg.connect(TEST_DSN) as conn:
        def as_user(actor):
            conn.rollback()
            conn.execute("SET ROLE authenticated")
            conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{actor.id}"}}',))

        as_user(worker)
        with pytest.raises(psycopg.Error, match="schvaľovateľ"):
            conn.execute("UPDATE workforce.leave_requests SET status = 'approved' WHERE id = %s", (pending["id"],))
        as_user(worker)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT note FROM workforce.leave_requests")
        as_user(foreman)
        assert conn.execute("SELECT count(*) FROM workforce.employee_cards").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM workforce.employee_documents").fetchone()[0] == 0
        assert conn.execute("SELECT workforce.vacation_days(%s, 2027, 'approved')", (wid,)).fetchone()[0] == 6  # tím
        as_user(other_site)
        assert conn.execute("SELECT workforce.vacation_days(%s, 2027, 'approved')", (wid,)).fetchone()[0] == 0

    # Konflikt so zapísanou dochádzkou (minulý pracovný deň).
    day = today - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    await log(client, site, p["id"], wid, str(day), "8")
    sick = await leave(client, worker, oid, "sick", str(day), str(day))
    assert next(x for x in await listing(client, site, oid, scope="approve") if x["id"] == sick["id"])["recorded_hours"] == "8.00"

    # Podklady pre mzdy: schválené neprítomnosti v pracovných dňoch mesiaca.
    s = (await client.get(f"{API}/organizations/{oid}/leave/summary", headers=hr.headers, params={"month": "2027-03"})).json()
    assert [(r["last_name"], r["vacation"], r["total"]) for r in s["rows"]] == [("Murár", "6.0", "6.0")]
    r = await client.get(f"{API}/organizations/{oid}/leave/summary.csv", headers=hr.headers, params={"month": "2027-06"})
    assert r.status_code == 200 and "Vedúci;Ivan;0,0;0,0;0,0;1,0" in r.content.decode("utf-8-sig")

    # Cudzia firma nevidí nič.
    rival = Actor(unique_email("hr-rival"))
    await register(client, rival, 8400002)
    assert (await client.get(f"{API}/organizations/{oid}/leave-requests", headers=rival.headers)).status_code == 404
    assert (await client.get(f"{API}/employees/{wid}/card", headers=rival.headers)).status_code == 404
    assert (await client.post(f"{API}/leave-requests/{pending['id']}/decide", headers=rival.headers,
                              json={"approve": True})).status_code == 404


@pytest.mark.asyncio
async def test_dashboard_hr_section(client):
    owner = Actor(unique_email("hrd-owner"))
    org = await register(client, owner, 8400003)
    oid = org["id"]
    p = await new_project(client, owner, oid, "HRD-1")
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    e = await add_employee(client, owner, oid, "Ema", "Dnešná", worker)
    today = date.today()
    req = await leave(client, worker, oid, "vacation", str(today), str(today)) if today.weekday() < 5 else None
    await client.post(f"{API}/employees/{e['id']}/documents", headers=owner.headers, json={
        "doc_type": "medical_exam", "title": "Prehliadka", "valid_until": str(today - timedelta(days=3))})
    hr = (await client.get(f"{API}/organizations/{oid}/dashboard/operations", headers=site.headers)).json()["hr"]
    assert hr["leave_to_approve"] == (1 if req else 0) and hr["documents_expired"] is None
    if req:
        await decide(client, site, req["id"])
    own = (await client.get(f"{API}/organizations/{oid}/dashboard/operations", headers=owner.headers)).json()["hr"]
    assert own["documents_expired"] == 1 and own["absent_today"] == (1 if req else 0)
    assert (await client.get(f"{API}/organizations/{oid}/dashboard/operations", headers=worker.headers)).json()["hr"] is None
