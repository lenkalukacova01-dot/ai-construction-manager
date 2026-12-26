"""MVP 2 / modul 2: stavebný denník a úlohy.
Overuje podpis a nemennosť denníka, doplnky, oprávnenia rolí a pravidlá úloh."""
from uuid import uuid4

import psycopg
import pytest

from .conftest import TEST_DSN, Actor, signature_png, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio
SIG = signature_png()


async def entry(client, actor, project_id, day, expect=201, **extra):
    r = await client.post(f"{API}/projects/{project_id}/diary", headers=actor.headers, json={
        "entry_date": day, "work_description": f"Práce dňa {day}", **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def task(client, actor, project_id, title, expect=201, **extra):
    r = await client.post(f"{API}/projects/{project_id}/tasks", headers=actor.headers, json={"title": title, **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def test_diary_sign_lock_and_addenda(client):
    owner = Actor(unique_email("dn-owner"), " Olga Vlastníková")
    org = await register(client, owner, 6000001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "SD-001")
    other = await new_project(client, owner, oid, "SD-002")
    sm = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])

    e = await entry(client, foreman, p["id"], "2026-12-18", weather="rain", temperature_min="-2.5",
                    temperature_max="4", workers_count=6, inspections="Kontrola výstuže – TDI bez výhrad")
    assert e["status"] == "draft" and e["can_edit"] and not e["can_sign"] and e["author_name"]
    # Jeden záznam na deň, nie dopredu, rozumné teploty.
    await entry(client, foreman, p["id"], "2026-12-18", expect=409)
    await entry(client, foreman, p["id"], "2027-01-02", expect=422)
    await entry(client, foreman, p["id"], "2026-12-17", temperature_min="5", temperature_max="1", expect=422)
    await entry(client, foreman, p["id"], "2026-12-17", temperature_min="-80", expect=422)
    # Bez pridelenia a bez práva na denník nie.
    await entry(client, foreman, other["id"], "2026-12-18", expect=404)
    await entry(client, worker, p["id"], "2026-12-16", expect=403)
    assert (await client.get(f"{API}/projects/{p['id']}/diary", headers=worker.headers)).status_code == 403

    # Úprava návrhu s optimistickým zámkom.
    r = await client.patch(f"{API}/diary/{e['id']}", headers=foreman.headers,
                           json={"work_description": "Betonáž stropu 2. NP", "version": e["version"]})
    assert r.status_code == 200
    e2 = r.json()
    r = await client.patch(f"{API}/diary/{e['id']}", headers=foreman.headers, json={"events": "x", "version": e["version"]})
    assert r.status_code == 409

    # Majster nepodpisuje; stavbyvedúci podpíše iba aktuálnu verziu.
    assert (await client.post(f"{API}/diary/{e['id']}/sign", headers=foreman.headers,
                              json={"version": e2["version"], "signature": SIG})).status_code == 403
    assert (await client.post(f"{API}/diary/{e['id']}/sign", headers=sm.headers,
                              json={"version": e["version"], "signature": SIG})).status_code == 409
    r = await client.post(f"{API}/diary/{e['id']}/sign", headers=sm.headers,
                              json={"version": e2["version"], "signature": SIG})
    assert r.status_code == 200
    signed = r.json()
    assert signed["status"] == "signed" and signed["signed_by_name"] and signed["can_add_addendum"]
    assert (await client.post(f"{API}/diary/{e['id']}/sign", headers=sm.headers,
                              json={"version": signed["version"], "signature": SIG})).status_code == 409

    # Podpísaný záznam je nemenný a nezmazateľný – ani pre vlastníka.
    r = await client.patch(f"{API}/diary/{e['id']}", headers=owner.headers, json={"events": "dodatočne", "version": signed["version"]})
    assert r.status_code == 409
    assert (await client.delete(f"{API}/diary/{e['id']}", headers=owner.headers)).status_code == 409

    # Opravy idú iba ako doplnky; tie sú nemenné aj na úrovni databázy.
    r = await client.post(f"{API}/diary/{e['id']}/addenda", headers=foreman.headers, json={"text": "Oprava: pracovníkov bolo 7."})
    assert r.status_code == 201 and r.json()["author_name"]
    assert (await client.post(f"{API}/diary/{e['id']}/addenda", headers=foreman.headers, json={"text": "ok"})).status_code == 422
    draft = await entry(client, foreman, p["id"], "2026-12-17")
    r = await client.post(f"{API}/diary/{draft['id']}/addenda", headers=foreman.headers, json={"text": "Doplnok k návrhu"})
    assert r.status_code == 409
    d = (await client.get(f"{API}/diary/{e['id']}", headers=sm.headers)).json()
    assert len(d["addenda"]) == 1 and d["addenda_count"] == 1
    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        with pytest.raises(psycopg.Error, match="nemenný|iba stav"):
            conn.execute("UPDATE diary.addenda SET text = 'prepísané' WHERE entry_id = %s", [e["id"]])
        with pytest.raises(psycopg.Error, match="nemenný|iba stav"):
            conn.execute("DELETE FROM diary.addenda WHERE entry_id = %s", [e["id"]])

    # Priame podvrhnutie podpisu cez stĺpce nie je možné (stĺpce nie sú v grante).
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, true)", [f'{{"sub": "{foreman.id}"}}'])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE diary.entries SET status = 'signed' WHERE id = %s", [draft["id"]])

    # Návrh možno zmazať; zoznam je zoradený od najnovšieho.
    lst = (await client.get(f"{API}/projects/{p['id']}/diary", headers=owner.headers)).json()
    assert [x["entry_date"] for x in lst] == ["2026-12-18", "2026-12-17"]
    assert (await client.delete(f"{API}/diary/{draft['id']}", headers=foreman.headers)).status_code == 204

    # Audit zachytil podpis.
    with psycopg.connect(TEST_DSN) as conn:
        n = conn.execute("SELECT count(*) FROM core.audit_logs WHERE record_id = %s", [e["id"]]).fetchone()[0]
    assert n >= 3

    # Iná firma nič nevidí.
    rival = Actor(unique_email("dn-rival"))
    await register(client, rival, 6000002)
    assert (await client.get(f"{API}/diary/{e['id']}", headers=rival.headers)).status_code == 404
    assert (await client.post(f"{API}/diary/{e['id']}/addenda", headers=rival.headers, json={"text": "cudzí doplnok"})).status_code == 404


