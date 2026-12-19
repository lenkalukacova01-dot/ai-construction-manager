"""Etapa 4: firemný dashboard. Súhrn musí presne zodpovedať ukazovateľom jednotlivých projektov."""
from decimal import Decimal as D

import pytest

from .conftest import Actor, unique_email
from .test_budget_controlling import add_cost, add_item, approve, make_budget
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio
FIELDS = ("planned_cost", "actual_cost", "forecast_cost", "unbudgeted_cost", "budget_consumption_pct",
          "forecast_margin", "forecast_margin_pct", "contract_value")


def dec(v):
    return None if v is None else D(v)


async def overview(client, actor, org_id, **params):
    r = await client.get(f"{API}/organizations/{org_id}/dashboard/economics", headers=actor.headers, params=params)
    return r


async def test_overview_matches_project_indicators_and_months(client):
    owner = Actor(unique_email("dash-owner"))
    org = await register(client, owner, 4000001)
    oid = org["id"]
    # P1: rozpočet, prekročenie, dobropis, náklad bez kódu, kód mimo rozpočtu, storno.
    p1 = await new_project(client, owner, oid, "K-001", contract_value="100000.00", status="in_progress")
    b = await make_budget(client, owner, p1["id"])
    await add_item(client, owner, b["id"], "A", "10", "1000", "1200", "material")
    await add_item(client, owner, b["id"], "B", "100", "25.50", "30", "labor")
    await approve(client, owner, b["id"])
    await add_cost(client, owner, p1["id"], "6000", "material", "A", entry_date="2026-10-03")
    await add_cost(client, owner, p1["id"], "5000", "material", "A", entry_date="2026-11-20")
    await add_cost(client, owner, p1["id"], "-100", "labor", "B", entry_date="2026-11-21")
    await add_cost(client, owner, p1["id"], "500", "other", entry_date="2026-12-01")
    await add_cost(client, owner, p1["id"], "200", "subcontract", "Z", entry_date="2026-12-02")
    storno = await add_cost(client, owner, p1["id"], "9999", "other", entry_date="2026-12-03")
    await client.patch(f"{API}/costs/{storno['id']}", headers=owner.headers, json={"archived": True, "version": 1})
    # P2: bez rozpočtu, s nákladmi a stratou.
    p2 = await new_project(client, owner, oid, "K-002", contract_value="1000.00", status="in_progress")
    await add_cost(client, owner, p2["id"], "1234.56", "labor", entry_date="2026-12-10")
    # P3: bez zmluvnej ceny, v príprave. P4: v inej mene.
    p3 = await new_project(client, owner, oid, "K-003")
    await add_cost(client, owner, p3["id"], "0.01", "other", entry_date="2025-12-31")   # mimo 12-mesačného okna
    p4 = await new_project(client, owner, oid, "K-004", contract_value="500.00", currency="CZK", status="in_progress")
    await add_cost(client, owner, p4["id"], "100", "other", entry_date="2026-12-05")

    r = await overview(client, owner, oid, month_to="2026-12-19")
    assert r.status_code == 200, r.text
    ov = r.json()
    assert ov["margin_visible"] is True
    rows = {p["project_id"]: p for p in ov["projects"]}
    assert set(rows) == {p1["id"], p2["id"], p3["id"], p4["id"]}

    # Každý riadok sa zhoduje s detailom ukazovateľov projektu.
    for pid, row in rows.items():
        ind = (await client.get(f"{API}/projects/{pid}/indicators", headers=owner.headers)).json()
        for f in FIELDS:
            assert dec(row[f]) == dec(ind[f]), (pid, f, row[f], ind[f])
    assert D(rows[p1["id"]]["forecast_cost"]) == D("14250.00") and D(rows[p1["id"]]["forecast_margin_pct"]) == D("85.75")
    assert rows[p2["id"]]["planned_cost"] is None and D(rows[p2["id"]]["forecast_margin"]) == D("-234.56")
    assert rows[p3["id"]]["forecast_margin"] is None

    # Súčty po menách, žiadne miešanie EUR a CZK.
    totals = {t["currency"]: t for t in ov["totals"]}
    eur, czk = totals["EUR"], totals["CZK"]
    assert eur["project_count"] == 3 and czk["project_count"] == 1
    assert D(eur["contract_value"]) == D("101000.00") and D(eur["planned_cost"]) == D("12550.00")
    assert D(eur["actual_cost"]) == D("11600.00") + D("1234.56") + D("0.01")   # P1 tu nemá náklad 1000 na B
    assert D(eur["forecast_cost"]) == D("14250.00") + D("1234.56") + D("0.01")
    # Marža firmy iba z projektov so zmluvnou cenou: 85 750,00 + (−234,56) = 85 515,44 ; / 101 000 = 84,67 %
    assert D(eur["forecast_margin"]) == D("85515.44") and D(eur["forecast_margin_pct"]) == D("84.67")
    # P1 má prekročenú položku A, ale celkovo 11 600 < 12 550, preto nie je „nad rozpočtom“.
    assert eur["over_budget_count"] == 0 and eur["negative_forecast_count"] == 1
    assert D(czk["actual_cost"]) == D("100.00") and D(czk["forecast_margin"]) == D("400.00")

    # Mesačné náklady: 12 mesiacov (01/2026 – 12/2026), storno a staršie náklady sa nepočítajú.
    assert ov["month_from"] == "2026-01" and ov["month_to"] == "2026-12"
    eur_months = {m["month"]: D(m["amount"]) for m in ov["monthly_costs"] if m["currency"] == "EUR"}
    assert len(eur_months) == 12
    assert eur_months["2026-10"] == D("6000.00") and eur_months["2026-11"] == D("4900.00")
    assert eur_months["2026-12"] == D("500") + D("200") + D("1234.56")
    assert eur_months["2026-01"] == 0
    assert sum(eur_months.values()) == D(eur["actual_cost"]) - D("0.01")

    # Filter podľa stavu.
    r = await overview(client, owner, oid, status="preparation")
    assert [p["project_id"] for p in r.json()["projects"]] == [p3["id"]]
    r = await client.get(f"{API}/organizations/{oid}/dashboard/economics?status=in_progress&status=preparation",
                         headers=owner.headers)
    assert len(r.json()["projects"]) == 4
    assert (await overview(client, owner, oid, status="neexistuje")).status_code == 422


