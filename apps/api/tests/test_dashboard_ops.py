"""Prevádzkový prehľad dashboardu: presné sumy faktúr a skladu, čakajúce hodiny a podpisy, oprávnenia a izolácia."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from .conftest import Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_diary_tasks import entry
from .test_finance import add_line, approve_inv, new_invoice, pay
from .test_stock import material, receive, warehouse
from .test_workforce import add_employee, log, submit

pytestmark = pytest.mark.asyncio
TODAY = date.today()


async def ops(client, actor, org_id, expect=200):
    r = await client.get(f"{API}/organizations/{org_id}/dashboard/operations", headers=actor.headers)
    assert r.status_code == expect, r.text
    return r.json()


async def test_operations_overview_sums_and_permissions(client):
    owner = Actor(unique_email("op-owner"))
    org = await register(client, owner, 8200001)
    oid = org["id"]
    p1 = await new_project(client, owner, oid, "O-001", status="in_progress")
    p2 = await new_project(client, owner, oid, "O-002", status="in_progress")
    site = await invite_and_join(client, owner, oid, "site_manager", [p1["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p1["id"]])

    # Vydaná 1 230,00 po splatnosti na p1, uhradené 230,00 tento mesiac.
    a = await new_invoice(client, owner, p1["id"], "issued", issue_date=str(TODAY - timedelta(days=40)),
                          due_date=str(TODAY - timedelta(days=10)))
    await add_line(client, owner, a["id"], "1", "1000")
    await approve_inv(client, owner, a["id"])
    await pay(client, owner, a["id"], "230.00")
    # Prijatá 123,00 na p2, splatná o 20 dní, uhradené 23,00.
    b = await new_invoice(client, owner, p2["id"])
    await add_line(client, owner, b["id"], "1", "100")
    await approve_inv(client, owner, b["id"])
    await pay(client, owner, b["id"], "23.00")
    # Návrh s riadkom na p1 čaká na schválenie; prázdny návrh sa nepočíta.
    c = await new_invoice(client, owner, p1["id"])
    await add_line(client, owner, c["id"], "1", "5")
    await new_invoice(client, owner, p1["id"])

    # Sklad: 2 ks pod minimom 10, hodnota 2 × 7,50 + 5 × 1 = 20,00.
    wh = (await warehouse(client, owner, oid))["id"]
    low = (await material(client, owner, oid, "LOW", "ks", min_quantity="10"))["id"]
    ok = (await material(client, owner, oid, "OK", "ks", min_quantity="1"))["id"]
    await receive(client, owner, wh, low, "2", "7.5")
    await receive(client, owner, wh, ok, "5", "1")

    # Dochádzka: 2 odoslané záznamy (8 + 2,5 h) na p1 čakajú na schválenie; návrh sa nepočíta.
    emp = await add_employee(client, owner, oid, "Ján", "Murár")
    y1, y2 = str(TODAY - timedelta(days=2)), str(TODAY - timedelta(days=1))
    e1 = await log(client, owner, p1["id"], emp["id"], y1, "8")
    e2 = await log(client, owner, p1["id"], emp["id"], y2, "2.5")
    await log(client, owner, p2["id"], emp["id"], str(TODAY), "1")
    await submit(client, owner, [e1["id"], e2["id"]])

    # Denník: 2 nepodpísané minulé záznamy (p1 a p2), dnešný sa nepočíta.
    await entry(client, owner, p1["id"], str(TODAY - timedelta(days=3)))
    await entry(client, owner, p2["id"], y1)
    await entry(client, owner, p1["id"], str(TODAY))

    o = await ops(client, owner, oid)
    inv = o["invoices"]
    assert inv["company_wide"] is True and inv["drafts_to_approve"] == 1
    t = {k: D(v) for k, v in inv["totals"][0].items() if k != "currency"}
    assert inv["totals"][0]["currency"] == "EUR" and t == {
        "receivables_open": D("1000.00"), "receivables_overdue": D("1000.00"),
        "payables_open": D("100.00"), "payables_overdue": D(0),
        "income_month": D("230.00"), "expense_month": D("23.00")}
    assert [x["id"] for x in inv["overdue"]] == [a["id"]] and D(inv["overdue"][0]["remaining"]) == D("1000.00")
    assert {k: D(v) for k, v in o["stock"]["value_by_currency"].items()} == {"EUR": D("20.00")}
    assert o["stock"]["low_stock_count"] == 1 and o["stock"]["low_stock"][0]["code"] == "LOW"
    assert o["attendance"] == {"to_approve_entries": 2, "to_approve_hours": "10.50"}
    assert o["diary"]["unsigned_entries"] == 2 and o["diary"]["oldest_unsigned"] == str(TODAY - timedelta(days=3))

    # Stavbyvedúci vidí iba svoju stavbu (p1) a nie je to firemný pohľad; schvaľovať faktúry nesmie.
    s = await ops(client, site, oid)
    assert s["invoices"]["company_wide"] is False and s["invoices"]["drafts_to_approve"] == 0
    st = s["invoices"]["totals"][0]
    assert D(st["receivables_open"]) == D("1000.00") and D(st["payables_open"]) == 0 and D(st["expense_month"]) == 0
    assert s["attendance"]["to_approve_entries"] == 2
    assert s["diary"]["unsigned_entries"] == 1
    assert s["stock"]["low_stock_count"] == 1

    # Zamestnanec nedostane žiadnu sekciu; cudzia firma 403.
    w = await ops(client, worker, oid)
    assert (w["invoices"], w["stock"], w["attendance"], w["diary"]) == (None, None, None, None)
    stranger = Actor(unique_email("op-str"))
    await register(client, stranger, 8200002)
    await ops(client, stranger, oid, expect=403)