async def test_tasks_roles_and_assignee_rules(client):
    owner = Actor(unique_email("tk-owner"))
    org = await register(client, owner, 6000003)
    oid = org["id"]
    p = await new_project(client, owner, oid, "TK-001")
    p2 = await new_project(client, owner, oid, "TK-002")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    colleague = await invite_and_join(client, owner, oid, "employee", [p["id"]])

    cands = (await client.get(f"{API}/projects/{p['id']}/tasks/assignable", headers=foreman.headers)).json()
    assert {c["user_id"] for c in cands} >= {str(worker.id), str(colleague.id)}
    assert (await client.get(f"{API}/projects/{p['id']}/tasks/assignable", headers=worker.headers)).status_code == 403

    t = await task(client, foreman, p["id"], "Osadiť zárubne 1. NP", assignee_id=str(worker.id), due_date="2026-12-10",
                   priority="high")
    assert t["overdue"] is True and t["assignee_name"] and t["status"] == "open"
    hidden = await task(client, foreman, p["id"], "Úloha pre kolegu", assignee_id=str(colleague.id))
    await task(client, worker, p["id"], "Zamestnanec nezadáva", expect=403)
    await task(client, foreman, p2["id"], "Cudzia stavba", expect=404)
    outsider = Actor(unique_email("tk-out"))
    await task(client, owner, p["id"], "Mimo firmy", assignee_id=str(outsider.id), expect=422)
    await task(client, owner, p["id"], "ab", expect=422)

    # Riešiteľ vidí iba svoje úlohy a mení iba ich stav.
    mine = (await client.get(f"{API}/organizations/{oid}/my-tasks", headers=worker.headers)).json()
    assert [x["id"] for x in mine] == [t["id"]]
    assert {x["id"] for x in (await client.get(f"{API}/projects/{p['id']}/tasks", headers=worker.headers)).json()} == {t["id"]}
    r = await client.patch(f"{API}/tasks/{t['id']}", headers=worker.headers, json={"title": "Prepísaný názov", "version": t["version"]})
    assert r.status_code == 403
    r = await client.patch(f"{API}/tasks/{t['id']}", headers=worker.headers, json={"status": "cancelled", "version": t["version"]})
    assert r.status_code == 403
    r = await client.patch(f"{API}/tasks/{hidden['id']}", headers=worker.headers, json={"status": "done", "version": 1})
    assert r.status_code == 404
    r = await client.patch(f"{API}/tasks/{t['id']}", headers=worker.headers, json={"status": "in_progress", "version": t["version"]})
    assert r.status_code == 200 and r.json()["completed_at"] is None
    t2 = r.json()
    r = await client.patch(f"{API}/tasks/{t['id']}", headers=worker.headers, json={"status": "done", "version": t2["version"]})
    assert r.status_code == 200 and r.json()["completed_at"] and r.json()["overdue"] is False
    done = r.json()
    assert (await client.delete(f"{API}/tasks/{t['id']}", headers=worker.headers)).status_code == 403
    assert (await client.get(f"{API}/organizations/{oid}/my-tasks", headers=worker.headers)).json() == []

    # Vedenie úlohu znovu otvorí (dátum dokončenia sa zmaže) a preradí; pôvodný riešiteľ ju potom nevidí.
    r = await client.patch(f"{API}/tasks/{t['id']}", headers=foreman.headers,
                           json={"status": "open", "assignee_id": str(colleague.id), "version": done["version"]})
    assert r.status_code == 200 and r.json()["completed_at"] is None
    assert (await client.get(f"{API}/projects/{p["id"]}/tasks", headers=worker.headers)).json() == []

    # Otvorené úlohy sú predvolene, uzavreté na požiadanie; zmazanie iba vedenie.
    await client.patch(f"{API}/tasks/{hidden['id']}", headers=foreman.headers, json={"status": "cancelled", "version": hidden["version"]})
    open_ = (await client.get(f"{API}/projects/{p['id']}/tasks", headers=owner.headers)).json()
    all_ = (await client.get(f"{API}/projects/{p['id']}/tasks", headers=owner.headers, params={"include_closed": "true"})).json()
    assert len(open_) == 1 and len(all_) == 2
    assert (await client.delete(f"{API}/tasks/{hidden['id']}", headers=foreman.headers)).status_code == 204

    # Priamo v databáze riešiteľ nezmení názov ani cez SQL.
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, true)", [f'{{"sub": "{colleague.id}"}}'])
        with pytest.raises(psycopg.Error, match="nemenný|iba stav"):
            conn.execute("UPDATE tasks.tasks SET title = 'hack' WHERE id = %s", [t["id"]])


