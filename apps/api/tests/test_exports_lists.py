"""Etapa 44: zoznamy v Exceli, protokol a zmenový list v PDF, harmonogram, podklad pre MRP a záloha firmy."""

import csv
import io
import zipfile
from datetime import timedelta
from xml.etree import ElementTree as ET  # noqa: S405 – vlastný výstup

from openpyxl import load_workbook
from pypdf import PdfReader

from app.routers import exports_lists

from .conftest import Actor, unique_email
from .test_changes import _co
from .test_core_flows import API, invite_and_join, new_project, register
from .test_diary_tasks import task
from .test_finance import add_line, approve_inv, new_invoice
from .test_fleet import vehicle
from .test_outbound import TODAY, db, issued
from .test_procurement import L, act, order, supplier
from .test_quality import inspection, issue
from .test_schedule import act as activity
from .test_stock import material, receive, warehouse
from .test_stock_ops import call, employee, plan


async def fetch(client, actor, path, expect=200, **params):
    r = await client.get(API + path, headers=actor.headers, params=params)
    assert r.status_code == expect, r.text[:500]
    return r


async def book(client, actor, oid, what, **params):
    return load_workbook(io.BytesIO((await fetch(client, actor, f"/organizations/{oid}/lists/{what}.xlsx", **params)).content))


def text(r):
    assert r.headers["content-type"] == "application/pdf"
    return " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages).split())


async def test_lists_and_permissions(client):
    owner = Actor(unique_email("el-own"))
    oid = (await register(client, owner, 9410001))["id"]
    p, other = await new_project(client, owner, oid, "EL-1"), await new_project(client, owner, oid, "EL-2")
    pid = p["id"]
    pm = await invite_and_join(client, owner, oid, "project_manager", [pid])
    worker = await invite_and_join(client, owner, oid, "employee", [pid])
    stranger = Actor(unique_email("el-str"))
    await register(client, stranger, 9410002)

    await employee(client, owner, oid, "Peter")
    s = await supplier(client, owner, oid)
    po = await order(client, pm, pid, s["id"], [L("=Tehly", "10", "2")])
    await act(client, pm, po["id"], "submit")
    await task(client, owner, pid, "Prvá")
    await task(client, owner, other["id"], "Druhá")
    await issue(client, owner, pid)
    wh, mat = await warehouse(client, owner, oid), await material(client, owner, oid)
    await receive(client, owner, wh["id"], mat["id"], "5", "3")
    await vehicle(client, owner, oid)

    for what in exports_lists.LISTS:
        wb = await book(client, owner, oid, what)
        assert wb.worksheets[0].max_row >= 4, what
        await fetch(client, stranger, f"/organizations/{oid}/lists/{what}.xlsx", 404)
    assert "Hodinový náklad" in [c.value for c in (await book(client, owner, oid, "employees")).active[3]]
    orders = await book(client, owner, oid, "orders", status="submitted")
    assert orders["Položky"]["C4"].value == "'=Tehly" and orders["Položky"]["G4"].value == 10
    assert (await book(client, owner, oid, "orders", status="closed")).active.max_row == 3
    await fetch(client, owner, f"/organizations/{oid}/lists/orders.xlsx", 422, status="zle")

    def titles(wb):
        return {r[1].value for r in wb.active.iter_rows(min_row=4)}

    assert titles(await book(client, owner, oid, "tasks")) == {"Prvá", "Druhá"}
    assert titles(await book(client, owner, oid, "tasks", project_id=pid)) == {"Prvá"}
    assert titles(await book(client, pm, oid, "tasks")) == {"Prvá"}  # cudziu stavbu nevidí ani v exporte
    await fetch(client, worker, f"/organizations/{oid}/lists/employees.xlsx", 403)
    await fetch(client, worker, f"/organizations/{oid}/lists/suppliers.xlsx", 403)
    assert db("SELECT count(*) FROM core.audit_logs WHERE organization_id = %s AND record_id = 'list_tasks'", [oid]) == [(4,)]

    inv = await plan(client, owner, oid, wh["id"])
    await call(client, owner, "post", f"/stock/inventories/{inv['id']}/start")
    wb = load_workbook(io.BytesIO((await fetch(client, owner, f"/stock/inventories/{inv['id']}/export")).content))
    assert wb.active["F4"].value == 5 and wb.active["J4"].value == "neskontrolované"
    await fetch(client, stranger, f"/stock/inventories/{inv['id']}/export", 404)


