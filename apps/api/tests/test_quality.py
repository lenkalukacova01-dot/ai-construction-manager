"""Kvalita a BOZP: kontroly zo šablón, nedostatky s overením inou osobou, školenia BOZP ako personálne doklady,
hlásenia udalostí s chránenými údajmi o úraze, prílohy a izolácia medzi stavbami a firmami."""
from datetime import UTC, date, datetime, timedelta

import psycopg
import pytest

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_documents import PDF, key_from_url
from .test_notifications import outbox
from .test_workforce import add_employee

pytestmark = pytest.mark.asyncio
TODAY = date.today()


def links(org_id, kind):
    with psycopg.connect(TEST_DSN) as c:
        return [r[0] for r in c.execute("SELECT link_path FROM core.email_outbox WHERE organization_id = %s AND kind = %s"
                                        " ORDER BY created_at", [org_id, kind]).fetchall()]


async def inspection(client, actor, pid, expect=201, **body):
    payload = {"kind": "structure", "title": "Kontrola výstuže stropu", "inspection_date": str(TODAY), **body}
    r = await client.post(f"{API}/projects/{pid}/inspections", headers=actor.headers, json=payload)
    assert r.status_code == expect, r.text
    return r.json()


async def set_item(client, actor, item, result, note=None, expect=200):
    r = await client.patch(f"{API}/inspection-items/{item['id']}", headers=actor.headers,
                           json={"result": result, "note": note, "version": item["version"]})
    assert r.status_code == expect, r.text
    return r.json()


async def issue(client, actor, pid, expect=201, **body):
    r = await client.post(f"{API}/projects/{pid}/issues", headers=actor.headers,
                          json={"title": "Chýbajúce krytie výstuže", "severity": "high", **body})
    assert r.status_code == expect, r.text
    return r.json()


