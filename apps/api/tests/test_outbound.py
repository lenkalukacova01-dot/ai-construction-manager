"""Etapa 43: kontakty, tlačidlo Poslať, zdieľané PDF, potvrdenie termínu dodávateľom, nové upozornenia, Čaká na mňa a exporty."""

import io
import zipfile
from datetime import date, timedelta
from urllib.parse import unquote

import psycopg
import pytest
from openpyxl import load_workbook

from app import mailer, pay_by_square
from app.config import get_settings

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_diary_tasks import entry, task
from .test_finance import add_line, approve_inv, new_invoice, pay
from .test_procurement import L, act, get, order, supplier

TODAY = date.today()
REFERENCE = "0005E00042KNTO3G7BGL5FF223FHE471Q061C1DN5LMUR96MS4LMA3ETHUD8JR443EFT93RJ4IL5I49UEF5EG5MPEUORVVJQINPDK09JSSH1OQBFHNVVVJG14000"


def db(query, params=(), role=None):
    with psycopg.connect(TEST_DSN) as c:
        if role:
            c.execute(f"SET ROLE {role}")
        cur = c.execute(query, params)
        return cur.fetchall() if cur.description else None


def daily(day=TODAY):
    db("SELECT outbound.run_daily(%s)", [day], role="service_role")


def inbox(user, kind):
    return [r[0] for r in db("SELECT title FROM core.inbox WHERE user_id = %s AND kind = %s ORDER BY created_at", [user.id, kind])]


async def opts(client, actor, kind, sid, expect=200):
    r = await client.get(f"{API}/send/{kind}/{sid}", headers=actor.headers)
    assert r.status_code == expect, r.text
    return r.json()


async def send(client, actor, kind, sid, expect=200, **body):
    r = await client.post(f"{API}/send/{kind}/{sid}", headers=actor.headers, json={"message": "Dobrý deň, posielame.", **body})
    assert r.status_code == expect, r.text
    return r.json()


@pytest.fixture
def mail(monkeypatch):
    """Firemná pošta je nastavená; namiesto siete sa správy zachytia."""
    s = get_settings()
    for k, v in {
        "smtp_host": "smtp.test",
        "smtp_from": "ACM <info@firma.sk>",
        "smtp_username": "info@firma.sk",
        "smtp_password": "x",
    }.items():
        monkeypatch.setattr(s, k, v)
    db("UPDATE core.email_outbox SET status = 'skipped' WHERE status = 'pending'")
    box = []

    async def fake(messages):
        box.extend(messages)
        return [None] * len(messages)

    monkeypatch.setattr(mailer, "send_batch", fake)
    return box


async def issued(client, actor, pid, due=TODAY + timedelta(days=14), issue=TODAY):
    inv = await new_invoice(
        client, actor, pid, "issued", partner_name="Investor a.s.", issue_date=str(issue), tax_point_date=str(issue), due_date=str(due)
    )
    await add_line(client, actor, inv["id"], "1", "100")
    return await approve_inv(client, actor, inv["id"])


# ------------------------------------------------------------ PAY by square
def test_pay_by_square_known_code():
    code = pay_by_square.encode(
        amount=10,
        currency="EUR",
        iban="SK7700000000000000000000",
        swift="FIOZSKBAXXX",
        due=date(2020, 1, 30),
        variable_symbol="11",
        note="test",
        beneficiary="Foo",
    )
    # Referenčný kód nezávislej knižnice pay-by-square 0.2.0 (PyPI) pre rovnaké údaje.
    assert code == REFERENCE


