"""Etapa 47: zmena do harmonogramu a faktúry, bankový výpis, neprítomnosti v harmonograme a odber kalendára."""

import asyncio
import io
import zipfile
from datetime import date, timedelta

import psycopg
import pytest
from openpyxl import load_workbook

from app.bank_statement import StatementError, parse_camt053

from .conftest import TEST_DSN, Actor, unique_email
from .test_changes import _co, _decide, _submit
from .test_core_flows import API, invite_and_join, new_project, register
from .test_finance import add_line, approve_inv, new_invoice
from .test_hr import decide as decide_leave
from .test_hr import leave
from .test_schedule import act
from .test_workforce import add_employee

TODAY = date.today()


def tx(vs="", name="", iban="SK3112000000198742637541", info="", amount=None):
    amt = f'<Amt Ccy="EUR">{amount}</Amt>' if amount else ""
    e2e = f"/VS{vs}/SS/KS0308" if vs else "NOTPROVIDED"
    return (
        f"<TxDtls><Refs><EndToEndId>{e2e}</EndToEndId></Refs>{amt}<RltdPties><Dbtr><Nm>{name}</Nm></Dbtr><Cdtr><Nm>{name}</Nm></Cdtr>"
        f"<DbtrAcct><Id><IBAN>{iban}</IBAN></Id></DbtrAcct></RltdPties><RmtInf><Ustrd>{info}</Ustrd></RmtInf></TxDtls>"
    )


def entry(amount, incoming=True, details="", day=None, status="<Sts>BOOK</Sts>", ref=""):
    return (
        f'<Ntry><Amt Ccy="EUR">{amount}</Amt><CdtDbtInd>{"CRDT" if incoming else "DBIT"}</CdtDbtInd>{status}'
        f"<BookgDt><Dt>{day or TODAY}</Dt></BookgDt><AcctSvcrRef>{ref}</AcctSvcrRef><NtryDtls>{details}</NtryDtls></Ntry>"
    )


def statement(*entries, version="02"):
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.{version}"><BkToCstmrStmt>'
        f"<Stmt><Acct><Id><IBAN>SK8975000000000012345671</IBAN></Id></Acct>{''.join(entries)}</Stmt></BkToCstmrStmt></Document>"
    ).encode()


def test_statement_parser():
    ibans, rows = parse_camt053(
        statement(
            entry("120.50", details=tx("0020260001", "Obec Lehota", info="úhrada"), ref="A1"),
            entry("10", details=tx(info="nájom VS:77 marec")),
            entry("10", details=tx(info="nájom VS:77 marec")),
            entry("30", incoming=False, details=tx("1", amount="10") + tx("2", amount="20")),
            entry("30", incoming=False, details=tx("1", amount="10") + tx("2", amount="19")),
            entry("5", status="<Sts><Cd>PDNG</Cd></Sts>"),
            entry("6", status="<Sts><Cd>BOOK</Cd></Sts><RvslInd>true</RvslInd>"),
            version="08",
        )
    )
    assert ibans == ["SK8975000000000012345671"]
    assert [(str(r.amount), r.vs) for r in rows] == [
        ("120.50", "20260001"),
        ("10.00", "77"),
        ("10.00", "77"),
        ("10.00", "1"),
        ("20.00", "2"),
        ("30.00", None),
    ]
    assert rows[0].partner == "Obec Lehota" and rows[0].incoming and not rows[3].incoming
    assert len({r.ref for r in rows}) == len(rows)
    for bad in (
        b"",
        b"abc",
        b"<a/>",
        b'<!DOCTYPE x [<!ENTITY e "x">]><Document>&e;</Document>',
        statement(entry("NaN")),
        statement(entry("-1")),
    ):
        with pytest.raises(StatementError):
            parse_camt053(bad)


async def upload(client, actor, oid, data, expect=200):
    r = await client.post(f"{API}/organizations/{oid}/bank-statement", headers=actor.headers, files={"file": ("vypis.xml", data)})
    assert r.status_code == expect, r.text
    return r.json()