async def post(client, actor, path, body, expect=200):
    r = await client.post(f"{API}{path}", headers=actor.headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


async def get(client, actor, path, expect=200):
    r = await client.get(f"{API}{path}", headers=actor.headers)
    assert r.status_code == expect, r.text
    return r.json()


# ------------------------------------------------------------ kontroly a nedostatky
async def test_inspection_from_template_creates_issues(client):
    owner = Actor(unique_email("q-owner"))
    org = await register(client, owner, 8700001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "Q-1")
    q = await new_project(client, owner, oid, "Q-2")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    other_site = await invite_and_join(client, owner, oid, "site_manager", [q["id"]])

    # Šablóny spravuje vedenie, majster nie.
    r = await client.post(f"{API}/organizations/{oid}/quality/templates", headers=foreman.headers,
                          json={"name": "Výstuž", "kind": "structure", "items": ["Krytie"]})
    assert r.status_code == 403, r.text
    tpl = await post(client, pm, f"/organizations/{oid}/quality/templates",
                     {"name": "Výstuž stropu", "kind": "structure",
                      "items": ["Krytie výstuže", " ", "Priemery prútov", "Dištančné podložky"]}, expect=201)
    assert tpl["items"] == ["Krytie výstuže", "Priemery prútov", "Dištančné podložky"]
    assert (await get(client, foreman, f"/organizations/{oid}/quality/permissions"))["templates_manage"] is False

    await inspection(client, foreman, p["id"], inspection_date=str(TODAY + timedelta(days=1)), items=["A"], expect=422)  # budúcnosť
    await inspection(client, foreman, p["id"], expect=422)                                                              # bez položiek
    await inspection(client, worker, p["id"], items=["A"], expect=403)                                                  # zamestnanec nie
    await inspection(client, other_site, p["id"], items=["A"], expect=404)                                              # cudzia stavba

    ins = await inspection(client, foreman, p["id"], template_id=tpl["id"], items=["Čistota debnenia"], location="2. NP")
    assert [i["text"] for i in ins["items"]] == ["Krytie výstuže", "Priemery prútov", "Dištančné podložky", "Čistota debnenia"]
    assert ins["can_edit"] is True and ins["status"] == "draft"

    r = await client.post(f"{API}/inspections/{ins['id']}/complete?version={ins['version']}", headers=foreman.headers)
    assert r.status_code == 422                                                                       # nevyhodnotené položky
    items = ins["items"]
    await set_item(client, foreman, items[0], "nok", "Krytie 15 mm namiesto 25 mm")
    await set_item(client, foreman, items[1], "ok")
    await set_item(client, foreman, items[2], "na")
    det = await set_item(client, foreman, items[3], "nok")
    r = await client.post(f"{API}/inspections/{ins['id']}/complete?version={det['version']}", headers=foreman.headers)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["issues_created"] == 2 and res["inspection"]["result"] == "with_issues" and res["inspection"]["can_edit"] is False
    assert all(i["issue_id"] for i in res["inspection"]["items"] if i["result"] == "nok")

    # Uzavretá kontrola je uzamknutá.
    done = res["inspection"]
    await set_item(client, foreman, done["items"][1], "nok", expect=409)
    r = await client.delete(f"{API}/inspections/{ins['id']}", headers=pm.headers)
    assert r.status_code == 409
    r = await client.post(f"{API}/inspections/{ins['id']}/complete?version={done['version']}", headers=foreman.headers)
    assert r.status_code == 409

    pq = await get(client, pm, f"/projects/{p['id']}/quality")
    assert pq["open_issues"] == 2 and pq["can_verify"] is True and len(pq["inspections"]) == 1
    auto = next(i for i in pq["issues"] if i["title"] == "Krytie výstuže")
    assert auto["description"] == "Krytie 15 mm namiesto 25 mm" and auto["location"] == "2. NP"
    assert auto["due_date"] == str(TODAY + timedelta(days=7)) and auto["category"] == "quality"
    await get(client, worker, f"/projects/{p['id']}/quality", expect=403)
    await get(client, other_site, f"/projects/{p['id']}/quality", expect=404)

    # Stav sa nedá prepísať priamo v databáze ani nedostatok zmazať.
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{pm.id}"}}',))
        with pytest.raises((psycopg.errors.RaiseException, psycopg.errors.InsufficientPrivilege)):
            c.execute("UPDATE quality.issues SET status = 'verified' WHERE id = %s", [auto["id"]])
        c.rollback()
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{pm.id}"}}',))
        with pytest.raises((psycopg.errors.RaiseException, psycopg.errors.InsufficientPrivilege)):
            c.execute("DELETE FROM quality.issues WHERE id = %s", [auto["id"]])

    rival = Actor(unique_email("q-rival"))
    await register(client, rival, 8700002)
    await get(client, rival, f"/inspections/{ins['id']}", expect=404)
    await get(client, rival, f"/issues/{auto['id']}", expect=404)


async def test_issue_resolution_and_verification(client):
    owner = Actor(unique_email("qi-owner"))
    org = await register(client, owner, 8700003)
    oid = org["id"]
    p = await new_project(client, owner, oid, "QI-1")
    q = await new_project(client, owner, oid, "QI-2")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    other = await invite_and_join(client, owner, oid, "employee", [q["id"]])
    sub = await invite_and_join(client, owner, oid, "subcontractor", [p["id"]])

    await issue(client, worker, p["id"], expect=403)                                                   # zamestnanec nezapisuje
    await issue(client, foreman, p["id"], responsible_user_id=str(Actor(unique_email("nobody")).id), expect=422)
    iss = await issue(client, foreman, p["id"], responsible_user_id=str(worker.id), due_date=str(TODAY + timedelta(days=3)),
                      corrective_action="Doplniť dištančné podložky", location="Strop 2. NP")
    assert iss["responsible_name"] and iss["can_resolve"] is True and iss["can_verify"] is False

    mails = outbox(oid, "quality_issue")
    assert [m[0] for m in mails] == [str(worker.id)] and "Chýbajúce krytie výstuže" in mails[0][2]
    assert links(oid, "quality_issue") == [f"/quality/issues/{iss['id']}"]

    # Zodpovedná osoba (bez oprávnenia na kvalitu) vidí svoj nedostatok, ostatní zamestnanci nie.
    mine = await get(client, worker, f"/issues/{iss['id']}")
    assert mine["can_resolve"] is True and mine["can_verify"] is False and mine["can_edit"] is False
    ov = await get(client, worker, f"/organizations/{oid}/quality/overview")
    assert [i["id"] for i in ov["my_issues"]] == [iss["id"]]
    await get(client, other, f"/issues/{iss['id']}", expect=404)
    await get(client, sub, f"/issues/{iss['id']}", expect=404)

    # Zodpovedná osoba nemôže meniť zadanie.
    r = await client.patch(f"{API}/issues/{iss['id']}", headers=worker.headers, json={"severity": "low", "version": mine["version"]})
    assert r.status_code in (403, 404), r.text

    await post(client, worker, f"/issues/{iss['id']}/resolve", {"note": "ok", "version": mine["version"]}, expect=422)
    await post(client, other, f"/issues/{iss['id']}/resolve", {"note": "Hotovo, podložky doplnené.", "version": mine["version"]},
               expect=404)
    res = await post(client, worker, f"/issues/{iss['id']}/resolve",
                     {"note": "Podložky doplnené, krytie 25 mm.", "version": mine["version"]})
    assert res["status"] == "resolved" and res["can_resolve"] is False
    await post(client, worker, f"/issues/{iss['id']}/resolve", {"note": "Znova", "version": res["version"]}, expect=409)

    # Majster nemá overovanie; stavbyvedúci vráti s dôvodom.
    await post(client, foreman, f"/issues/{iss['id']}/verify", {"accept": True, "version": res["version"]}, expect=403)
    await post(client, site, f"/issues/{iss['id']}/verify", {"accept": False, "version": res["version"]}, expect=422)
    back = await post(client, site, f"/issues/{iss['id']}/verify",
                      {"accept": False, "reason": "Krytie na okraji stále 15 mm.", "version": res["version"]})
    assert back["status"] == "open" and back["reopen_count"] == 1 and back["reopen_reason"] == "Krytie na okraji stále 15 mm."
    reopen = [m for m in outbox(oid, "quality_issue") if m[2].startswith("Nedostatok vrátený")]
    assert [m[0] for m in reopen] == [str(worker.id)] and "stále 15 mm" in reopen[0][3]

    # Ak odstránenie nahlási stavbyvedúci sám, musí ho overiť niekto iný.
    res2 = await post(client, site, f"/issues/{iss['id']}/resolve", {"note": "Opravené aj na okraji.", "version": back["version"]})
    assert res2["can_verify"] is False
    await post(client, site, f"/issues/{iss['id']}/verify", {"accept": True, "version": res2["version"]}, expect=403)
    ok = await post(client, pm, f"/issues/{iss['id']}/verify", {"accept": True, "version": res2["version"]})
    assert ok["status"] == "verified" and ok["verified_by_name"]
    await post(client, pm, f"/issues/{iss['id']}/cancel", {"reason": "Omyl", "version": ok["version"]}, expect=409)
    r = await client.patch(f"{API}/issues/{iss['id']}", headers=pm.headers, json={"title": "Nové", "version": ok["version"]})
    assert r.status_code == 409

    # Zrušenie: iba s dôvodom a s oprávnením na overovanie.
    i2 = await issue(client, foreman, p["id"], title="Duplicitný záznam")
    await post(client, foreman, f"/issues/{i2['id']}/cancel", {"reason": "Duplicita", "version": i2["version"]}, expect=403)
    await post(client, pm, f"/issues/{i2['id']}/cancel", {"reason": "x", "version": i2["version"]}, expect=422)
    c2 = await post(client, pm, f"/issues/{i2['id']}/cancel", {"reason": "Duplicita k inému záznamu", "version": i2["version"]})
    assert c2["status"] == "cancelled"

    # Zmena zodpovednej osoby pošle e-mail novej osobe (sebe nie); konflikt verzií.
    i3 = await issue(client, foreman, p["id"], title="Poškodená izolácia")
    r = await client.patch(f"{API}/issues/{i3['id']}", headers=foreman.headers,
                           json={"responsible_user_id": str(site.id), "version": i3["version"]})
    assert r.status_code == 200, r.text
    r = await client.patch(f"{API}/issues/{i3['id']}", headers=foreman.headers, json={"title": "Iné", "version": i3["version"]})
    assert r.status_code == 409
    assert str(site.id) in [m[0] for m in outbox(oid, "quality_issue")]

    ov = await get(client, pm, f"/organizations/{oid}/quality/overview")
    assert ov["open_issues"] == 1 and ov["waiting_verification"] == 0


# ------------------------------------------------------------ BOZP
async def test_safety_trainings_and_incidents(client):
    owner = Actor(unique_email("bz-owner"))
    org = await register(client, owner, 8700004)
    oid = org["id"]
    p = await new_project(client, owner, oid, "BZ-1")
    q = await new_project(client, owner, oid, "BZ-2")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    hr = await invite_and_join(client, owner, oid, "hr")
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    colleague = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    other_site = await invite_and_join(client, owner, oid, "site_manager", [q["id"]])
    emp = await add_employee(client, owner, oid, "Ján", "Tesár", worker)
    emp2 = await add_employee(client, owner, oid, "Fero", "Železiar")

    # Školenie: iba stavbyvedenie, účastníci dostanú personálny doklad s platnosťou.
    body = {"training_date": str(TODAY), "topic": "Práce vo výškach", "trainer": "Ing. Bezpečný", "employee_ids": [emp["id"], emp2["id"]],
            "valid_until": str(TODAY + timedelta(days=365))}
    await post(client, foreman, f"/projects/{p['id']}/safety-trainings", body, expect=403)
    await post(client, site, f"/projects/{p['id']}/safety-trainings", {**body, "training_date": str(TODAY + timedelta(days=2)),
                                                                       "valid_until": str(TODAY + timedelta(days=400))}, expect=422)
    await post(client, site, f"/projects/{p['id']}/safety-trainings", {**body, "valid_until": str(TODAY)}, expect=422)
    tr = await post(client, site, f"/projects/{p['id']}/safety-trainings", body, expect=201)
    assert sorted(a["name"] for a in tr["attendees"]) == ["Tesár Ján", "Železiar Fero"]
    docs = (await client.get(f"{API}/employees/{emp['id']}/documents", headers=worker.headers)).json()["items"]
    assert [(d["doc_type"], d["valid_until"]) for d in docs] == [("bozp_training", str(TODAY + timedelta(days=365)))]
    assert "BZ-1" in docs[0]["title"]

    rival = Actor(unique_email("bz-rival"))
    rorg = await register(client, rival, 8700005)
    remp = await add_employee(client, rival, rorg["id"], "Cudzí", "Pracovník")
    await post(client, site, f"/projects/{p['id']}/safety-trainings", {**body, "employee_ids": [remp["id"]]}, expect=422)

    # Hlásenie úrazu zamestnancom.
    when = datetime.now(UTC) - timedelta(hours=2)
    inc_body = {"kind": "injury", "occurred_at": when.isoformat(), "description": "Pošmyknutie na rebríku pri montáži",
                "severity": "high", "location": "Lešenie sever", "injured_employee_id": emp["id"],
                "injury_description": "Pomliaždenie ľavého zápästia"}
    await post(client, worker, f"/projects/{p['id']}/safety-incidents",
               {**inc_body, "occurred_at": (datetime.now(UTC) + timedelta(hours=3)).isoformat()}, expect=422)
    await post(client, worker, f"/projects/{p['id']}/safety-incidents", {**inc_body, "kind": "hazard"}, expect=422)
    await post(client, worker, f"/projects/{p['id']}/safety-incidents", {**inc_body, "injured_employee_id": remp["id"]}, expect=422)
    await post(client, other_site, f"/projects/{p['id']}/safety-incidents", inc_body, expect=404)
    inc = await post(client, worker, f"/projects/{p['id']}/safety-incidents", inc_body, expect=201)
    assert inc["injury_visible"] is True and inc["injury_description"] == "Pomliaždenie ľavého zápästia"
    assert inc["can_close"] is False and inc["can_attach"] is True

    # E-mail ide stavbyvedeniu (safety.manage), bez osobných údajov o zranení.
    mails = outbox(oid, "safety_report")
    assert sorted(m[0] for m in mails) == sorted([str(pm.id), str(site.id), str(owner.id)])
    assert all("zápästia" not in m[3] and "Tesár" not in m[3] for m in mails)
    assert set(links(oid, "safety_report")) == {f"/quality/incidents/{inc['id']}"}

    # Údaje o zranení: nahlasovateľ, PM a personalista áno; majster a stavbyvedúci nie.
    for actor, visible in ((pm, True), (hr, True), (foreman, False), (site, False)):
        d = await get(client, actor, f"/safety-incidents/{inc['id']}")
        assert d["injury_visible"] is visible, actor.email
        assert (d["injury_description"] is not None) is visible
    await get(client, colleague, f"/safety-incidents/{inc['id']}", expect=404)                     # cudzie hlásenie nevidí
    await get(client, other_site, f"/safety-incidents/{inc['id']}", expect=404)
    await get(client, rival, f"/safety-incidents/{inc['id']}", expect=404)
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{pm.id}"}}',))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT injury_description FROM quality.safety_incidents")

    # Prehľad stavby: zamestnanec vidí iba vlastné hlásenia a žiadne školenia.
    own = await post(client, colleague, f"/projects/{p['id']}/safety-incidents",
                     {"kind": "hazard", "occurred_at": when.isoformat(), "description": "Nezakrytý otvor v strope 3. NP"}, expect=201)
    ps = await get(client, colleague, f"/projects/{p['id']}/safety")
    assert [i["id"] for i in ps["incidents"]] == [own["id"]] and ps["trainings"] == [] and ps["can_manage"] is False
    ps = await get(client, site, f"/projects/{p['id']}/safety")
    assert ps["open_incidents"] == 2 and len(ps["trainings"]) == 1 and ps["can_manage"] is True

    # Uzavretie: iba stavbyvedenie, s opatrením; potom uzamknuté.
    await post(client, foreman, f"/safety-incidents/{own['id']}/close", {"measure": "Zakryté", "version": own["version"]}, expect=403)
    await post(client, site, f"/safety-incidents/{own['id']}/close", {"measure": "x", "version": own["version"]}, expect=422)
    cl = await post(client, site, f"/safety-incidents/{own['id']}/close",
                    {"measure": "Otvor zakrytý fošňami a označený.", "version": own["version"]})
    assert cl["status"] == "closed" and cl["closed_by_name"]
    r = await client.patch(f"{API}/safety-incidents/{own['id']}", headers=site.headers,
                           json={"description": "Zmenený popis udalosti", "version": cl["version"]})
    assert r.status_code == 409


