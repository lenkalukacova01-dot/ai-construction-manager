"""Etapa 46: zmenový list na podpis objednávateľovi, nedostatok subdodávateľovi, report stavby, výkaz hodín a oznámenie o preložení."""

import io
from datetime import timedelta

import psycopg
import pytest
from pypdf import PdfReader

from .conftest import TEST_DSN, Actor, signature_png, unique_email
from .test_changes import _co, _decide, _submit
from .test_core_flows import API, invite_and_join, new_project, register
from .test_outbound import TODAY, db, inbox, mail, opts, send  # noqa: F401 – mail je fixture
from .test_procurement import supplier
from .test_quality import issue
from .test_workforce import add_employee, decide, log, set_rate, submit


def text(content):
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(content)).pages)


async def setup(client, tag, ico, **project):
    owner = Actor(unique_email(f"od-{tag}"), "Lena Majiteľka")
    oid = (await register(client, owner, ico))["id"]
    pid = (await new_project(client, owner, oid, f"OD-{tag}", **project))["id"]
    pm = await invite_and_join(client, owner, oid, "project_manager", [pid])
    worker = await invite_and_join(client, owner, oid, "employee", [pid])
    rival = Actor(unique_email(f"od-r-{tag}"))
    await register(client, rival, ico + 1)
    return owner, oid, pid, pm, worker, rival


def public(r):
    return f"{API}/public/documents/{r['url'].rsplit('/', 1)[1]}"


async def test_change_order_signed_by_client(client, mail):  # noqa: F811
    owner, oid, pid, pm, worker, rival = await setup(client, "zl", 9460001, client_name="Obec Lehota")
    r = await client.post(
        f"{API}/organizations/{oid}/contacts",
        headers=owner.headers,
        json={"project_id": pid, "name": "Eva Starostka", "email": "eva@lehota.sk"},
    )
    assert r.status_code == 201
    co = await _co(
        client,
        pm,
        pid,
        "Zateplenie sokla",
        [{"description": "Doska XPS", "unit": "m2", "quantity": "10", "unit_price": "25", "unit_cost": "17"}],
    )
    await opts(client, pm, "change_order", co["id"], 409)  # návrh ani neschválený list von nejde
    co = await _submit(client, pm, co)
    await opts(client, pm, "change_order", co["id"], 409)
    while co["status"] == "submitted":
        r = await _decide(client, owner, co)
        assert r.status_code == 200, r.text
        co = r.json()
    await opts(client, worker, "change_order", co["id"], 404)
    await opts(client, rival, "change_order", co["id"], 404)
    o = await opts(client, pm, "change_order", co["id"])
    assert o["recipients"][0]["email"] == "eva@lehota.sk" and o["has_pdf"] and o["has_link"] and o["short_message"].isascii()
    mail.clear()
    r = await send(client, pm, "change_order", co["id"], channel="email", to="eva@lehota.sk")
    assert r["status"] == "queued"
    pdf = next(mail[0].iter_attachments()).get_content()
    assert "Zateplenie sokla" in text(pdf) and "17,00" not in text(pdf)  # interný náklad v PDF nie je
    url = public(r)
    d = (await client.get(url)).json()
    assert d["type"] == "change_order" and d["can_respond"] and not d["cancelled"]

    ok = {"response": "approved", "name": "Eva Starostka", "signature": signature_png(), "note": "Súhlasím."}
    assert (await client.post(f"{url}/answer", json={**ok, "signature": None})).status_code == 422
    assert (await client.post(f"{url}/answer", json={**ok, "signature": signature_png(strokes=False)})).status_code == 422
    assert (await client.post(f"{url}/answer", json={"response": "rejected", "name": "Eva"})).status_code == 422
    assert (await client.post(f"{url}/answer", json={"response": "done", "name": "Eva"})).status_code == 422
    assert (await client.post(f"{url}/respond", json={"delivery_date": str(TODAY), "name": "Eva"})).status_code == 409
    assert (await client.post(f"{API}/public/documents/{'0' * 64}/answer", json=ok)).status_code == 410
    r = await client.post(f"{url}/answer", json=ok)
    assert r.status_code == 200 and r.json()["response"] == "approved" and not r.json()["can_respond"], r.text
    assert (await client.post(f"{url}/answer", json=ok)).status_code == 409
    assert inbox(pm, "change_response") == ["Objednávateľ schválil: ZL-01 Zateplenie sokla"]
    h = (await opts(client, pm, "change_order", co["id"]))["history"][0]
    assert h["response"] == "approved" and h["signed"] and h["response_name"] == "Eva Starostka"
    r = await client.get(f"{API}/change-orders/{co['id']}/pdf", headers=pm.headers)
    assert "Súhlas objednávateľa" in text(r.content) and "Eva Starostka" in text(r.content)

    # Podpis je doklad: nezmaže ho ani údržba, ani priamy zásah. Zamietnutie na ďalšom odkaze ho neprepíše.
    db("UPDATE outbound.documents SET expires_at = now() - interval '3 years' WHERE subject_id = %s", [co["id"]])
    db("SELECT outbound.run_daily(%s)", [TODAY], role="service_role")
    assert db("SELECT response_signature IS NOT NULL, content IS NULL FROM outbound.documents WHERE subject_id = %s", [co["id"]]) == [
        (True, True)
    ]
    r = await send(client, pm, "change_order", co["id"], channel="link")
    r = await client.post(f"{public(r)}/answer", json={"response": "rejected", "name": "Investor", "note": "Príliš drahé."})
    assert r.status_code == 200 and r.json()["response"] == "rejected"
    assert inbox(pm, "change_response")[-1].startswith("Objednávateľ zamietol")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE anon")
        c.execute("SELECT * FROM outbound.change_consent(%s)", [co["id"]])