async def test_overview_permissions(client):
    owner = Actor(unique_email("dash-perm"))
    org = await register(client, owner, 4000002)
    oid = org["id"]
    p1 = await new_project(client, owner, oid, "L-001", contract_value="1000.00")
    p2 = await new_project(client, owner, oid, "L-002", contract_value="2000.00")
    await add_cost(client, owner, p1["id"], "100", "other")
    await add_cost(client, owner, p2["id"], "300", "other")
    site = await invite_and_join(client, owner, oid, "site_manager", [p1["id"]])
    accountant = await invite_and_join(client, owner, oid, "accountant")
    worker = await invite_and_join(client, owner, oid, "employee", [p1["id"]])

    ov = (await overview(client, site, oid)).json()
    assert [p["project_id"] for p in ov["projects"]] == [p1["id"]]
    assert ov["margin_visible"] is False and ov["totals"][0]["forecast_margin"] is None
    assert D(ov["totals"][0]["actual_cost"]) == D("100.00")

    ov = (await overview(client, accountant, oid)).json()
    assert len(ov["projects"]) == 2 and ov["margin_visible"] is False

    ov = (await overview(client, worker, oid)).json()
    assert ov["projects"] == [] and ov["totals"] == [] and ov["monthly_costs"] == []

    stranger = Actor(unique_email("dash-x"))
    await register(client, stranger, 4000003, "Cudzia")
    assert (await overview(client, stranger, oid)).status_code == 403