@pytest.mark.asyncio
async def test_bank_statement_import(client):
    owner = Actor(unique_email("bv"))
    oid = (await register(client, owner, 9470001))["id"]
    pid = (await new_project(client, owner, oid, "BV-1"))["id"]
    pm = await invite_and_join(client, owner, oid, "project_manager", [pid])
    rival = Actor(unique_email("bv-r"))
    rival_org = (await register(client, rival, 9470002))["id"]

    async def inv(direction, price, vs, name):
        i = await new_invoice(client, owner, pid, direction, partner_name=name, partner_address="Hlavná 1, Lehota", variable_symbol=vs)
        await add_line(client, owner, i["id"], "1", price, "0")
        return await approve_inv(client, owner, i["id"])

    issued = await inv("issued", "1000", "555001", "Obec Lehota")
    bought = await inv("received", "300", "777", "Stavmat s.r.o.")
    await inv("received", "42", "888", "Farby a laky")
    data = statement(
        entry("1000", details=tx("555001", "Obec Lehota")),
        entry("100", False, tx("777", "STAVMAT")),
        entry("42", False, tx("", "Farby a laky")),
        entry("999", False, tx("777", "STAVMAT")),
        entry("3.20", False, tx("", "Poplatok")),
    )
    await upload(client, pm, oid, data, 403)
    await upload(client, rival, oid, data, 404)
    await upload(client, owner, oid, b"<x/>", 422)
    s = await upload(client, owner, oid, data)
    assert [r["state"] for r in s["rows"]] == ["ready", "partial", "choose", "over", "none"] and s["own_account"] is False
    assert s["rows"][0]["candidates"][0]["invoice_id"] == issued["id"] and s["rows"][2]["candidates"][0]["partner_name"] == "Farby a laky"

    def pay(i, **kw):
        r = s["rows"][i]
        return {"ref": r["ref"], "invoice_id": r["candidates"][0]["invoice_id"], "paid_on": r["booked_on"], "amount": r["amount"], **kw}

    url = f"{API}/organizations/{oid}/bank-statement/payments"
    assert (await client.post(url, headers=pm.headers, json={"rows": [pay(0)]})).status_code == 403
    r = (await client.post(url, headers=owner.headers, json={"rows": [pay(0, note="Výpis"), pay(1), pay(3)]})).json()
    assert r["saved"] == 2 and len(r["errors"]) == 1 and "prekročila" in r["errors"][0]["message"]
    r = (await client.post(url, headers=owner.headers, json={"rows": [pay(1)]})).json()
    assert r["saved"] == 0 and "už je zapísaný" in r["errors"][0]["message"]
    d = (await client.get(f"{API}/invoices/{bought['id']}", headers=owner.headers)).json()
    assert float(d["paid_amount"]) == 100 and len(d["payments"]) == 1
    s = await upload(client, owner, oid, data)
    assert [r["state"] for r in s["rows"]] == ["imported", "imported", "choose", "over", "none"]
    # cudzia firma nezapíše úhradu na našu faktúru
    foreign = {**pay(2), "invoice_id": bought["id"]}
    r = (
        await client.post(f"{API}/organizations/{rival_org}/bank-statement/payments", headers=rival.headers, json={"rows": [foreign]})
    ).json()
    assert r["saved"] == 0 and r["errors"][0]["message"] == "Faktúra neexistuje."


@pytest.mark.asyncio
async def test_change_to_schedule_and_invoice(client):
    owner = Actor(unique_email("zp"))
    oid = (await register(client, owner, 9470003))["id"]
    pid = (await new_project(client, owner, oid, "ZP-1", client_name="Obec Lehota"))["id"]
    pm = await invite_and_join(client, owner, oid, "project_manager", [pid])
    worker = await invite_and_join(client, owner, oid, "employee", [pid])
    lines = [
        {"description": "Naviac", "unit": "m2", "quantity": "10", "unit_price": "25", "budget_code": "713"},
        {"description": "Odpočet", "unit": "ks", "quantity": "-2", "unit_price": "50"},
    ]
    co = await _co(client, pm, pid, "Zateplenie sokla", lines)
    base = f"{API}/change-orders/{co['id']}"
    span = {"start_date": "2027-03-01", "end_date": "2027-03-05"}
    assert (await client.post(f"{base}/schedule", headers=pm.headers, json=span)).status_code == 409
    co = await _submit(client, pm, co)
    while co["status"] == "submitted":
        co = (await _decide(client, owner, co)).json()
    assert (await client.get(f"{base}/links", headers=worker.headers)).status_code == 404
    ln = (await client.get(f"{base}/links", headers=owner.headers)).json()
    assert ln["can_schedule"] and ln["can_invoice"] and ln["activity"] is None and ln["invoice"] is None
    assert (await client.post(f"{base}/schedule", headers=owner.headers, json={**span, "end_date": "2027-02-01"})).status_code == 422
    # dvojklik vytvorí iba jeden záznam
    both = await asyncio.gather(*[client.post(f"{base}/schedule", headers=owner.headers, json=span) for _ in range(2)])
    assert sorted(r.status_code for r in both) == [201, 409]
    both = await asyncio.gather(*[client.post(f"{base}/invoice", headers=owner.headers, json={}) for _ in range(2)])
    assert sorted(r.status_code for r in both) == [201, 409]
    ln = (await client.get(f"{base}/links", headers=owner.headers)).json()
    assert ln["activity"]["name"] == "Zateplenie sokla" and not ln["can_schedule"] and not ln["can_invoice"]
    inv = (await client.get(f"{API}/invoices/{ln['invoice']['id']}", headers=owner.headers)).json()
    assert inv["status"] == "draft" and inv["direction"] == "issued" and inv["partner_name"] == "Obec Lehota"
    assert float(inv["total_net"]) == 150 and inv["lines"][0]["description"] == "ZL-01: Naviac" and inv["lines"][0]["budget_code"] == "713"
    # po zmazaní návrhu sa dá vytvoriť znova
    assert (await client.delete(f"{API}/invoices/{inv['id']}", headers=owner.headers)).status_code == 204
    assert (await client.get(f"{base}/links", headers=owner.headers)).json()["can_invoice"]


