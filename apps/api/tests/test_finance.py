"""MVP 2: faktúry (prijaté/vydané), úhrady, väzba na náklady stavby a cash flow.
Sumy sa overujú na presných hodnotách vypočítaných ručne (Decimal, nie float)."""
from datetime import date, timedelta
from decimal import Decimal as D

import psycopg
import pytest

from .conftest import TEST_DSN, Actor, ico, unique_email
from .test_budget_controlling import add_item, approve, make_budget
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio
TODAY = date.today()


async def new_invoice(client, actor, project_id, direction="received", expect=201, **extra):
    body = {"direction": direction, "partner_name": "Dodávateľ a.s.", "partner_ico": ico(3100001),
            "issue_date": str(TODAY - timedelta(days=10)), "due_date": str(TODAY + timedelta(days=20)), **extra}
    if direction == "received":
        body.setdefault("number", "2026/" + unique_email("n")[:10])
    r = await client.post(f"{API}/projects/{project_id}/invoices", headers=actor.headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


async def add_line(client, actor, invoice_id, qty, price, rate="23", expect=201, **extra):
    r = await client.post(f"{API}/invoices/{invoice_id}/lines", headers=actor.headers, json={
        "description": f"{qty} × {price}", "quantity": qty, "unit_price": price, "vat_rate": rate, **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def approve_inv(client, actor, invoice_id, expect=200):
    inv = (await client.get(f"{API}/invoices/{invoice_id}", headers=actor.headers)).json()
    r = await client.post(f"{API}/invoices/{invoice_id}/approve", headers=actor.headers, json={"version": inv["version"]})
    assert r.status_code == expect, r.text
    return r.json()


async def pay(client, actor, invoice_id, amount, paid_on=None, expect=201):
    r = await client.post(f"{API}/invoices/{invoice_id}/payments", headers=actor.headers, json={
        "paid_on": str(paid_on or TODAY), "amount": amount})
    assert r.status_code == expect, r.text
    return r.json()


def money(inv: dict) -> tuple:
    return D(inv["total_net"]), D(inv["total_vat"]), D(inv["total_gross"])


# ------------------------------------------------------------ výpočty DPH
async def test_vat_recap_rounding_and_modes(client):
    owner = Actor(unique_email("fi-vat"))
    org = await register(client, owner, 8000001)
    p = await new_project(client, owner, org["id"], "F-001")
    inv = await new_invoice(client, owner, p["id"])
    assert inv["status"] == "draft" and money(inv) == (D(0), D(0), D(0)) and inv["currency"] == "EUR"

    # 3 × 0,02 pri 23 %: DPH po riadkoch by bola 0,00, zo súčtu sadzby 0,06 × 23 % = 0,0138 -> 0,01.
    for _ in range(3):
        await add_line(client, owner, inv["id"], "1", "0.02", "23")
    await add_line(client, owner, inv["id"], "2", "10.10", "5")        # 20,20 ; DPH 1,01
    await add_line(client, owner, inv["id"], "3.3333", "30", "19")     # 99,999 -> 100,00 ; DPH 19,00
    d = (await client.get(f"{API}/invoices/{inv['id']}", headers=owner.headers)).json()
    assert money(d) == (D("120.26"), D("20.02"), D("140.28"))
    assert [(D(r["vat_rate"]), D(r["net"]), D(r["vat"])) for r in d["vat_summary"]] == [
        (D(5), D("20.20"), D("1.01")), (D(19), D("100.00"), D("19.00")), (D(23), D("0.06"), D("0.01"))]
    assert d["remaining"] == "140.28" and d["payment_state"] == "none" and d["can_edit"] and d["can_approve"]

    # Neplatná sadzba a nulové množstvo odmietne validácia; zmazanie riadku prepočíta súčty.
    await add_line(client, owner, inv["id"], "1", "1", "20", expect=422)
    await add_line(client, owner, inv["id"], "0", "1", "23", expect=422)
    last = d["lines"][-1]
    r = await client.delete(f"{API}/invoice-lines/{last['id']}", headers=owner.headers)
    assert r.status_code == 200 and money(r.json()) == (D("20.26"), D("1.02"), D("21.28"))

    # Prenesená daňová povinnosť: riadky so sadzbou > 0 % nie sú dovolené.
    rc = await new_invoice(client, owner, p["id"], vat_mode="reverse_charge")
    await add_line(client, owner, rc["id"], "10", "15.55", "23", expect=422)
    rc = await add_line(client, owner, rc["id"], "10", "15.55", "0")
    assert money(rc) == (D("155.50"), D("0.00"), D("155.50"))
    # Zmena režimu na štandardný je možná; späť na prenesenie s riadkom 23 % nie.
    r = await client.patch(f"{API}/invoices/{rc['id']}", headers=owner.headers, json={"vat_mode": "standard", "version": rc["version"]})
    assert r.status_code == 200
    std = await add_line(client, owner, rc["id"], "1", "100", "23")
    assert money(std) == (D("255.50"), D("23.00"), D("278.50"))
    r = await client.patch(f"{API}/invoices/{rc['id']}", headers=owner.headers,
                           json={"vat_mode": "exempt", "version": std["version"]})
    assert r.status_code == 422

    # Validácie hlavičky: chýbajúce číslo dodávateľa, splatnosť pred vystavením, zlé IČO.
    await new_invoice(client, owner, p["id"], number=None, expect=422)
    await new_invoice(client, owner, p["id"], due_date=str(TODAY - timedelta(days=30)), expect=422)
    await new_invoice(client, owner, p["id"], partner_ico="12345678", expect=422)


async def test_duplicate_received_number_and_currency(client):
    owner = Actor(unique_email("fi-dup"))
    org = await register(client, owner, 8000002)
    p = await new_project(client, owner, org["id"], "F-002")
    await new_invoice(client, owner, p["id"], number="FV-77")
    # Rovnaký dodávateľ (IČO) a číslo -> konflikt; iný dodávateľ s rovnakým číslom je v poriadku.
    await new_invoice(client, owner, p["id"], number="FV-77", expect=409)
    await new_invoice(client, owner, p["id"], number="FV-77", partner_ico=ico(3100002))

    # Mena faktúry sa vždy preberá zo stavby a v databáze ju nemožno zmeniť.
    usd = await new_project(client, owner, org["id"], "F-003", currency="CZK")
    inv = await new_invoice(client, owner, usd["id"])
    assert inv["currency"] == "CZK"
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
        with pytest.raises(psycopg.Error, match="permission denied|menou stavby"):
            conn.execute("UPDATE finance.invoices SET currency = 'EUR' WHERE id = %s", (inv["id"],))


# ------------------------------------------------------------ schválenie, náklady, zámok, storno
async def test_received_invoice_posts_net_costs_and_locks(client):
    owner = Actor(unique_email("fi-appr"))
    org = await register(client, owner, 8000003)
    p = await new_project(client, owner, org["id"], "F-004", contract_value="10000.00")
    b = await make_budget(client, owner, p["id"])
    await add_item(client, owner, b["id"], "001", "1", "1000", "1200", "material")
    await approve(client, owner, b["id"])

    inv = await new_invoice(client, owner, p["id"])
    await approve_inv(client, owner, inv["id"], expect=422)  # bez riadkov
    await add_line(client, owner, inv["id"], "10", "25", "23", budget_code="001", cost_type="material")    # 250
    await add_line(client, owner, inv["id"], "2", "50.005", "23", budget_code="001", cost_type="material")  # 100,01
    await add_line(client, owner, inv["id"], "4", "30", "23", cost_type="labor")                           # 120
    # Zastaraná verzia -> konflikt.
    r = await client.post(f"{API}/invoices/{inv['id']}/approve", headers=owner.headers, json={"version": 1})
    assert r.status_code == 409
    a = await approve_inv(client, owner, inv["id"])
    assert a["status"] == "approved" and a["approved_at"] and not a["can_edit"]
    assert money(a) == (D("470.01"), D("108.10"), D("578.11")) and a["payment_state"] == "unpaid"

    # Náklad stavby je bez DPH, zoskupený podľa položky rozpočtu a typu nákladu.
    costs = (await client.get(f"{API}/projects/{p['id']}/costs", headers=owner.headers)).json()["items"]
    mine = sorted((c["budget_code"] or "", c["cost_type"], D(c["amount"]), c["source"]) for c in costs)
    assert mine == [("", "labor", D("120.00"), "invoice"), ("001", "material", D("350.01"), "invoice")]
    ind = (await client.get(f"{API}/projects/{p['id']}/indicators", headers=owner.headers)).json()
    assert D(ind["actual_cost"]) == D("470.01")

    # Schválená faktúra je uzamknutá (API aj databáza) a náklady z nej nemožno ručne meniť.
    await add_line(client, owner, inv["id"], "1", "1", expect=409)
    r = await client.patch(f"{API}/invoices/{inv['id']}", headers=owner.headers, json={"note": "x", "version": a["version"]})
    assert r.status_code == 409
    assert (await client.delete(f"{API}/invoices/{inv['id']}", headers=owner.headers)).status_code == 409
    assert (await client.delete(f"{API}/invoice-lines/{a['lines'][0]['id']}", headers=owner.headers)).status_code == 409
    await approve_inv(client, owner, inv["id"], expect=409)
    with psycopg.connect(TEST_DSN) as conn:
        def as_owner():
            conn.execute("SET ROLE authenticated")
            conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
        for stmt in (f"UPDATE controlling.cost_entries SET amount = 1 WHERE invoice_id = '{inv['id']}'",
                     f"DELETE FROM controlling.cost_entries WHERE invoice_id = '{inv['id']}'",
                     f"UPDATE finance.invoices SET total_gross = 1 WHERE id = '{inv['id']}'",
                     f"UPDATE finance.invoice_lines SET unit_price = 1 WHERE invoice_id = '{inv['id']}'"):
            as_owner()
            with pytest.raises(psycopg.Error):
                conn.execute(stmt)
            conn.rollback()
        # Ani návrh nemožno priamo prepnúť na schválený.
        draft = await new_invoice(client, owner, p["id"])
        as_owner()
        with pytest.raises(psycopg.Error):
            conn.execute("UPDATE finance.invoices SET status = 'approved' WHERE id = %s", (draft["id"],))
        conn.rollback()

    # Storno: s úhradou nejde, po zrušení úhrady áno; náklady sa archivujú.
    paid = await pay(client, owner, inv["id"], "100.00")
    r = await client.post(f"{API}/invoices/{inv['id']}/cancel", headers=owner.headers, json={"reason": "Chybná faktúra"})
    assert r.status_code == 409
    r = await client.delete(f"{API}/payments/{paid['payments'][0]['id']}", headers=owner.headers)
    assert r.status_code == 200 and D(r.json()["paid_amount"]) == 0
    r = await client.post(f"{API}/invoices/{inv['id']}/cancel", headers=owner.headers, json={"reason": "x"})
    assert r.status_code == 422
    r = await client.post(f"{API}/invoices/{inv['id']}/cancel", headers=owner.headers, json={"reason": "Chybná faktúra"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled" and r.json()["cancel_reason"] == "Chybná faktúra"
    ind = (await client.get(f"{API}/projects/{p['id']}/indicators", headers=owner.headers)).json()
    assert D(ind["actual_cost"]) == D(0)
    # Číslo stornovanej faktúry je možné použiť znova (opravná faktúra od dodávateľa).
    again = await new_invoice(client, owner, p["id"], number=inv["number"])
    assert again["number"] == inv["number"]


async def test_issued_numbering_without_gaps(client):
    owner = Actor(unique_email("fi-num"))
    org = await register(client, owner, 8000004)
    p = await new_project(client, owner, org["id"], "F-005")
    year = TODAY.year
    # Číslo vydanej faktúry sa pri návrhu ignoruje a nemožno ho podvrhnúť.
    a = await new_invoice(client, owner, p["id"], "issued", number="HACK-1", partner_name="Investor s.r.o.")
    assert a["number"] is None
    r = await client.patch(f"{API}/invoices/{a['id']}", headers=owner.headers, json={"number": "X", "version": a["version"]})
    assert r.status_code == 422
    b = await new_invoice(client, owner, p["id"], "issued", partner_name="Investor s.r.o.")
    c = await new_invoice(client, owner, p["id"], "issued", partner_name="Investor s.r.o.")
    for x in (a, b, c):
        await add_line(client, owner, x["id"], "1", "1000")
    # Neúspešné schválenie (zastaraná verzia) nespotrebuje číslo.
    r = await client.post(f"{API}/invoices/{b['id']}/approve", headers=owner.headers, json={"version": 999})
    assert r.status_code == 409
    nums = [(await approve_inv(client, owner, x["id"])) for x in (b, a, c)]
    assert [n["number"] for n in nums] == [f"FA{year}-0001", f"FA{year}-0002", f"FA{year}-0003"]
    assert nums[0]["variable_symbol"] == f"{year}0001"
    # Vydaná faktúra nevytvára náklad stavby.
    costs = (await client.get(f"{API}/projects/{p['id']}/costs", headers=owner.headers)).json()["items"]
    assert costs == []
    # Číselná rada je oddelená pre každú firmu.
    other = Actor(unique_email("fi-num2"))
    org2 = await register(client, other, 8000005)
    p2 = await new_project(client, other, org2["id"], "F-006")
    x = await new_invoice(client, other, p2["id"], "issued")
    await add_line(client, other, x["id"], "1", "1")
    assert (await approve_inv(client, other, x["id"]))["number"] == f"FA{year}-0001"


# ------------------------------------------------------------ úhrady
async def test_payments_states_and_guards(client):
    owner = Actor(unique_email("fi-pay"))
    org = await register(client, owner, 8000006)
    p = await new_project(client, owner, org["id"], "F-007")
    inv = await new_invoice(client, owner, p["id"], "issued")
    await add_line(client, owner, inv["id"], "1", "100")   # 123,00 s DPH
    await pay(client, owner, inv["id"], "10", expect=409)  # návrh sa neuhrádza
    await approve_inv(client, owner, inv["id"])

    await pay(client, owner, inv["id"], "123.01", expect=422)                               # preplatok
    await pay(client, owner, inv["id"], "1", paid_on=TODAY + timedelta(days=1), expect=422)  # budúci dátum
    await pay(client, owner, inv["id"], "0", expect=422)
    d = await pay(client, owner, inv["id"], "23.00")
    assert d["payment_state"] == "partial" and D(d["remaining"]) == D("100.00")
    d = await pay(client, owner, inv["id"], "100.00")
    assert d["payment_state"] == "paid" and D(d["remaining"]) == 0 and D(d["paid_amount"]) == D("123.00")
    await pay(client, owner, inv["id"], "0.01", expect=422)

    # Úhrada sa nedá upraviť, iba zrušiť.
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
        with pytest.raises(psycopg.Error):
            conn.execute("UPDATE finance.payments SET amount = 1 WHERE invoice_id = %s", (inv["id"],))
        conn.rollback()
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
        with pytest.raises(psycopg.Error):
            conn.execute("UPDATE finance.invoices SET paid_amount = 0 WHERE id = %s", (inv["id"],))
    r = await client.delete(f"{API}/payments/{d['payments'][0]['id']}", headers=owner.headers)
    assert r.status_code == 200 and r.json()["payment_state"] == "partial" and D(r.json()["remaining"]) == D("23.00")

    # Filter neuhradených a po splatnosti.
    late = await new_invoice(client, owner, p["id"], issue_date=str(TODAY - timedelta(days=40)),
                             due_date=str(TODAY - timedelta(days=5)))
    await add_line(client, owner, late["id"], "1", "10")
    await approve_inv(client, owner, late["id"])
    lst = (await client.get(f"{API}/organizations/{org['id']}/invoices?overdue=true", headers=owner.headers)).json()
    assert [x["id"] for x in lst] == [late["id"]] and lst[0]["overdue"] is True
    lst = (await client.get(f"{API}/organizations/{org['id']}/invoices?unpaid=true", headers=owner.headers)).json()
    assert {x["id"] for x in lst} == {inv["id"], late["id"]}
    lst = (await client.get(f"{API}/organizations/{org['id']}/invoices?q=Dodáv&direction=received", headers=owner.headers)).json()
    assert [x["id"] for x in lst] == [late["id"]]


# ------------------------------------------------------------ roly a izolácia
async def test_roles_and_isolation(client):
    owner = Actor(unique_email("fi-role"))
    org = await register(client, owner, 8000007)
    oid = org["id"]
    p1 = await new_project(client, owner, oid, "F-008")
    p2 = await new_project(client, owner, oid, "F-009")
    site = await invite_and_join(client, owner, oid, "site_manager", [p1["id"]])
    pm = await invite_and_join(client, owner, oid, "project_manager", [p1["id"]])
    acc = await invite_and_join(client, owner, oid, "accountant")
    worker = await invite_and_join(client, owner, oid, "employee", [p1["id"]])

    # Stavbyvedúci zapíše faktúru svojej stavby, ale neschváli ju ani neuhradí; cudziu stavbu nevidí.
    inv = await new_invoice(client, site, p1["id"])
    await add_line(client, site, inv["id"], "1", "100")
    assert inv["can_approve"] is False
    await approve_inv(client, site, inv["id"], expect=403)
    await new_invoice(client, site, p2["id"], expect=404)
    # Zamestnanec faktúry nevidí vôbec.
    assert (await client.get(f"{API}/invoices/{inv['id']}", headers=worker.headers)).status_code == 404
    assert (await client.get(f"{API}/organizations/{oid}/invoices", headers=worker.headers)).json() == []
    await new_invoice(client, worker, p1["id"], expect=403)

    # Projektový manažér schváli, ale úhradu zapíše iba účtovník (alebo vlastník).
    await approve_inv(client, pm, inv["id"])
    await pay(client, pm, inv["id"], "10", expect=403)
    await pay(client, site, inv["id"], "10", expect=403)
    d = await pay(client, acc, inv["id"], "10")
    assert (await client.delete(f"{API}/payments/{d['payments'][0]['id']}", headers=pm.headers)).status_code == 403
    # Storno smie iba ten, kto smie schvaľovať.
    r = await client.post(f"{API}/invoices/{inv['id']}/cancel", headers=site.headers, json={"reason": "Chyba"})
    assert r.status_code == 403

    # Účtovník vidí všetky stavby, PM iba pridelené; firemný cash flow iba s firemným oprávnením.
    p2inv = await new_invoice(client, acc, p2["id"])
    assert {x["id"] for x in (await client.get(f"{API}/organizations/{oid}/invoices", headers=acc.headers)).json()} == {
        inv["id"], p2inv["id"]}
    assert [x["id"] for x in (await client.get(f"{API}/organizations/{oid}/invoices", headers=pm.headers)).json()] == [inv["id"]]
    rng = f"date_from={TODAY.replace(day=1)}&date_to={TODAY.replace(day=1)}"
    assert (await client.get(f"{API}/organizations/{oid}/cash-flow?{rng}", headers=acc.headers)).status_code == 200
    assert (await client.get(f"{API}/organizations/{oid}/cash-flow?{rng}", headers=site.headers)).status_code == 403
    assert (await client.get(f"{API}/organizations/{oid}/cash-flow?{rng}&project_id={p1['id']}",
                             headers=site.headers)).status_code == 200
    assert (await client.get(f"{API}/organizations/{oid}/cash-flow?{rng}&project_id={p2['id']}",
                             headers=site.headers)).status_code == 403

    # Iná firma nevidí nič a nemôže zapisovať riadky ani úhrady do cudzej faktúry.
    stranger = Actor(unique_email("fi-str"))
    org_b = await register(client, stranger, 8000008)
    assert (await client.get(f"{API}/invoices/{inv['id']}", headers=stranger.headers)).status_code == 404
    assert (await client.get(f"{API}/organizations/{oid}/invoices", headers=stranger.headers)).json() == []
    await add_line(client, stranger, p2inv["id"], "1", "1", expect=404)
    await pay(client, stranger, inv["id"], "1", expect=404)
    assert (await client.get(f"{API}/organizations/{oid}/cash-flow?{rng}", headers=stranger.headers)).status_code == 403
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{stranger.id}"}}',))
        assert conn.execute("SELECT count(*) FROM finance.invoices").fetchone()[0] == 0
        with pytest.raises(psycopg.Error):
            conn.execute("INSERT INTO finance.payments (organization_id, invoice_id, paid_on, amount) VALUES (%s, %s, %s, 1)",
                         (org_b["id"], inv["id"], TODAY))


# ------------------------------------------------------------ cash flow
async def test_cash_flow_monthly(client):
    owner = Actor(unique_email("fi-cf"))
    org = await register(client, owner, 8000009)
    oid = org["id"]
    p = await new_project(client, owner, oid, "F-010")
    this_m = TODAY.replace(day=1)
    next_m = (this_m + timedelta(days=32)).replace(day=1)
    prev_m = (this_m - timedelta(days=1)).replace(day=1)

    # Vydaná 1 230,00 splatná budúci mesiac, uhradená 230,00 tento mesiac.
    out = await new_invoice(client, owner, p["id"], "issued", issue_date=str(this_m), due_date=str(next_m + timedelta(days=4)))
    await add_line(client, owner, out["id"], "1", "1000")
    await approve_inv(client, owner, out["id"])
    await pay(client, owner, out["id"], "230.00", paid_on=this_m)
    # Prijatá 246,00 po splatnosti (minulý mesiac) -> očakávaný výdavok v aktuálnom mesiaci.
    late = await new_invoice(client, owner, p["id"], issue_date=str(prev_m), due_date=str(prev_m + timedelta(days=5)))
    await add_line(client, owner, late["id"], "2", "100")
    await approve_inv(client, owner, late["id"])
    await pay(client, owner, late["id"], "46.00", paid_on=prev_m + timedelta(days=3))
    # Návrh a stornovaná faktúra sa do cash flow nezapočítajú.
    draft = await new_invoice(client, owner, p["id"], "issued")
    await add_line(client, owner, draft["id"], "1", "9999")
    canc = await new_invoice(client, owner, p["id"], "issued")
    await add_line(client, owner, canc["id"], "1", "5000")
    await approve_inv(client, owner, canc["id"])
    r = await client.post(f"{API}/invoices/{canc['id']}/cancel", headers=owner.headers, json={"reason": "Omyl v sume"})
    assert r.status_code == 200

    r = await client.get(f"{API}/organizations/{oid}/cash-flow?date_from={prev_m}&date_to={next_m}", headers=owner.headers)
    assert r.status_code == 200, r.text
    cf = r.json()
    rows = {row["month"]: tuple(D(row[k]) for k in ("income_actual", "expense_actual", "income_expected", "expense_expected"))
            for row in cf["rows"] if row["currency"] == "EUR"}
    assert rows == {
        str(prev_m): (D(0), D("46.00"), D(0), D(0)),
        str(this_m): (D("230.00"), D(0), D(0), D("200.00")),
        str(next_m): (D(0), D(0), D("1000.00"), D(0)),
    }
    assert {k: D(v) for k, v in cf["payables_overdue"].items()} == {"EUR": D("200.00")}
    assert cf["receivables_overdue"] == {}

    # Obdobie musí mať 1 až 36 mesiacov.
    r = await client.get(f"{API}/organizations/{oid}/cash-flow?date_from={next_m}&date_to={prev_m}", headers=owner.headers)
    assert r.status_code == 422
    far = this_m.replace(year=this_m.year + 4)
    r = await client.get(f"{API}/organizations/{oid}/cash-flow?date_from={this_m}&date_to={far}", headers=owner.headers)
    assert r.status_code == 422


async def test_concurrent_payments_cannot_overpay(client):
    """Dve súbežné úhrady po 100 € na faktúru 123 €: druhá musí počkať na prvú a byť odmietnutá."""
    import threading

    owner = Actor(unique_email("fi-conc"))
    org = await register(client, owner, 8000010)
    p = await new_project(client, owner, org["id"], "F-011")
    inv = await new_invoice(client, owner, p["id"], "issued")
    await add_line(client, owner, inv["id"], "1", "100")
    await approve_inv(client, owner, inv["id"])

    def connect():
        c = psycopg.connect(TEST_DSN)
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
        return c

    stmt = "INSERT INTO finance.payments (organization_id, invoice_id, paid_on, amount) VALUES (%s, %s, current_date, 100)"
    args = (org["id"], inv["id"])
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

    first.execute(stmt, args)          # drží zámok faktúry
    t = threading.Thread(target=run_second)
    t.start()
    t.join(0.5)
    assert t.is_alive(), "druhá úhrada mala čakať na zámok"
    first.commit()
    t.join(5)
    first.close()
    second.close()
    assert "prekročila" in result.get("err", ""), result
    d = (await client.get(f"{API}/invoices/{inv['id']}", headers=owner.headers)).json()
    assert D(d["paid_amount"]) == D("100.00") and len(d["payments"]) == 1
