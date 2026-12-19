"""Etapa 3: položkový rozpočet, skutočné náklady, ekonomické ukazovatele.
Výpočty sa overujú na presných hodnotách vypočítaných ručne (Decimal, nie float)."""
import io
from decimal import Decimal as D

import psycopg
import pytest
from openpyxl import load_workbook

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio


async def make_budget(client, actor, project_id, name="Rozpočet", copy_from=None):
    r = await client.post(f"{API}/projects/{project_id}/budgets", headers=actor.headers,
                          json={"name": name, **({"copy_from_id": copy_from} if copy_from else {})})
    assert r.status_code == 201, r.text
    return r.json()


async def add_item(client, actor, budget_id, code, qty, cost, price="0", ctype="other", name=None, expect=201):
    r = await client.post(f"{API}/budgets/{budget_id}/items", headers=actor.headers, json={
        "code": code, "name": name or f"Položka {code}", "unit": "ks", "quantity": qty, "unit_cost": cost,
        "unit_price": price, "cost_type": ctype})
    assert r.status_code == expect, r.text
    return r.json()


async def approve(client, actor, budget_id, expect=200):
    b = (await client.get(f"{API}/budgets/{budget_id}", headers=actor.headers)).json()
    r = await client.post(f"{API}/budgets/{budget_id}/approve", headers=actor.headers, json={"version": b["version"]})
    assert r.status_code == expect, r.text
    return r.json()


async def add_cost(client, actor, project_id, amount, ctype, code=None, expect=201, **extra):
    r = await client.post(f"{API}/projects/{project_id}/costs", headers=actor.headers, json={
        "entry_date": "2026-11-15", "cost_type": ctype, "amount": amount, "budget_code": code,
        "description": f"Náklad {amount}", **extra})
    assert r.status_code == expect, r.text
    return r.json()


# ------------------------------------------------------------ životný cyklus rozpočtu
async def test_budget_lifecycle_rounding_and_lock(client):
    owner = Actor(unique_email("bl-owner"))
    org = await register(client, owner, 2000001)
    p = await new_project(client, owner, org["id"], "R-001", contract_value="50000.00")

    v1 = await make_budget(client, owner, p["id"], "Ponuka")
    assert v1["version_no"] == 1 and v1["status"] == "draft"
    # 3,3333 × 1,5 = 4,99995 -> 5,00 ; 0,3333 × 0,15 = 0,049995 -> 0,05 (zaokrúhlenie polovice nahor)
    i1 = await add_item(client, owner, v1["id"], "001", "3.3333", "1.5", "2", "material")
    i2 = await add_item(client, owner, v1["id"], "002", "0.3333", "0.15", "0.2", "labor")
    assert D(i1["total_cost"]) == D("5.00") and D(i1["total_price"]) == D("6.67")
    assert D(i2["total_cost"]) == D("0.05") and D(i2["total_price"]) == D("0.07")
    # Duplicitný kód v rámci verzie nie je dovolený; neplatné hodnoty odmietne validácia.
    await add_item(client, owner, v1["id"], "001", "1", "1", expect=409)
    await add_item(client, owner, v1["id"], "003", "-1", "1", expect=422)
    await add_item(client, owner, v1["id"], "004", "1", "1.00001", expect=422)
    await add_item(client, owner, v1["id"], "=cmd", "1", "1", expect=422)

    b = (await client.get(f"{API}/budgets/{v1['id']}", headers=owner.headers)).json()
    assert b["item_count"] == 2 and D(b["total_cost"]) == D("5.05") and D(b["total_price"]) == D("6.74")

    # Úprava položky s optimistickým zámkom.
    r = await client.patch(f"{API}/budget-items/{i1['id']}", headers=owner.headers,
                           json={"quantity": "10", "version": i1["version"]})
    assert r.status_code == 200 and D(r.json()["total_cost"]) == D("15.00")
    r = await client.patch(f"{API}/budget-items/{i1['id']}", headers=owner.headers,
                           json={"quantity": "11", "version": i1["version"]})
    assert r.status_code == 409

    # Prázdny rozpočet nejde schváliť, tento áno.
    empty = await make_budget(client, owner, p["id"], "Prázdny")
    await approve(client, owner, empty["id"], expect=422)
    v1 = await approve(client, owner, v1["id"])
    assert v1["status"] == "approved" and v1["approved_at"]

    # Schválený rozpočet je uzamknutý.
    await add_item(client, owner, v1["id"], "009", "1", "1", expect=409)
    r = await client.patch(f"{API}/budget-items/{i2['id']}", headers=owner.headers, json={"quantity": "5", "version": i2["version"]})
    assert r.status_code == 409
    assert (await client.delete(f"{API}/budget-items/{i2['id']}", headers=owner.headers)).status_code == 409
    r = await client.patch(f"{API}/budgets/{v1['id']}", headers=owner.headers, json={"name": "X", "version": v1["version"]})
    assert r.status_code == 409
    assert (await client.delete(f"{API}/budgets/{v1['id']}", headers=owner.headers)).status_code == 409
    await approve(client, owner, v1["id"], expect=409)

    # Nová verzia skopíruje položky; po schválení nahradí predchádzajúcu.
    v3 = await make_budget(client, owner, p["id"], "Zmena 1", copy_from=v1["id"])
    assert v3["version_no"] == 3 and v3["item_count"] == 2 and D(v3["total_cost"]) == D(v1["total_cost"])
    await add_item(client, owner, v3["id"], "003", "2", "100", "120", "subcontract")
    await approve(client, owner, v3["id"])
    versions = {b["version_no"]: b["status"] for b in
                (await client.get(f"{API}/projects/{p['id']}/budgets", headers=owner.headers)).json()}
    assert versions == {3: "approved", 2: "draft", 1: "superseded"}
    # Návrh je možné zmazať.
    assert (await client.delete(f"{API}/budgets/{empty['id']}", headers=owner.headers)).status_code == 204

    # Ani priamo v databáze nemožno obísť schvaľovanie alebo meniť schválený rozpočet.
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
        for stmt in (f"UPDATE budgets.budgets SET status = 'approved' WHERE id = '{v3['id']}'",
                     f"UPDATE budgets.budget_items SET quantity = 1 WHERE budget_id = '{v3['id']}'",
                     f"UPDATE budgets.budgets SET name = 'x' WHERE id = '{v3['id']}'"):
            with pytest.raises(psycopg.Error):
                conn.execute(stmt)
            conn.rollback()
            conn.execute("SET ROLE authenticated")
            conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))