async def test_diary_entry_from_phone_is_not_doubled(client):
    """Záznam napísaný bez signálu: opakované odoslanie vráti ten istý záznam, cudzí záznam za deň ostáva konflikt."""
    owner = Actor(unique_email("dp-owner"), "Ema Offline")
    oid = (await register(client, owner, 6100077))["id"]
    p, other = await new_project(client, owner, oid, "OF-1"), await new_project(client, owner, oid, "OF-2")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])

    async def writable(actor):
        r = await client.get(f"{API}/organizations/{oid}/diary/projects", headers=actor.headers)
        assert r.status_code == 200, r.text
        return {x["name"] for x in r.json()}
    assert await writable(owner) == {p["name"], other["name"]}
    assert await writable(foreman) == {p["name"]}
    assert await writable(worker) == set()

    mine = str(uuid4())
    first = await entry(client, foreman, p["id"], "2026-12-10", id=mine)
    again = await entry(client, foreman, p["id"], "2026-12-10", id=mine)
    assert first["id"] == again["id"] == mine and again["version"] == first["version"]
    await entry(client, foreman, p["id"], "2026-12-10", expect=409, id=str(uuid4()))
    await entry(client, owner, other["id"], "2026-12-11", expect=409, id=mine)   # číslo patrí inej stavbe
    r = await client.get(f"{API}/projects/{p['id']}/diary", headers=foreman.headers)
    assert len(r.json()) == 1
