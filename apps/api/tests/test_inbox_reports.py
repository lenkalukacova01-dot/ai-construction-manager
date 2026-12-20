"""Etapa 24: centrum upozornení v aplikácii (aj pri vypnutom e-maile, bez duplicít, iba vlastné) a report stavby do XLSX/PDF
podľa oprávnení (časti bez oprávnenia sa nezaradia)."""
import io
from datetime import date, timedelta

import psycopg
import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from .conftest import TEST_DSN, Actor, unique_email
from .test_budget_controlling import add_cost, add_item, approve, make_budget
from .test_core_flows import API, invite_and_join, new_project, register
from .test_diary_tasks import entry
from .test_finance import add_line, approve_inv, new_invoice
from .test_quality import issue
from .test_schedule import act as activity

pytestmark = pytest.mark.asyncio
TODAY = date.today()


async def test_inbox_in_app_notifications(client):
    owner = Actor(unique_email("ib-owner"))
    org = await register(client, owner, 8900701)
    oid = org["id"]
    p = await new_project(client, owner, oid, "IB-1")
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    outsider = Actor(unique_email("ib-out"))
    await register(client, outsider, 8900702, "Iná s.r.o.")

    # E-maily o kvalite vypnuté – v aplikácii sa upozornenie aj tak objaví.
    r = await client.put(f"{API}/organizations/{oid}/notification-prefs", headers=worker.headers, json={"email_quality": False})
    assert r.status_code == 200, r.text
    iss = await issue(client, site, p["id"], responsible_user_id=str(worker.id), due_date=str(TODAY + timedelta(days=3)))

    r = await client.get(f"{API}/organizations/{oid}/inbox", headers=worker.headers)
    assert r.status_code == 200, r.text
    box = r.json()
    assert box["unread"] == 1 and box["items"][0]["kind"] == "quality_issue" and box["items"][0]["read_at"] is None
    assert box["items"][0]["link_path"].startswith(f"/projects/{p['id']}/quality") or iss["id"] in (box["items"][0]["link_path"] or "")
    with psycopg.connect(TEST_DSN) as c:
        n_mail = c.execute("SELECT count(*) FROM core.email_outbox WHERE organization_id = %s AND kind = 'quality_issue'",
                           [oid]).fetchone()[0]
        assert n_mail == 0
        assert c.execute("SELECT count(*) FROM core.inbox WHERE organization_id = %s", [oid]).fetchone()[0] == 1   # bez duplicít

    # Iní nevidia cudzie upozornenia; cudzia firma nemá prístup.
    assert (await client.get(f"{API}/organizations/{oid}/inbox", headers=site.headers)).json()["items"] == []
    assert (await client.get(f"{API}/organizations/{oid}/inbox", headers=outsider.headers)).status_code == 403
    item_id = box["items"][0]["id"]
    assert (await client.delete(f"{API}/inbox/{item_id}", headers=site.headers)).status_code == 404

    # Prečítané / neprečítané / všetky
    r = await client.post(f"{API}/organizations/{oid}/inbox/read", headers=worker.headers, json={"ids": [item_id]})
    assert r.json() == {"unread": 0}
    r = await client.post(f"{API}/organizations/{oid}/inbox/read", headers=worker.headers, json={"ids": [item_id], "unread": True})
    assert r.json() == {"unread": 1}
    assert (await client.get(f"{API}/organizations/{oid}/inbox/unread", headers=worker.headers)).json() == {"unread": 1}
    assert (await client.post(f"{API}/organizations/{oid}/inbox/read", headers=worker.headers, json={})).status_code == 422
    r = await client.post(f"{API}/organizations/{oid}/inbox/read", headers=worker.headers, json={"all": True})
    assert r.json() == {"unread": 0}
    only_unread = (await client.get(f"{API}/organizations/{oid}/inbox", headers=worker.headers, params={"unread_only": "true"})).json()
    assert only_unread["items"] == []

    # Pri zapnutom e-maile vznikne e-mail aj upozornenie v aplikácii (jedno).
    await issue(client, worker, p["id"], responsible_user_id=str(site.id), title="Druhý nedostatok")
    with psycopg.connect(TEST_DSN) as c:
        assert c.execute("SELECT count(*) FROM core.email_outbox WHERE user_id = %s", [site.id]).fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM core.inbox WHERE user_id = %s", [site.id]).fetchone()[0] == 1

    # Databáza: obsah upozornenia nemožno meniť ani ho vložiť; staré sa upracú.
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE core.inbox SET title = 'x'")
        c.rollback()
        c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("INSERT INTO core.inbox (organization_id, user_id, kind, title, dedup_key) VALUES (%s, %s, 'x', 'x', 'x')",
                      [oid, worker.id])
        c.rollback()
        c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT core.inbox_add(%s, %s, 'x', 'x', NULL, NULL, 'x')", [oid, worker.id])
        c.rollback()
        c.execute("UPDATE core.inbox SET read_at = now() - interval '100 days' WHERE user_id = %s", [worker.id])
        assert c.execute("SELECT core.purge_inbox()").fetchone()[0] >= 1
        assert c.execute("SELECT count(*) FROM core.inbox WHERE user_id = %s", [worker.id]).fetchone()[0] == 0
        c.commit()

    # Odstránenie vlastného upozornenia
    site_item = (await client.get(f"{API}/organizations/{oid}/inbox", headers=site.headers)).json()["items"][0]
    assert (await client.delete(f"{API}/inbox/{site_item['id']}", headers=site.headers)).status_code == 204


