"""MVP 2: sklad – vážený priemer, výdaj na stavbu (náklad), inventúra, storno, roly, izolácia, súbežnosť.
Hodnoty sú vypočítané ručne (Decimal, nie float)."""
import threading
from datetime import date, timedelta
from decimal import Decimal as D

import psycopg
import pytest

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio
TODAY = str(date.today())


async def warehouse(client, actor, org_id, code="HL", expect=201, **extra):
    r = await client.post(f"{API}/organizations/{org_id}/warehouses", headers=actor.headers,
                          json={"code": code, "name": f"Sklad {code}", **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def material(client, actor, org_id, code="CEM", unit="vrece", expect=201, **extra):
    r = await client.post(f"{API}/organizations/{org_id}/materials", headers=actor.headers,
                          json={"code": code, "name": f"Materiál {code}", "unit": unit, **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def receive(client, actor, wh, mat, qty, price, expect=201, **extra):
    r = await client.post(f"{API}/warehouses/{wh}/receipts", headers=actor.headers, json={
        "material_id": mat, "quantity": qty, "unit_price": price, "movement_date": TODAY, **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def issue(client, actor, wh, mat, qty, project, expect=201, **extra):
    r = await client.post(f"{API}/warehouses/{wh}/issues", headers=actor.headers, json={
        "material_id": mat, "quantity": qty, "project_id": project, "movement_date": TODAY, **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def adjust(client, actor, wh, mat, counted, expect=201, **extra):
    r = await client.post(f"{API}/warehouses/{wh}/adjustments", headers=actor.headers, json={
        "material_id": mat, "counted_quantity": counted, "movement_date": TODAY, "note": "Inventúra 12/2026", **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def reverse(client, actor, mv, expect=201, reason="Chybný zápis"):
    r = await client.post(f"{API}/stock-movements/{mv}/reverse", headers=actor.headers, json={"reason": reason})
    assert r.status_code == expect, r.text
    return r.json()


async def level(client, actor, org_id, wh, mat):
    rows = (await client.get(f"{API}/organizations/{org_id}/stock", headers=actor.headers,
                             params={"warehouse_id": wh, "material_id": mat, "include_empty": "true"})).json()
    return (D(rows[0]["quantity"]), D(rows[0]["value"])) if rows else (D(0), D(0))


async def actual_cost(client, actor, project_id):
    return D((await client.get(f"{API}/projects/{project_id}/indicators", headers=actor.headers)).json()["actual_cost"])


# ------------------------------------------------------------ ocenenie a náklady stavby
async def test_weighted_average_issue_and_project_cost(client):
    owner = Actor(unique_email("st-avg"))
    org = await register(client, owner, 8100001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "S-001")
    wh = (await warehouse(client, owner, oid))["id"]
    cem = await material(client, owner, oid, "CEM", min_quantity="20")
    m = cem["id"]

    r1 = await receive(client, owner, wh, m, "10", "10", supplier_name="Stavebniny a.s.", document_number="DL-1")
    assert r1["kind"] == "receipt" and D(r1["amount"]) == D("100.00") and D(r1["unit_cost"]) == D("10.0000")
    r2 = await receive(client, owner, wh, m, "5", "13.3333")              # 66,6665 -> 66,67
    assert D(r2["amount"]) == D("66.67")
    assert await level(client, owner, oid, wh, m) == (D(15), D("166.67"))
    st = (await client.get(f"{API}/organizations/{oid}/stock", headers=owner.headers)).json()
    assert D(st[0]["average_cost"]) == D("11.1113")

    # 4 × 166,67 / 15 = 44,4453 -> 44,45 ; zvyšok 11 ks za 122,22
    i1 = await issue(client, owner, wh, m, "4", p["id"], budget_code="001")
    assert D(i1["quantity"]) == D(-4) and D(i1["amount"]) == D("-44.45") and i1["project_number"] == "S-001"
    assert await level(client, owner, oid, wh, m) == (D(11), D("122.22"))
    # Záporný stav nie je dovolený.
    await issue(client, owner, wh, m, "11.0001", p["id"], expect=422)
    # Výdaj celého zostatku vezme celú hodnotu (žiadny zvyšok po zaokrúhlení).
    i2 = await issue(client, owner, wh, m, "11", p["id"])
    assert D(i2["amount"]) == D("-122.22")
    assert await level(client, owner, oid, wh, m) == (D(0), D(0))
    # Na stavbe je presne hodnota prijatého materiálu, náklad je typu materiál so zdrojom sklad.
    assert await actual_cost(client, owner, p["id"]) == D("166.67")
    costs = (await client.get(f"{API}/projects/{p['id']}/costs", headers=owner.headers)).json()["items"]
    assert sorted((c["source"], c["cost_type"], c["budget_code"] or "", D(c["amount"])) for c in costs) == [
        ("warehouse", "material", "", D("122.22")), ("warehouse", "material", "001", D("44.45"))]
    # Pod minimálnou zásobou.
    low = (await client.get(f"{API}/organizations/{oid}/materials?below_minimum=true", headers=owner.headers)).json()
    assert [x["code"] for x in low] == ["CEM"]

    # Materiál s nulovou cenou: výdaj bez nákladu.
    free = (await material(client, owner, oid, "VZOR", "ks"))["id"]
    await receive(client, owner, wh, free, "2", "0")
    z = await issue(client, owner, wh, free, "1", p["id"])
    assert D(z["amount"]) == 0
    assert await actual_cost(client, owner, p["id"]) == D("166.67")

    # Validácie: budúci dátum, nulové množstvo, duplicitný kód, zmena MJ po pohyboch, zrušenie skladu so zásobou.
    tomorrow = str(date.today() + timedelta(days=1))
    await receive(client, owner, wh, m, "1", "1", movement_date=tomorrow, expect=422)
    await receive(client, owner, wh, m, "0", "1", expect=422)
    await material(client, owner, oid, "cem", expect=409)
    await warehouse(client, owner, oid, "hl", expect=409)
    r = await client.patch(f"{API}/materials/{m}", headers=owner.headers, json={"unit": "kg", "version": cem["version"]})
    assert r.status_code == 409
    whd = (await client.get(f"{API}/organizations/{oid}/warehouses", headers=owner.headers)).json()[0]
    assert D(whd["stock_value"]) == 0  # CEM vydaný celý, VZOR má nulovú hodnotu
    r = await client.patch(f"{API}/warehouses/{wh}", headers=owner.headers, json={"is_active": False, "version": whd["version"]})
    assert r.status_code == 409  # 1 ks VZOR stále na sklade

    # Projekt v inej mene než sklad firmy.
    czk = await new_project(client, owner, oid, "S-002", currency="CZK")
    await receive(client, owner, wh, m, "1", "5")
    await issue(client, owner, wh, m, "1", czk["id"], expect=422)


# ------------------------------------------------------------ storno a inventúra
async def test_reversal_and_inventory(client):
    owner = Actor(unique_email("st-rev"))
    org = await register(client, owner, 8100002)
    oid = org["id"]
    p = await new_project(client, owner, oid, "S-003")
    wh = (await warehouse(client, owner, oid))["id"]
    m = (await material(client, owner, oid))["id"]

    rc = await receive(client, owner, wh, m, "10", "7.5")      # 75,00
    iss = await issue(client, owner, wh, m, "3", p["id"])      # 22,50
    assert await actual_cost(client, owner, p["id"]) == D("22.50")
    # Príjem s nasledujúcim pohybom nejde stornovať; výdaj áno, náklad stavby sa archivuje.
    await reverse(client, owner, rc["id"], expect=409)
    rv = await reverse(client, owner, iss["id"])
    assert rv["reverses_id"] == iss["id"] and D(rv["quantity"]) == D(3) and D(rv["amount"]) == D("22.50")
    assert rv["note"] == "Storno: Chybný zápis"
    assert await level(client, owner, oid, wh, m) == (D(10), D("75.00"))
    assert await actual_cost(client, owner, p["id"]) == D(0)
    await reverse(client, owner, iss["id"], expect=409)        # dvakrát nie
    await reverse(client, owner, rv["id"], expect=409)         # storno storna nie
    await reverse(client, owner, iss["id"], reason="x", expect=422)
    # Posledný príjem stornovať možno (po storne výdaja je posledným pohybom storno, preto nový príjem).
    rc2 = await receive(client, owner, wh, m, "2", "9")        # 18,00 -> 12 ks / 93,00
    await reverse(client, owner, rc2["id"])
    assert await level(client, owner, oid, wh, m) == (D(10), D("75.00"))

    # Inventúra: manko v priemernej cene, prebytok v priemernej cene, zhoda a chýbajúci dôvod odmietnuté.
    a1 = await adjust(client, owner, wh, m, "9.5")             # -0,5 × 7,5 = -3,75
    assert D(a1["quantity"]) == D("-0.5") and D(a1["amount"]) == D("-3.75")
    a2 = await adjust(client, owner, wh, m, "10")              # +0,5 × 7,5 = 3,75
    assert D(a2["amount"]) == D("3.75")
    await adjust(client, owner, wh, m, "10", expect=422)
    await adjust(client, owner, wh, m, "11", note="x", expect=422)
    # Inventúra na nulu a prebytok na prázdnom sklade vyžaduje cenu.
    await adjust(client, owner, wh, m, "0")
    assert await level(client, owner, oid, wh, m) == (D(0), D(0))
    await adjust(client, owner, wh, m, "4", expect=422)
    a3 = await adjust(client, owner, wh, m, "4", unit_price="2.125")   # 8,50
    assert D(a3["amount"]) == D("8.50")

    # Pohyby sa listujú od najnovšieho; filter podľa stavby.
    mv = (await client.get(f"{API}/organizations/{oid}/stock-movements", headers=owner.headers)).json()
    assert mv[0]["id"] == a3["id"] and len(mv) == 9
    by_project = (await client.get(f"{API}/organizations/{oid}/stock-movements", headers=owner.headers,
                                   params={"project_id": p["id"]})).json()
    assert {x["id"] for x in by_project} == {iss["id"], rv["id"]}

    # Priamo v databáze nemožno meniť stav, pohyby ani náklady zo skladu.
    with psycopg.connect(TEST_DSN) as conn:
        def as_owner():
            conn.execute("SET ROLE authenticated")
            conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
        for stmt in (f"UPDATE stock.balances SET quantity = 1000 WHERE warehouse_id = '{wh}'",
                     f"UPDATE stock.movements SET amount = 0 WHERE id = '{rc['id']}'",
                     f"DELETE FROM stock.movements WHERE id = '{rc['id']}'",
                     f"UPDATE controlling.cost_entries SET record_status = 'active' WHERE project_id = '{p['id']}'",
                     f"INSERT INTO controlling.cost_entries (organization_id, project_id, entry_date, cost_type, amount, description,"
                     f" source) VALUES ('{oid}', '{p['id']}', current_date, 'material', 1, 'x', 'warehouse')",
                     f"INSERT INTO stock.movements (organization_id, warehouse_id, material_id, kind, movement_date, quantity, amount,"
                     f" currency) VALUES ('{oid}', '{wh}', '{m}', 'receipt', current_date, 1, 0, 'EUR')"):
            as_owner()
            with pytest.raises(psycopg.Error):
                conn.execute(stmt)
            conn.rollback()


# ------------------------------------------------------------ roly a izolácia
async def test_roles_and_isolation(client):
    owner = Actor(unique_email("st-role"))
    org = await register(client, owner, 8100003)
    oid = org["id"]
    p1 = await new_project(client, owner, oid, "S-004")
    p2 = await new_project(client, owner, oid, "S-005")
    keeper = await invite_and_join(client, owner, oid, "warehouse")
    site = await invite_and_join(client, owner, oid, "site_manager", [p1["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p1["id"]])
    acc = await invite_and_join(client, owner, oid, "accountant")
    worker = await invite_and_join(client, owner, oid, "employee", [p1["id"]])

    # Skladník spravuje sklad a katalóg a vydáva na každú stavbu.
    wh = (await warehouse(client, keeper, oid))["id"]
    m = (await material(client, keeper, oid))["id"]
    await receive(client, keeper, wh, m, "100", "3")
    await issue(client, keeper, wh, m, "1", p2["id"])
    # Stavbyvedúci prijme a vydá iba na pridelenú stavbu; nespravuje katalóg, inventúru ani storno.
    await receive(client, site, wh, m, "1", "3")
    i = await issue(client, site, wh, m, "2", p1["id"])
    await issue(client, site, wh, m, "2", p2["id"], expect=403)
    await warehouse(client, site, oid, "X", expect=403)
    await material(client, site, oid, "X", expect=403)
    await adjust(client, site, wh, m, "1", expect=403)
    await reverse(client, site, i["id"], expect=403)
    # Majster vydá na pridelenú stavbu, ale neprijíma.
    await issue(client, foreman, wh, m, "1", p1["id"])
    await receive(client, foreman, wh, m, "1", "1", expect=403)
    # Účtovník spravuje (inventúra, storno), ale nevydáva.
    await issue(client, acc, wh, m, "1", p1["id"], expect=403)
    await reverse(client, acc, i["id"])
    # Zamestnanec sklad nevidí.
    assert (await client.get(f"{API}/organizations/{oid}/warehouses", headers=worker.headers)).json() == []
    assert (await client.get(f"{API}/organizations/{oid}/stock", headers=worker.headers)).json() == []
    await receive(client, worker, wh, m, "1", "1", expect=404)
    await issue(client, worker, wh, m, "1", p1["id"], expect=404)

    # Stav: 100 + 1 - 1 - 2 - 1 + 2 (storno) = 99 ks.
    assert (await level(client, owner, oid, wh, m))[0] == D(99)

    # Iná firma: nič nevidí; nemôže použiť cudzí materiál ani vydať na cudziu stavbu.
    other = Actor(unique_email("st-other"))
    org_b = await register(client, other, 8100004)
    wh_b = (await warehouse(client, other, org_b["id"]))["id"]
    m_b = (await material(client, other, org_b["id"]))["id"]
    await receive(client, other, wh_b, m_b, "5", "1")
    assert (await client.get(f"{API}/organizations/{oid}/warehouses", headers=other.headers)).json() == []
    assert (await client.get(f"{API}/organizations/{oid}/stock-movements", headers=other.headers)).json() == []
    await receive(client, other, wh, m, "1", "1", expect=404)
    await receive(client, other, wh_b, m, "1", "1", expect=404)
    await issue(client, other, wh_b, m_b, "1", p1["id"], expect=404)
    await reverse(client, other, i["id"], expect=404)
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{other.id}"}}',))
        assert conn.execute("SELECT count(*) FROM stock.movements WHERE organization_id = %s", (oid,)).fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM stock.balances WHERE organization_id = %s", (oid,)).fetchone()[0] == 0


async def test_concurrent_issues_cannot_go_negative(client):
    """Dva súbežné výdaje po 6 ks z 10 ks: druhý počká na zámok zásoby a je odmietnutý."""
    owner = Actor(unique_email("st-conc"))
    org = await register(client, owner, 8100005)
    oid = org["id"]
    p = await new_project(client, owner, oid, "S-006")
    wh = (await warehouse(client, owner, oid))["id"]
    m = (await material(client, owner, oid))["id"]
    await receive(client, owner, wh, m, "10", "1")

    def connect():
        c = psycopg.connect(TEST_DSN)
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
        return c

    stmt = "SELECT stock.issue(%s, %s, 6, %s, NULL, current_date, NULL)"
    args = (wh, m, p["id"])
    first, second = connect(), connect()
    result: dict = {}

    def run_second():
        try:
            second.execute(stmt, args)
            second.commit()
            result["ok"] = True
        except psycopg.Error as e:
            second.rollback()
            result["err"] = str(e)

    first.execute(stmt, args)
    t = threading.Thread(target=run_second)
    t.start()
    t.join(0.5)
    assert t.is_alive(), "druhý výdaj mal čakať na zámok"
    first.commit()
    t.join(5)
    first.close()
    second.close()
    assert "Na sklade je iba 4" in result.get("err", ""), result
    assert await level(client, owner, oid, wh, m) == (D(4), D("4.00"))
    assert await actual_cost(client, owner, p["id"]) == D("6.00")