async def test_protocol_change_and_schedule(client):
    owner = Actor(unique_email("el-pdf"))
    oid = (await register(client, owner, 9410003))["id"]
    pid = (await new_project(client, owner, oid, "EL-3"))["id"]
    stranger = Actor(unique_email("el-pdf-s"))
    await register(client, stranger, 9410004)

    i = await inspection(client, owner, pid, title="Kontrola výstuže", items=["Krytie výstuže", "Priemer prútov"])
    t = text(await fetch(client, owner, f"/inspections/{i['id']}/pdf"))
    assert "Kontrola výstuže" in t and "Krytie výstuže" in t and "ROZPRACOVANÝ" in t and "nevyhodnotené" in t
    await fetch(client, stranger, f"/inspections/{i['id']}/pdf", 404)

    line = {"description": "Práca navyše", "unit": "m2", "quantity": "10", "unit_price": "25", "unit_cost": "17.77"}
    co = await _co(client, owner, pid, "Zateplenie sokla", [line], days=5)
    t = text(await fetch(client, owner, f"/change-orders/{co['id']}/pdf"))
    assert "Zateplenie sokla" in t and "250,00 EUR" in t and "predĺženie o 5 dní" in t and "NÁVRH" in t
    assert "17,77" not in t and "177,70" not in t  # interný náklad sa k investorovi nedostane
    await fetch(client, stranger, f"/change-orders/{co['id']}/pdf", 404)

    path = f"/projects/{pid}/schedule/export"
    await fetch(client, owner, path, 422)
    for n in range(60):
        start = TODAY + timedelta(days=n)
        await activity(client, owner, pid, f"Činnosť {n}, dlhý názov; so znakmi" * (4 if n == 0 else 1), str(start), str(start))
    r = await fetch(client, owner, path)
    assert "Harmonogram" in text(r) and "Činnosť 59" in text(r) and len(PdfReader(io.BytesIO(r.content)).pages) >= 2
    r = await fetch(client, owner, path, format="ics")
    assert all(len(x) <= 75 for x in r.content.split(b"\r\n")) and r.text.count("BEGIN:VEVENT") == 60
    flat = r.text.replace("\r\n ", "")
    assert f"DTSTART;VALUE=DATE:{TODAY:%Y%m%d}\r\nDTEND;VALUE=DATE:{TODAY + timedelta(days=1):%Y%m%d}" in flat
    assert "SUMMARY:Činnosť 59\\, dlhý názov\\; so znakmi" in flat
    await fetch(client, stranger, path, 404)


async def test_mrp_and_backup(client, monkeypatch):
    owner = Actor(unique_email("el-bak"))
    oid = (await register(client, owner, 9410005))["id"]
    pid = (await new_project(client, owner, oid, "EL-4"))["id"]
    acc = await invite_and_join(client, owner, oid, "accountant")
    out = await issued(client, owner, pid)
    rec = await new_invoice(client, owner, pid, "received", number="DOD/2026/000123", partner_name="O'Neil & syn #1",
                            issue_date=str(TODAY), tax_point_date=str(TODAY), due_date=str(TODAY))
    await add_line(client, owner, rec["id"], "2", "10.55")
    await approve_inv(client, owner, rec["id"])

    month = f"{TODAY:%Y-%m}"
    z = zipfile.ZipFile(io.BytesIO((await fetch(client, acc, f"/organizations/{oid}/accountant-package", month=month)).content))
    x = z.read(f"mrp/mrp-vydane-{month}.xml")
    assert b"windows-1250" in x[:60].lower()
    e = ET.fromstring(x).find("IssuedInvoices/Invoice")  # noqa: S314
    assert e.findtext("DocumentNumber") == out["number"].replace("-", "") and len(e.findtext("DocumentNumber")) == 10
    assert e.findtext("OriginalDocumentNumber") == out["number"]
    assert (e.findtext("BaseTaxRateAmount"), e.findtext("BaseTaxRateTax")) == ("100.00", "23.00")
    e = ET.fromstring(z.read(f"mrp/mrp-prijate-{month}.xml")).find("IncomingInvoices/Invoice")  # noqa: S314
    assert e.find("DocumentNumber") is None and e.findtext("OriginalDocumentNumber") == "DOD/2026/000123"
    assert e.findtext("Company/Name") == "ONeil & syn 1" and e.findtext("BaseTaxRateAmount") == "21.10"

    path = f"/organizations/{oid}/backup"
    await fetch(client, acc, path, 403)
    r = await fetch(client, owner, path)
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"citaj.txt", "pouzivatelia.csv", "projects.projects.csv", "finance.invoices.csv", "finance.invoice_lines.csv"} <= names
    assert not [n for n in names if n.startswith(("ai.", "chat.", "core."))]
    rows = list(csv.DictReader(io.StringIO(z.read("finance.invoices.csv").decode("utf-8-sig")), delimiter=";"))
    assert {r["number"] for r in rows} == {out["number"], "DOD/2026/000123"} and {r["organization_id"] for r in rows} == {oid}
    for n in names - {"citaj.txt"}:
        head = z.read(n).decode("utf-8-sig").split("\r\n")[0]
        assert not any(w in head for w in ("token", "secret", "hash", "storage_key")), n
    assert db("SELECT count(*) FROM core.audit_logs WHERE organization_id = %s AND record_id = 'backup'", [oid]) == [(1,)]
    monkeypatch.setattr(exports_lists, "MAX_ZIP", 10)
    await fetch(client, owner, path, 413)