async def test_project_report_xlsx_pdf_by_permissions(client):
    owner = Actor(unique_email("rp-owner"), "Konateľ Reportu")
    org = await register(client, owner, 8900703)
    oid = org["id"]
    p = await new_project(client, owner, oid, "RP-1", contract_value="100000")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    outsider = Actor(unique_email("rp-out"))
    await register(client, outsider, 8900704, "Iná s.r.o.")

    b = await make_budget(client, owner, p["id"])
    await add_item(client, owner, b["id"], "271", "10", "800", name="Základové pásy")
    await approve(client, owner, b["id"])
    await add_cost(client, owner, p["id"], "6000", "material", code="271")
    await activity(client, owner, p["id"], "Základy", str(TODAY - timedelta(days=5)), str(TODAY + timedelta(days=5)))
    await issue(client, owner, p["id"], title="Chýbajúce krytie výstuže", location="Os A/1")
    inv = await new_invoice(client, owner, p["id"], direction="issued", partner_name="Investor s.r.o.")
    await add_line(client, owner, inv["id"], "1", "10000")
    await approve_inv(client, owner, inv["id"])
    await entry(client, owner, p["id"], str(TODAY - timedelta(days=1)), workers_count=6)

    r = await client.get(f"{API}/projects/{p['id']}/report", headers=owner.headers, params={"format": "xlsx"})
    assert r.status_code == 200, r.text
    assert "attachment" in r.headers["content-disposition"] and ".xlsx" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Prehľad", "Ekonomika", "Harmonogram", "Nedostatky", "Faktúry", "Denník (30 dní)"]
    def cells(ws):
        return [c for row in ws.iter_rows(values_only=True) for c in row if c is not None]
    over = cells(wb["Prehľad"])
    assert "RP-1" in over and "100 000,00 €" in over and "Konateľ Reportu" in over and "Nezahrnuté (bez oprávnenia)" not in over
    eco = cells(wb["Ekonomika"])
    assert "8 000,00 €" in eco and "6 000,00 €" in eco and "271" in eco and -2000 in eco and 75 in eco
    assert "Chýbajúce krytie výstuže" in cells(wb["Nedostatky"]) and "Os A/1" in cells(wb["Nedostatky"])
    fa = cells(wb["Faktúry"])
    assert "Investor s.r.o." in fa and "12 300,00 €" in fa                                    # 10 000 + 23 % DPH
    assert "Základy" in cells(wb["Harmonogram"]) and 6 in cells(wb["Denník (30 dní)"])

    r = await client.get(f"{API}/projects/{p['id']}/report", headers=owner.headers)
    assert r.status_code == 200 and r.content[:4] == b"%PDF" and r.headers["content-type"] == "application/pdf"
    text = " ".join(" ".join(pg.extract_text() for pg in PdfReader(io.BytesIO(r.content)).pages).split())
    assert "Report stavby" in text and "Chýbajúce krytie výstuže" in text and "Ekonomika" in text and "Nie je účtovným dokladom" in text

    # Majster nevidí ekonomiku ani faktúry – tie časti v reporte nie sú, zmluvná cena tiež nie.
    r = await client.get(f"{API}/projects/{p['id']}/report", headers=foreman.headers, params={"format": "xlsx"})
    assert r.status_code == 200, r.text
    wb = load_workbook(io.BytesIO(r.content))
    assert "Ekonomika" not in wb.sheetnames and "Faktúry" not in wb.sheetnames and "Nedostatky" in wb.sheetnames
    over = cells(wb["Prehľad"])
    assert "100 000,00 €" not in over and "Zmluvná cena" not in over
    hidden = over[over.index("Nezahrnuté (bez oprávnenia)") + 1]
    assert "ekonomika" in hidden and "faktúry" in hidden
    text = "\n".join(pg.extract_text() for pg in PdfReader(io.BytesIO(
        (await client.get(f"{API}/projects/{p['id']}/report", headers=foreman.headers)).content)).pages)
    assert "Investor s.r.o." not in text and "8 000" not in text

    assert (await client.get(f"{API}/projects/{p['id']}/report", headers=outsider.headers)).status_code == 404
    assert (await client.get(f"{API}/projects/{p['id']}/report", headers=owner.headers, params={"format": "doc"})).status_code == 422