@pytest.mark.asyncio
async def test_absences_and_calendar(client):
    owner = Actor(unique_email("kal"))
    oid = (await register(client, owner, 9470004))["id"]
    pid = (await new_project(client, owner, oid, "KAL-1"))["id"]
    pm = await invite_and_join(client, owner, oid, "project_manager", [pid])
    worker = await invite_and_join(client, owner, oid, "employee", [pid])
    foreman = await invite_and_join(client, owner, oid, "foreman", [pid])
    await add_employee(client, owner, oid, "Fero", "Majster", user=foreman)
    # dovolenka cez prelom mesiaca, aby sa overil aj počet dní v mesiaci
    first = (TODAY.replace(day=1) + timedelta(days=62)).replace(day=1)
    a, b = first - timedelta(days=7), first + timedelta(days=6)
    s = await act(client, owner, pid, "Omietky; vnútorné", str(a), str(b), responsible_id=str(foreman.id))
    lv = await leave(client, foreman, oid, "vacation", str(a), str(b))
    url = f"{API}/projects/{pid}/schedule/absences"
    assert (await client.get(url, headers=owner.headers)).json() == []
    await decide_leave(client, owner, lv["id"])
    assert (await client.get(url, headers=owner.headers)).json() == [
        {"activity_id": s["activities"][0]["id"], "date_from": str(a), "date_to": str(b)}
    ]
    assert (await client.get(url, headers=foreman.headers)).json() == []
    r = await client.get(f"{API}/organizations/{oid}/accountant-package", headers=owner.headers, params={"month": f"{first:%Y-%m}"})
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    sheet = load_workbook(io.BytesIO(z.read(next(n for n in z.namelist() if n.startswith("dochadzka")))))["Neprítomnosti"]
    row = next(x for x in sheet.iter_rows(values_only=True) if "Majster" in x)
    assert 0 < row[-2] < row[-1]

    link = f"{API}/projects/{pid}/schedule/calendar-link"
    outsider = Actor(unique_email("kal-r"))
    await register(client, outsider, 9470005)
    assert (await client.post(link, headers=outsider.headers)).status_code == 404
    assert (await client.get(link, headers=pm.headers)).json()["active"] is False
    old = (await client.post(link, headers=pm.headers)).json()["token"]
    r = await client.get(f"{API}/public/calendars/{old}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert "SUMMARY:Omietky\\; vnútorné" in r.text and f"DTSTART;VALUE=DATE:{a:%Y%m%d}" in r.text and "X-WR-CALNAME:KAL-1" in r.text
    info = (await client.get(link, headers=pm.headers)).json()
    assert info["active"] and info["last_accessed_at"] and info["token"] is None
    new = (await client.post(link, headers=pm.headers)).json()["token"]
    assert (await client.get(f"{API}/public/calendars/{old}")).status_code == 410
    assert (await client.get(f"{API}/public/calendars/{new}")).status_code == 200
    # kto stratí prístup k firme, tomu odkaz prestane fungovať
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        c.execute("UPDATE core.user_roles SET status = 'suspended' WHERE user_id = %s", [pm.id])
    assert (await client.get(f"{API}/public/calendars/{new}")).status_code == 410
    mine = (await client.post(link, headers=owner.headers)).json()["token"]
    assert (await client.delete(link, headers=worker.headers)).status_code == 204
    assert (await client.get(f"{API}/public/calendars/{mine}")).status_code == 200
    assert (await client.delete(link, headers=owner.headers)).status_code == 204
    assert (await client.get(f"{API}/public/calendars/{mine}")).status_code == 410