def test_mailer_waits_for_password(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.test")
    monkeypatch.setattr(s, "smtp_from", "info@firma.sk")
    monkeypatch.setattr(s, "smtp_username", "info@firma.sk")
    monkeypatch.setattr(s, "smtp_password", None)
    assert not mailer.configured()
    monkeypatch.setattr(s, "smtp_password", "x")
    assert mailer.configured()


# ------------------------------------------------------------ kontakty a faktúra
async def test_contacts_and_invoice_sending(client, mail):
    owner = Actor(unique_email("ob-owner"), "Lena Majiteľka")
    oid = (await register(client, owner, 9400001))["id"]
    p = await new_project(client, owner, oid, "OB-1")
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    acc = await invite_and_join(client, owner, oid, "accountant")
    rival = Actor(unique_email("ob-rival"))
    await register(client, rival, 9400002)
    url = f"{API}/organizations/{oid}/contacts"
    assert (await client.post(url, headers=owner.headers, json={"name": "Bez spojenia"})).status_code == 422
    c = (
        await client.post(url, headers=owner.headers, json={"project_id": p["id"], "name": "Ján Investor", "email": "jan@investor.sk"})
    ).json()
    assert (await client.post(url, headers=worker.headers, json={"name": "Nesmie", "phone": "0905123456"})).status_code == 403
    assert (await client.get(url, headers=rival.headers)).status_code == 404
    assert (await client.get(url, headers=worker.headers, params={"project_id": p["id"]})).json() == {"items": [], "can_manage": False}
    r = await client.put(
        f"{API}/contacts/{c['id']}",
        headers=owner.headers,
        json={**{k: c[k] for k in ("name", "email", "version")}, "phone": "0905 111 222"},
    )
    assert r.status_code == 200 and r.json()["phone"] == "0905 111 222"
    assert (
        await client.put(f"{API}/contacts/{c['id']}", headers=owner.headers, json={"name": "Starý", "phone": "0905111222", "version": 1})
    ).status_code == 409
    assert (await client.delete(f"{API}/contacts/{c['id']}", headers=rival.headers)).status_code == 404

    draft = await new_invoice(client, owner, p["id"], "issued", partner_name="Investor a.s.")
    await opts(client, owner, "invoice", draft["id"], 409)  # návrh sa neposiela
    inv = await issued(client, owner, p["id"])
    await opts(client, worker, "invoice", inv["id"], 404)
    await opts(client, rival, "invoice", inv["id"], 404)
    o = await opts(client, acc, "invoice", inv["id"])
    assert o["recipients"][0] == {"name": "Ján Investor", "email": "jan@investor.sk", "phone": "0905 111 222"}
    assert o["company_mail"] and inv["number"] in o["message"] and o["short_message"].isascii() and o["history"] == []

    # E-mail odíde hneď po odpovedi, pod menom firmy, s PDF v prílohe a odpoveďou odosielateľovi.
    mail.clear()
    r = await send(
        client, owner, "invoice", inv["id"], channel="email", to="Novy@Odberatel.sk", name="Nový", save_contact=True, subject="Vaša faktúra"
    )
    assert r["status"] == "queued" and len(mail) == 1
    m = mail[0]
    assert m["To"] == "novy@odberatel.sk" and m["From"] == '"Stavby s.r.o." <info@firma.sk>' and m["Reply-To"] == owner.email
    att = next(m.iter_attachments())
    assert att.get_filename() == f"faktura-{inv['number']}.pdf" and att.get_content()[:5] == b"%PDF-"
    assert r["url"] in m.get_body().get_content()
    row = db("SELECT status, link_path FROM core.email_outbox WHERE kind = 'outbound_invoice' AND organization_id = %s", [oid])
    assert row == [("sent", None)]  # token po odoslaní vo fronte neostane
    o = await opts(client, owner, "invoice", inv["id"])
    assert o["history"][0]["email_status"] == "sent" and o["history"][0]["sent_by"] == "Lena Majiteľka"
    assert "Novy@odberatel.sk".lower() in {(x["email"] or "").lower() for x in o["recipients"]}

    # SMS a WhatsApp iba predvyplní; odkaz otvorí PDF bez prihlásenia.
    r = await send(client, owner, "invoice", inv["id"], channel="sms", to="0905 123 456")
    assert r["link"].startswith("sms:+421905123456?&body=") and r["url"] in unquote(r["link"]) and r["qr"].startswith("data:image/svg")
    assert (await send(client, owner, "invoice", inv["id"], channel="whatsapp", to="0905123456"))["link"].startswith(
        "https://wa.me/421905123456?text="
    )
    await send(client, owner, "invoice", inv["id"], 422, channel="sms", to="123")
    await send(client, owner, "invoice", inv["id"], 422, channel="email", to="nie je adresa")
    token = r["url"].rsplit("/", 1)[1]
    pub = (await client.get(f"{API}/public/documents/{token}")).json()
    assert pub["organization"] == "Stavby s.r.o." and pub["can_respond"] is False and pub["cancelled"] is False
    pdf = await client.get(f"{API}/public/documents/{token}/pdf")
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
    assert (await client.get(f"{API}/public/documents/{'0' * 64}")).status_code == 410
    assert (
        await client.post(f"{API}/public/documents/{token}/respond", json={"delivery_date": str(TODAY), "name": "Ján"})
    ).status_code == 409
    assert db("SELECT count(*) FROM outbound.documents WHERE encode(token_hash, 'hex') = %s", [token]) == [(0,)]  # iba odtlačok
    await client.post(f"{API}/invoices/{inv['id']}/cancel", headers=owner.headers, json={"reason": "omyl v sume"})
    assert (await client.get(f"{API}/public/documents/{token}")).json()["cancelled"] is True
    db("UPDATE outbound.documents SET expires_at = now() - interval '1 minute' WHERE subject_id = %s", [inv["id"]])
    assert (await client.get(f"{API}/public/documents/{token}/pdf")).status_code == 410
    daily()
    assert db("SELECT count(*) FROM outbound.documents WHERE subject_id = %s AND content IS NOT NULL", [inv["id"]]) == [(0,)]


async def test_daily_external_limit(client, mail):
    owner = Actor(unique_email("ob-limit"))
    oid = (await register(client, owner, 9400003))["id"]
    p = await new_project(client, owner, oid, "OB-L")
    inv = await issued(client, owner, p["id"])
    db(
        "INSERT INTO core.email_outbox (organization_id, to_email, kind, subject, body, dedup_key, status)"
        " SELECT %s, 'a@b.sk', 'markup_share', 's', 'b', 'lim:' || %s || g, 'sent' FROM generate_series(1, 100) g",
        [oid, oid],
    )
    await send(client, owner, "invoice", inv["id"], 429, channel="email", to="x@y.sk")
    await send(client, owner, "invoice", inv["id"], channel="link")


# ------------------------------------------------------------ objednávka: PDF, potvrdenie termínu
async def test_order_pdf_and_supplier_confirmation(client):
    owner = Actor(unique_email("ob-po"))
    oid = (await register(client, owner, 9400004))["id"]
    p = await new_project(client, owner, oid, "OB-2")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    s = await supplier(client, owner, oid, email="obchod@stavmat.sk", phone="0905 222 333")
    due = TODAY + timedelta(days=10)
    po = await order(client, pm, p["id"], s["id"], [L("Betón C25/30", "12.5", "98")], delivery_date=str(due))
    await opts(client, pm, "purchase_order", po["id"], 409)
    await act(client, pm, po["id"], "submit")
    await act(client, owner, po["id"], "decide", approve=True)
    po = await get(client, pm, po["id"])
    r = await client.get(f"{API}/purchase-orders/{po['id']}/pdf", headers=pm.headers)
    assert r.status_code == 200 and r.content[:5] == b"%PDF-" and po["number"] in r.headers["content-disposition"]
    o = await opts(client, pm, "purchase_order", po["id"])
    assert o["recipients"][0]["phone"] == "0905 222 333" and not o["company_mail"]
    r = await send(client, pm, "purchase_order", po["id"], channel="email", to="obchod@stavmat.sk")  # bez firemnej pošty: vlastný program
    assert r["status"] == "open" and r["link"].startswith("mailto:obchod@stavmat.sk?")
    url = f"{API}/public/documents/{r['url'].rsplit('/', 1)[1]}"
    assert (await client.get(url)).json()["can_respond"] is True
    assert (await client.post(f"{url}/respond", json={"delivery_date": str(TODAY - timedelta(days=1)), "name": "Ján"})).status_code == 422
    r = await client.post(
        f"{url}/respond", json={"delivery_date": str(due + timedelta(days=2)), "name": "Ján Predajca", "note": "Skôr nemáme."}
    )
    assert r.status_code == 200 and r.json()["response"] == "other_date" and r.json()["can_respond"] is False
    assert (await client.post(f"{url}/respond", json={"delivery_date": str(due), "name": "Ján"})).status_code == 409
    assert inbox(pm, "order_response") == [f"Dodávateľ navrhuje iný termín: {po['number']}"]
    h = (await opts(client, pm, "purchase_order", po["id"]))["history"][0]
    assert h["response_note"] == "Skôr nemáme." and h["response_date"] == str(due + timedelta(days=2))
    assert (await get(client, pm, po["id"]))["delivery_date"] == str(due)  # objednávku mení iba firma


# ------------------------------------------------------------ pozvánka a denník: token pozná iba ten, kto odkaz vytvoril
async def test_invitation_and_diary_link(client, mail):
    owner = Actor(unique_email("ob-inv"))
    oid = (await register(client, owner, 9400005))["id"]
    p = await new_project(client, owner, oid, "OB-3")
    role = db("SELECT id::text FROM core.roles WHERE code = 'employee' AND organization_id IS NULL")[0][0]
    email = unique_email("nova")
    inv = (
        await client.post(f"{API}/organizations/{oid}/invitations", headers=owner.headers, json={"email": email, "role_id": role})
    ).json()
    token = inv["accept_url"].rsplit("/", 1)[1]
    await send(client, owner, "invitation", inv["id"], 409, channel="email", to=email)
    await send(client, owner, "invitation", inv["id"], 409, channel="email", to=email, token="0" * 64)
    mail.clear()
    r = await send(client, owner, "invitation", inv["id"], channel="email", to=email, token=token)
    assert r["status"] == "queued" and inv["accept_url"] in mail[0].get_body().get_content()
    sh = (
        await client.post(f"{API}/projects/{p['id']}/diary/shares", headers=owner.headers, json={"label": "Dozor", "valid_days": 30})
    ).json()
    r = await send(
        client, owner, "diary_share", sh["id"], channel="sms", to="0905123456", token=sh["token"], save_contact=True, name="Dozor"
    )
    assert r["url"].endswith("/share/diary/" + sh["token"])
    assert db("SELECT kind, phone FROM outbound.contacts WHERE organization_id = %s", [oid]) == [("supervisor", "+421905123456")]


# ------------------------------------------------------------ upozornenia
async def test_task_invoice_diary_and_hours_notifications(client):
    owner = Actor(unique_email("ob-nt"))
    oid = (await register(client, owner, 9400006))["id"]
    p = await new_project(client, owner, oid, "OB-4")
    pid = p["id"]
    site = await invite_and_join(client, owner, oid, "site_manager", [pid])
    acc = await invite_and_join(client, owner, oid, "accountant")
    worker = await invite_and_join(client, owner, oid, "employee", [pid])
    r = await client.patch(f"{API}/projects/{pid}", headers=owner.headers, json={"site_manager_id": str(site.id), "version": p["version"]})
    assert r.status_code == 200, r.text

    t = await task(client, site, pid, "Objednať lešenie", assignee_id=str(worker.id), due_date=str(TODAY + timedelta(days=1)))
    assert inbox(worker, "task_assigned") == ["Nová úloha: Objednať lešenie"] and inbox(site, "task_assigned") == []
    r = await client.patch(
        f"{API}/tasks/{t['id']}", headers=site.headers, json={"due_date": str(TODAY + timedelta(days=2)), "version": t["version"]}
    )
    assert inbox(worker, "task_changed") == ["Zmena úlohy: Objednať lešenie"]
    daily(TODAY + timedelta(days=1))
    daily(TODAY + timedelta(days=1))  # opakované spustenie nepošle nič navyše
    assert inbox(worker, "task_due") == ["Zajtra je termín: Objednať lešenie"]
    daily(TODAY + timedelta(days=3))
    assert len(inbox(worker, "task_overdue")) == 1 and len(inbox(site, "task_overdue")) == 1
    await client.patch(f"{API}/tasks/{t['id']}", headers=worker.headers, json={"status": "done", "version": r.json()["version"]})
    assert inbox(site, "task_done") == ["Hotovo: Objednať lešenie"]

    # Prijatá faktúra: schvaľovateľom okrem autora, raz. Splatnosť: tomu, kto uhrádza.
    inv = await new_invoice(client, acc, pid, "received", number="D-1", due_date=str(TODAY + timedelta(days=2)))
    assert inbox(owner, "invoice_approval") == []
    await add_line(client, acc, inv["id"], "1", "100")
    await add_line(client, acc, inv["id"], "1", "50")
    assert len(inbox(owner, "invoice_approval")) == 1 and inbox(acc, "invoice_approval") == [] and inbox(worker, "invoice_approval") == []
    await approve_inv(client, owner, inv["id"])
    late = await issued(client, owner, pid, due=TODAY - timedelta(days=3), issue=TODAY - timedelta(days=20))
    daily()
    assert len(inbox(acc, "invoice_due")) == 1 and inbox(worker, "invoice_due") == []
    assert inbox(owner, "invoice_overdue")[0].startswith(f"Neuhradená faktúra {late['number']}")
    daily(TODAY + timedelta(days=11))  # po 14 dňoch po splatnosti pripomenie znova
    assert len(inbox(owner, "invoice_overdue")) == 2
    assert "po splatnosti" in (await opts(client, owner, "invoice", late["id"]))["subject"]
    await pay(client, owner, late["id"], late["total_gross"])
    daily(TODAY + timedelta(days=30))
    assert len(inbox(owner, "invoice_overdue")) == 2

    # Denník: nepodpísaný za včera dostane stavbyvedúci; bez stavby v realizácii sa nič neposiela.
    e = await entry(client, site, pid, str(TODAY - timedelta(days=1)))
    daily()
    assert inbox(site, "diary_missing") == []
    db("SELECT set_config('request.jwt.claims', %s, true)", ["{}"])
    db("UPDATE projects.projects SET status = 'in_progress' WHERE id = %s", [pid])
    daily()
    assert inbox(site, "diary_missing") == [f"Nepodpísaný denník za {TODAY - timedelta(days=1):%d.%m.%Y}"] and e["status"] == "draft"


async def test_prefs_new_kinds(client):
    owner = Actor(unique_email("ob-pf"))
    oid = (await register(client, owner, 9400007))["id"]
    p = await new_project(client, owner, oid, "OB-5")
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    url = f"{API}/organizations/{oid}/notification-prefs"
    r = await client.put(url, headers=worker.headers, json={"email_tasks": False})
    assert r.json()["email_tasks"] is False and r.json()["email_finance"] is True
    await task(client, owner, p["id"], "Bez e-mailu", assignee_id=str(worker.id))
    assert len(inbox(worker, "task_assigned")) == 1
    assert db("SELECT count(*) FROM core.email_outbox WHERE user_id = %s AND kind = 'task_assigned'", [worker.id]) == [(0,)]


# ------------------------------------------------------------ Čaká na mňa a exporty
async def test_waiting_and_exports(client):
    owner = Actor(unique_email("ob-ex"))
    oid = (await register(client, owner, 9400008))["id"]
    p = await new_project(client, owner, oid, "OB-6")
    pid = p["id"]
    pm = await invite_and_join(client, owner, oid, "project_manager", [pid])
    acc = await invite_and_join(client, owner, oid, "accountant")
    worker = await invite_and_join(client, owner, oid, "employee", [pid])
    s = await supplier(client, owner, oid)
    po = await order(client, pm, pid, s["id"], [L("Tehly", "10", "2")])
    await act(client, pm, po["id"], "submit")
    inv = await new_invoice(client, pm, pid, "received", number="=1+1", partner_name="=Dodávateľ")
    await add_line(client, pm, inv["id"], "2", "10.55")
    await task(client, owner, pid, "Dnes hotové", assignee_id=str(worker.id), due_date=str(TODAY))
    await entry(client, pm, pid, str(TODAY - timedelta(days=1)))

    async def groups(a):
        r = await client.get(f"{API}/organizations/{oid}/waiting", headers=a.headers)
        assert r.status_code == 200, r.text
        assert r.json()["total"] == sum(g["count"] for g in r.json()["groups"])
        return {g["key"]: g for g in r.json()["groups"]}

    g = await groups(owner)
    assert set(g) == {"orders", "invoices", "diary"} and g["orders"]["items"][0]["link"] == f"/orders/{po['id']}"
    assert "orders" not in await groups(pm)  # vlastnú objednávku neschvaľuje
    assert set(await groups(worker)) == {"tasks"}

    out = await issued(client, owner, pid)
    await approve_inv(client, owner, inv["id"])
    await pay(client, owner, out["id"], "23")
    r = await client.get(f"{API}/organizations/{oid}/invoices.xlsx", headers=owner.headers)
    ws = load_workbook(io.BytesIO(r.content))["Prijaté"]
    assert ws["A4"].value == "'=1+1" and ws["B4"].value == "'=Dodávateľ" and ws["K4"].value == 21.1 and ws["F4"].is_date
    r = await client.get(
        f"{API}/organizations/{oid}/cash-flow.xlsx",
        headers=owner.headers,
        params={"date_from": str(TODAY.replace(day=1)), "date_to": str(TODAY.replace(day=1))},
    )
    assert r.status_code == 200 and load_workbook(io.BytesIO(r.content))["Cash flow"]["C4"].value == 23

    pack = f"{API}/organizations/{oid}/accountant-package"
    month = f"{TODAY:%Y-%m}"
    assert (await client.get(pack, headers=pm.headers, params={"month": month})).status_code == 403
    assert (await client.get(pack, headers=worker.headers, params={"month": month})).status_code == 403
    assert (await client.get(pack, headers=acc.headers, params={"month": "2026-13"})).status_code == 422
    r = await client.get(pack, headers=acc.headers, params={"month": month})
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert set(z.namelist()) == {
        f"faktury-{month}.xlsx",
        f"dochadzka-{month}.xlsx",
        f"vydane-faktury/faktura-{out['number']}.pdf",
        f"mrp/mrp-vydane-{month}.xml",
        f"mrp/mrp-prijate-{month}.xml",
        "citaj.txt",
    }
    wb = load_workbook(io.BytesIO(z.read(f"faktury-{month}.xlsx")))
    assert [c.value for c in wb["Rekapitulácia DPH"][4]] == ["vydaná", "tuzemsko", 23, 100, 23, "EUR"]
    assert wb["Úhrady"]["F4"].value == 23
    r = await client.get(pack, headers=acc.headers, params={"month": month, "pdf": "false"})
    assert not [n for n in zipfile.ZipFile(io.BytesIO(r.content)).namelist() if n.endswith(".pdf")]
    assert db("SELECT count(*) FROM core.audit_logs WHERE organization_id = %s AND action = 'EXPORT'", [oid]) == [(4,)]