async def test_issue_to_subcontractor(client):
    owner, oid, pid, pm, worker, rival = await setup(client, "ne", 9460003)
    s = await supplier(client, owner, oid, email="majster@fasady.sk", phone="0905 222 333")
    i = await issue(client, pm, pid, responsible_supplier_id=s["id"], due_date=str(TODAY + timedelta(days=3)), location="1. NP")
    await opts(client, rival, "quality_issue", i["id"], 404)
    o = await opts(client, pm, "quality_issue", i["id"])
    assert o["recipients"][0]["phone"] == "0905 222 333" and "Chybajuce krytie" in o["short_message"]
    r = await send(client, pm, "quality_issue", i["id"], channel="sms", to="0905 222 333")
    pdf = text((await client.get(f"{public(r)}/pdf")).content)
    assert "Chýbajúce krytie výstuže" in pdf and "1. NP" in pdf
    late = {"response": "other_date", "name": "Ján Majster", "due": str(TODAY - timedelta(days=1))}
    assert (await client.post(f"{public(r)}/answer", json=late)).status_code == 422
    assert (await client.post(f"{public(r)}/answer", json={**late, "response": "approved"})).status_code == 422
    due = TODAY + timedelta(days=6)
    a = await client.post(f"{public(r)}/answer", json={**late, "due": str(due)})
    assert a.status_code == 200 and a.json()["response_date"] == str(due), a.text
    r = await send(client, pm, "quality_issue", i["id"], channel="link")
    assert (await client.post(f"{public(r)}/answer", json={"response": "done", "name": "Ján Majster"})).status_code == 200
    assert [x.split(":")[0] for x in inbox(pm, "quality_response")] == ["Subdodávateľ navrhol termín", "Subdodávateľ hlási odstránenie"]
    now = (await client.get(f"{API}/issues/{i['id']}", headers=pm.headers)).json()
    assert now["status"] == "open"  # stav mení iba firma
    r = await client.post(f"{API}/issues/{i['id']}/resolve", headers=pm.headers, json={"version": now["version"], "note": "Hotovo"})
    assert r.status_code == 200
    await opts(client, pm, "quality_issue", i["id"], 409)