# ------------------------------------------------------------ ukazovatele
async def test_indicators_exact_values(client):
    owner = Actor(unique_email("ind-owner"))
    org = await register(client, owner, 2000002)
    p = await new_project(client, owner, org["id"], "E-001", contract_value="100000.00")

    # Bez rozpočtu a nákladov: nuly a NULL, žiadne delenie nulou.
    r = await client.get(f"{API}/projects/{p['id']}/indicators", headers=owner.headers)
    assert r.status_code == 200, r.text
    ind = r.json()
    assert ind["planned_cost"] is None and ind["budget_consumption_pct"] is None
    assert D(ind["actual_cost"]) == 0 and D(ind["forecast_margin"]) == D("100000.00")

    b = await make_budget(client, owner, p["id"])
    await add_item(client, owner, b["id"], "A", "10", "1000", "1200", "material")     # 10 000 / 12 000
    await add_item(client, owner, b["id"], "B", "100", "25.50", "30", "labor")        #  2 550 /  3 000
    await approve(client, owner, b["id"])

    await add_cost(client, owner, p["id"], "6000", "material", "A")
    await add_cost(client, owner, p["id"], "5000", "material", "A")                   # A prekročená o 1 000
    await add_cost(client, owner, p["id"], "1000", "labor", "B")
    await add_cost(client, owner, p["id"], "-100", "labor", "B", supplier_name="Dobropis")
    await add_cost(client, owner, p["id"], "500", "other")                            # bez kódu
    await add_cost(client, owner, p["id"], "200", "subcontract", "Z")                 # kód mimo rozpočtu
    storno = await add_cost(client, owner, p["id"], "9999", "other", "A")
    r = await client.patch(f"{API}/costs/{storno['id']}", headers=owner.headers, json={"archived": True, "version": 1})
    assert r.status_code == 200 and r.json()["archived"] is True
    await add_cost(client, owner, p["id"], "0", "other", expect=422)

    ind = (await client.get(f"{API}/projects/{p['id']}/indicators", headers=owner.headers)).json()
    expected = {
        "contract_value": "100000.00", "planned_cost": "12550.00", "budget_price_total": "15000.00",
        "contract_vs_budget_price": "85000.00", "planned_margin": "87450.00", "planned_margin_pct": "87.45",
        "actual_cost": "12600.00", "cost_variance": "50.00", "budget_consumption_pct": "100.40",
        "unbudgeted_cost": "700.00", "forecast_cost": "14250.00", "forecast_margin": "85750.00",
        "forecast_margin_pct": "85.75",
    }
    for k, v in expected.items():
        assert D(ind[k]) == D(v), (k, ind[k], v)
    assert ind["approved_budget_version"] == 1
    t = ind["by_cost_type"]
    assert (D(t["material"]["planned_cost"]), D(t["material"]["actual_cost"])) == (D("10000"), D("11000"))
    assert (D(t["labor"]["planned_cost"]), D(t["labor"]["actual_cost"])) == (D("2550"), D("900"))
    assert (D(t["subcontract"]["actual_cost"]), D(t["other"]["actual_cost"]), D(t["equipment"]["actual_cost"])) == \
        (D("200"), D("500"), D("0"))
    items = {i["code"]: i for i in ind["items"]}
    assert D(items["A"]["variance"]) == D("1000") and D(items["A"]["consumption_pct"]) == D("110.00")
    assert D(items["B"]["consumption_pct"]) == D("35.29")                              # 900 / 2550
    assert items["Z"]["in_budget"] is False and items["Z"]["consumption_pct"] is None

    # Súčet nákladov v zozname sedí so súčtom v ukazovateľoch.
    costs = (await client.get(f"{API}/projects/{p['id']}/costs", headers=owner.headers)).json()["items"]
    assert sum(D(c["amount"]) for c in costs) == D(ind["actual_cost"]) and len(costs) == 6
    assert len((await client.get(f"{API}/projects/{p['id']}/costs?include_archived=true",
                                 headers=owner.headers)).json()["items"]) == 7
    # Mena nákladu sa vždy berie z projektu.
    assert {c["currency"] for c in costs} == {"EUR"}