async def test_quality_attachments(client, s3):
    owner = Actor(unique_email("qa-owner"))
    org = await register(client, owner, 8700006)
    oid = org["id"]
    p = await new_project(client, owner, oid, "QA-1")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    colleague = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    iss = await issue(client, foreman, p["id"], responsible_user_id=str(worker.id))

    up = {"file_name": "foto.jpg", "mime_type": "image/jpeg", "size_bytes": len(PDF)}
    await post(client, foreman, f"/issues/{iss['id']}/attachments", {**up, "mime_type": "application/zip"}, expect=422)
    await post(client, colleague, f"/issues/{iss['id']}/attachments", up, expect=404)
    t = await post(client, worker, f"/issues/{iss['id']}/attachments", up, expect=201)       # zodpovedná osoba môže
    assert f"/org/{oid}/" in t["upload_url"]
    r = await client.post(f"{API}/quality-attachments/{t['file_id']}/complete", headers=worker.headers)
    assert r.status_code == 409                                                                  # ešte nenahraté
    s3.put_object(Bucket="acm-test", Key=key_from_url(t["upload_url"]), Body=PDF, ContentType="image/jpeg")
    r = await client.post(f"{API}/quality-attachments/{t['file_id']}/complete", headers=foreman.headers)
    assert r.status_code == 404                                                                  # dokončí iba autor
    r = await client.post(f"{API}/quality-attachments/{t['file_id']}/complete", headers=worker.headers)
    assert r.status_code == 200, r.text
    d = await get(client, foreman, f"/issues/{iss['id']}")
    assert [a["file_name"] for a in d["attachments"]] == ["foto.jpg"]
    link = await get(client, foreman, f"/quality-attachments/{t['file_id']}/download")
    assert "X-Amz-Signature" in link["url"]
    await get(client, colleague, f"/quality-attachments/{t['file_id']}/download", expect=404)

    bad = await post(client, foreman, f"/issues/{iss['id']}/attachments", {**up, "size_bytes": len(PDF) + 5}, expect=201)
    s3.put_object(Bucket="acm-test", Key=key_from_url(bad["upload_url"]), Body=PDF, ContentType="image/jpeg")
    r = await client.post(f"{API}/quality-attachments/{bad['file_id']}/complete", headers=foreman.headers)
    assert r.status_code == 422
    assert len((await get(client, foreman, f"/issues/{iss['id']}"))["attachments"]) == 1

    # Fotka k vlastnému hláseniu BOZP.
    inc = await post(client, colleague, f"/projects/{p['id']}/safety-incidents",
                     {"kind": "ppe_violation", "occurred_at": datetime.now(UTC).isoformat(), "description": "Práca bez prilby na lešení"},
                     expect=201)
    t2 = await post(client, colleague, f"/safety-incidents/{inc['id']}/attachments", up, expect=201)
    await post(client, worker, f"/safety-incidents/{inc['id']}/attachments", up, expect=404)
    s3.put_object(Bucket="acm-test", Key=key_from_url(t2["upload_url"]), Body=PDF, ContentType="image/jpeg")
    r = await client.post(f"{API}/quality-attachments/{t2['file_id']}/complete", headers=colleague.headers)
    assert r.status_code == 200, r.text
    assert len((await get(client, colleague, f"/safety-incidents/{inc['id']}"))["attachments"]) == 1

    rival = Actor(unique_email("qa-rival"))
    await register(client, rival, 8700007)
    await get(client, rival, f"/quality-attachments/{t['file_id']}/download", expect=404)