async def test_project_report_without_prices(client):
    owner, oid, pid, pm, worker, rival = await setup(client, "re", 9460005, contract_value="98765.00")
    await opts(client, worker, "project_report", pid, 403)
    await opts(client, rival, "project_report", pid, 404)
    r = await send(client, owner, "project_report", pid, channel="link")
    pdf = text((await client.get(f"{public(r)}/pdf")).content)
    assert "Report stavby" in pdf and "Harmonogram" in pdf
    for secret in ("98 765", "Zmluvná cena", "Ekonomika", "Faktúry", "Nezahrnuté"):
        assert secret not in pdf
    assert (await client.get(public(r))).json()["can_respond"] is False
    assert (await client.post(f"{public(r)}/answer", json={"response": "done", "name": "Ján"})).status_code == 409


async def test_timesheet_and_transfer(client):
    owner, oid, pid, pm, worker, rival = await setup(client, "hr", 9460007)
    b = await new_project(client, owner, oid, "OD-B", site_address="Hlavná 5, Nitra")
    e = await add_employee(client, owner, oid, "Peter", "Murár")
    db(
        "INSERT INTO workforce.employee_cards (organization_id, employee_id, phone, email)"
        " VALUES (%s, %s, '0905 444 555', 'peter@murar.sk')",
        [oid, e["id"]],
    )
    await set_rate(client, owner, e["id"], "20")
    day = TODAY.replace(day=1) - timedelta(days=1)
    period = f"{day:%Y-%m}"
    t1 = await log(client, owner, pid, e["id"], str(day), "7.5")
    await submit(client, owner, [t1["id"]])
    await decide(client, pm, [t1["id"]])
    await opts(client, worker, "timesheet", e["id"], 404)
    await opts(client, rival, "timesheet", e["id"], 404)
    r = await client.get(f"{API}/send/timesheet/{e['id']}", headers=owner.headers, params={"period": period})
    o = r.json()
    assert r.status_code == 200 and o["recipients"][0]["phone"] == "0905 444 555" and f"{day:%m/%Y}" in o["subject"]
    assert (await client.get(f"{API}/send/timesheet/{e['id']}", headers=owner.headers, params={"period": "2026-13"})).status_code == 422
    await send(client, owner, "timesheet", e["id"], 409, channel="link", period="2020-01")  # bez hodín niet čo poslať
    r = await send(client, owner, "timesheet", e["id"], channel="link", period=period)
    pdf = text((await client.get(f"{public(r)}/pdf")).content)
    assert "Peter Murár" in pdf and "7,50" in pdf and "€" not in pdf and "EUR" not in pdf

    tid = db(
        "INSERT INTO attendance.transfer_requests (organization_id, employee_id, from_project_id, to_project_id, starts_on)"
        " VALUES (%s, %s, %s, %s, %s) RETURNING id",
        [oid, e["id"], pid, b["id"], TODAY],
    )[0][0]
    await opts(client, owner, "transfer", tid, 409)  # neschválené sa neoznamuje
    db("UPDATE attendance.transfer_requests SET status = 'approved', decided_at = now() WHERE id = %s", [tid])
    await opts(client, worker, "transfer", tid, 404)
    o = await opts(client, owner, "transfer", tid)
    assert not o["has_link"] and not o["has_pdf"] and "Hlavna 5, Nitra" in o["short_message"]
    await send(client, owner, "transfer", tid, 422, channel="link")
    r = await send(client, owner, "transfer", tid, channel="sms", to="0905 444 555", message=o["short_message"])
    assert r["url"] == "" and r["text"] == o["short_message"] and "http" not in r["link"]
    assert (await opts(client, owner, "transfer", tid))["history"][0]["channel"] == "sms"