# ------------------------------------------------------------ oprávnenia
async def test_budget_and_cost_permissions(client):
    owner = Actor(unique_email("bp-owner"))
    org = await register(client, owner, 2000003)
    oid = org["id"]
    p1 = await new_project(client, owner, oid, "B-001", contract_value="1000.00")
    p2 = await new_project(client, owner, oid, "B-002")
    site = await invite_and_join(client, owner, oid, "site_manager", [p1["id"]])
    pm = await invite_and_join(client, owner, oid, "project_manager", [p1["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p1["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p1["id"]])
    accountant = await invite_and_join(client, owner, oid, "accountant")

    # Stavbyvedúci pripraví rozpočet a zapíše náklad, ale schváliť ho nesmie.
    b = await make_budget(client, site, p1["id"])
    await add_item(client, site, b["id"], "01", "1", "500", "800")
    await approve(client, site, b["id"], expect=403)
    await add_cost(client, site, p1["id"], "100", "material", "01")
    # Na nepridelenej stavbe nesmie nič.
    r = await client.post(f"{API}/projects/{p2['id']}/budgets", headers=site.headers, json={"name": "x"})
    assert r.status_code == 403
    await add_cost(client, site, p2["id"], "1", "other", expect=404)
    # Projektový manažér pridelenej stavby schváli.
    await approve(client, pm, b["id"])

    # Zamestnanec a majster nevidia rozpočet, náklady ani ekonomiku.
    for actor in (worker, foreman):
        assert (await client.get(f"{API}/projects/{p1['id']}/budgets", headers=actor.headers)).json() == []
        assert (await client.get(f"{API}/budgets/{b['id']}", headers=actor.headers)).status_code == 404
        assert (await client.get(f"{API}/projects/{p1['id']}/costs", headers=actor.headers)).json()["items"] == []
        assert (await client.get(f"{API}/projects/{p1['id']}/indicators", headers=actor.headers)).status_code == 403
        await add_cost(client, actor, p1["id"], "1", "other", expect=403)
        assert (await client.get(f"{API}/budgets/{b['id']}/export?format=csv", headers=actor.headers)).status_code == 404

    # Účtovník vidí všetko a zapisuje náklady, rozpočet nemení.
    assert len((await client.get(f"{API}/projects/{p1['id']}/costs", headers=accountant.headers)).json()["items"]) == 1
    ind = (await client.get(f"{API}/projects/{p1['id']}/indicators", headers=accountant.headers)).json()
    assert D(ind["planned_margin"]) == D("500.00") and D(ind["actual_cost"]) == D("100.00")
    await add_cost(client, accountant, p2["id"], "50", "other")
    r = await client.post(f"{API}/projects/{p1['id']}/budgets", headers=accountant.headers, json={"name": "x"})
    assert r.status_code == 403

    # Iná firma nevidí nič.
    stranger = Actor(unique_email("bp-x"))
    await register(client, stranger, 2000004, "Cudzia firma")
    assert (await client.get(f"{API}/budgets/{b['id']}", headers=stranger.headers)).status_code == 404
    assert (await client.get(f"{API}/projects/{p1['id']}/indicators", headers=stranger.headers)).status_code == 403
    assert (await client.get(f"{API}/projects/{p1['id']}/costs", headers=stranger.headers)).json()["items"] == []
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{stranger.id}"}}',))
        for table in ("budgets.budgets", "budgets.budget_items", "controlling.cost_entries"):
            assert conn.execute(f"SELECT count(*) FROM {table} WHERE organization_id = %s", (oid,)).fetchone()[0] == 0
        with pytest.raises(psycopg.Error):
            conn.execute("SELECT controlling.project_indicators(%s)", (p1["id"],))


# ------------------------------------------------------------ import / export
CSV_OK = (
    "Kód;Oddiel;Názov;MJ;Množstvo;Jednotkový náklad;Jednotková cena;Typ nákladu;Poznámka\r\n"
    "001;Zemné práce;Výkop jamy;m3;125,5;12,40;15,90;stroje;\r\n"
    "002;Zemné práce;=HYPERLINK(\"x\");m3;1;1;1;iné;\r\n"
    "003;Murivo;Murovanie;m2;1 234,25;18,5;24;práca;\r\n"
).encode("utf-8-sig")


async def test_import_export_roundtrip_and_validation(client):
    owner = Actor(unique_email("io-owner"))
    org = await register(client, owner, 2000005)
    p = await new_project(client, owner, org["id"], "I-001")
    b = await make_budget(client, owner, p["id"])

    # Chybný súbor: nič sa neimportuje a chyby majú čísla riadkov.
    bad = ("kod;nazov;mj;mnozstvo;typ_nakladu\n001;Výkop;m3;abc;stroje\n002;;m3;1;neznámy\n003;OK;m3;1;iné\n001;Dup;m3;1;\n"
           ).encode()
    r = await client.post(f"{API}/budgets/{b['id']}/import", headers=owner.headers, files={"file": ("bad.csv", bad, "text/csv")})
    assert r.status_code == 422
    rows = {e["row"] for e in r.json()["errors"]}
    assert rows == {2, 3}
    assert (await client.get(f"{API}/budgets/{b['id']}", headers=owner.headers)).json()["item_count"] == 0
    r = await client.post(f"{API}/budgets/{b['id']}/import", headers=owner.headers,
                          files={"file": ("x.csv", b"meno;priezvisko\nJan;Novak\n", "text/csv")})
    assert r.status_code == 422 and "Chýbajú stĺpce" in r.json()["errors"][0]["message"]

    r = await client.post(f"{API}/budgets/{b['id']}/import", headers=owner.headers,
                          files={"file": ("rozpocet.csv", CSV_OK, "text/csv")})
    assert r.status_code == 200, r.text
    assert r.json()["imported"] == 3
    detail = (await client.get(f"{API}/budgets/{b['id']}", headers=owner.headers)).json()
    # 125,5 × 12,40 = 1 556,20 ; 1 × 1 = 1,00 ; 1 234,25 × 18,5 = 22 833,625 -> 22 833,63
    assert D(detail["total_cost"]) == D("24390.83")
    assert {i["code"]: i["cost_type"] for i in detail["items"]} == {"001": "equipment", "002": "other", "003": "labor"}
    # Opätovný import tých istých kódov v režime pridania je odmietnutý celý.
    r = await client.post(f"{API}/budgets/{b['id']}/import", headers=owner.headers,
                          files={"file": ("rozpocet.csv", CSV_OK, "text/csv")})
    assert r.status_code == 422

    # Export CSV: vzorce sú neutralizované; po reimporte (nahradenie) sedia súčty na cent.
    r = await client.get(f"{API}/budgets/{b['id']}/export?format=csv", headers=owner.headers)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    text = r.content.decode("utf-8-sig")
    assert "'=HYPERLINK" in text and "1234,25" in text
    b2 = await make_budget(client, owner, p["id"], "Reimport")
    r = await client.post(f"{API}/budgets/{b2['id']}/import?mode=replace", headers=owner.headers,
                          files={"file": ("export.csv", r.content, "text/csv")})
    assert r.status_code == 200, r.text
    d2 = (await client.get(f"{API}/budgets/{b2['id']}", headers=owner.headers)).json()
    assert D(d2["total_cost"]) == D(detail["total_cost"]) and D(d2["total_price"]) == D(detail["total_price"])
    assert next(i for i in d2["items"] if i["code"] == "002")["name"] == '=HYPERLINK("x")'

    # Export XLSX je platný zošit s číselnými bunkami a reimport dá rovnaké súčty.
    r = await client.get(f"{API}/budgets/{b['id']}/export?format=xlsx", headers=owner.headers)
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws["A1"].value == "kod" and ws.max_row == 4
    assert str(ws["C3"].value).startswith("'=")
    b3 = await make_budget(client, owner, p["id"], "Z XLSX")
    r = await client.post(f"{API}/budgets/{b3['id']}/import", headers=owner.headers,
                          files={"file": ("export.xlsx", r.content, "application/octet-stream")})
    assert r.status_code == 200, r.text
    d3 = (await client.get(f"{API}/budgets/{b3['id']}", headers=owner.headers)).json()
    assert D(d3["total_cost"]) == D(detail["total_cost"])
