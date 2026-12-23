# ruff: noqa: E501 – dlhé riadky scenárov
"""Rozšírený sklad: pozície, QR, ochrana proti dvojitému zápisu, schvaľovanie, presun, vrátenie, výpožičky, inventúra, etikety."""
import asyncio
import io
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from uuid import uuid4

import psycopg
import pytest
from pypdf import PdfReader

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_stock import actual_cost, issue, level, material, reverse, warehouse

pytestmark = pytest.mark.asyncio


async def call(client, actor, method, path, expect=200, **kw):
    r = await client.request(method, f"{API}{path}", headers=actor.headers, **kw)
    assert r.status_code == expect, (r.status_code, r.text)
    return r.json() if r.content and "json" in r.headers.get("content-type", "") else r


async def op(client, actor, org, kind, wh, mat, qty, expect=200, op_id=None, **extra):
    return await call(client, actor, "POST", f"/organizations/{org}/stock/operations", expect, json={
        "id": op_id or str(uuid4()), "kind": kind, "warehouse_id": wh, "material_id": mat, "quantity": str(qty), **extra})


async def location(client, actor, wh, code, **extra):
    return await call(client, actor, "POST", f"/warehouses/{wh}/locations", 201, json={"code": code, **extra})


async def places(client, actor, mat):
    rows = (await call(client, actor, "GET", f"/materials/{mat}/places"))["places"]
    return {(r["warehouse_code"], r["location_code"]): D(r["quantity"]) for r in rows}


async def employee(client, owner, org, name):
    return (await call(client, owner, "POST", f"/organizations/{org}/employees", 201, json={"first_name": "Ján", "last_name": name}))["id"]


async def test_locations_transfer_return_and_costs(client):
    owner = Actor(unique_email("so-move"))
    oid = (await register(client, owner, 8491001))["id"]
    p = await new_project(client, owner, oid, "SO-1")
    a = (await warehouse(client, owner, oid, "HL", gps_lat=48.1, gps_lng=17.1))["id"]
    b = (await warehouse(client, owner, oid, "ST", kind="site"))["id"]
    m = (await material(client, owner, oid, "CEM", category="Suchý materiál", manufacturer="Cemix", catalog_number="C-1", purchase_price="5"))["id"]
    zone = (await call(client, owner, "POST", f"/warehouses/{a}/zones", 201, json={"code": "A", "name": "Hala A"}))["id"]
    l1 = (await location(client, owner, a, "A-01", zone_id=zone, rack="R1"))["id"]
    l2 = (await location(client, owner, a, "A-02", zone_id=zone, rack="R1"))["id"]
    other = (await location(client, owner, b, "S-01"))["id"]

    r = await op(client, owner, oid, "receive", a, m, 100, location_id=l1)       # cena z karty položky
    assert r["status"] == "done" and r["doc_no"].startswith("PRI-") and r["quantity_after"] == 100
    assert await level(client, owner, oid, a, m) == (D(100), D(500))
    await op(client, owner, oid, "receive", a, m, 10, unit_price="5")
    assert await places(client, owner, m) == {("HL", "A-01"): D(100), ("HL", None): D(10)}
    # Pozícia z iného skladu sa nedá použiť.
    await op(client, owner, oid, "receive", a, m, 1, location_id=other, expect=404)
    # Výdaj viac, než je bez pozície, vezme jedinú obsadenú pozíciu; pri viacerých treba pozíciu vybrať.
    await op(client, owner, oid, "issue", a, m, 20, project_id=p["id"])
    assert await places(client, owner, m) == {("HL", "A-01"): D(80), ("HL", None): D(10)}
    await op(client, owner, oid, "transfer", a, m, 30, location_id=l1, to_location_id=l2, reason="Uvoľnenie miesta")
    e = await op(client, owner, oid, "issue", a, m, 20, project_id=p["id"], expect=422)
    assert "Vyberte pozíciu" in e["detail"]
    e = await op(client, owner, oid, "issue", a, m, 31, project_id=p["id"], location_id=l2, expect=422)
    assert "je tam 30" in e["detail"]
    assert await actual_cost(client, owner, p["id"]) == D(100)

    # Presun do iného skladu nevytvorí náklad, hodnota sa zachová.
    t = await op(client, owner, oid, "transfer", a, m, 30, location_id=l2, to_warehouse_id=b, to_location_id=other)
    assert len(t["movement_ids"]) == 2 and t["doc_no"].startswith("PRE-")
    assert await level(client, owner, oid, a, m) == (D(60), D(300)) and await level(client, owner, oid, b, m) == (D(30), D(150))
    assert await actual_cost(client, owner, p["id"]) == D(100)
    await reverse(client, owner, t["movement_ids"][0], expect=409)
    doc = await call(client, owner, "GET", f"/stock-movements/{t['movement_ids'][0]}/document")
    text = PdfReader(io.BytesIO(doc.content)).pages[0].extract_text()
    assert t["doc_no"] in text and "Presunka" in text

    # Vrátenie zo stavby zníži náklad, nedá sa vrátiť viac, než bolo vydané, a výdaj sa potom nedá stornovať.
    await op(client, owner, oid, "return", a, m, 21, project_id=p["id"], expect=422)
    rv = await op(client, owner, oid, "return", a, m, 5, project_id=p["id"])
    assert await actual_cost(client, owner, p["id"]) == D(75)
    mv = await call(client, owner, "GET", f"/stock-movements/{rv['movement_ids'][0]}")
    assert (mv["kind"], D(mv["quantity_before"]), D(mv["quantity_after"])) == ("return", D(60), D(65))
    first = [x for x in await call(client, owner, "GET", f"/organizations/{oid}/stock-movements?kind=issue")][0]
    await reverse(client, owner, first["id"], expect=409)

    # Odpis je strata skladu, stavbu nezaťaží; reklamácia tiež nie.
    await op(client, owner, oid, "writeoff", a, m, 2, location_id=l1, reason="Zmoknuté vrecia")
    await op(client, owner, oid, "complaint", a, m, 1, location_id=l1, reason="Roztrhané", supplier_name="Stavebniny")
    assert await actual_cost(client, owner, p["id"]) == D(75)
    lg = await call(client, owner, "GET", f"/projects/{p['id']}/logistics")
    assert D(lg["material_cost"]) == 75 and D(lg["transport_cost"]) == 0 and D(lg["materials"][0]["returned"]) == 5

    # QR: token sa pri premenovaní ani presune nemení; pozícia s materiálom sa nedá zrušiť.
    card = await call(client, owner, "GET", f"/materials/{m}")
    got = await call(client, owner, "GET", f"/stock/qr/{card['qr_token']}")
    assert got["material_id"] == m
    card2 = await call(client, owner, "PATCH", f"/materials/{m}", json={"name": "Cement nový", "code": "CEM2", "version": card["version"]})
    assert card2["qr_token"] == card["qr_token"] and len(card["qr_token"]) == 24
    loc = [x for x in await call(client, owner, "GET", f"/organizations/{oid}/stock/locations") if x["id"] == l1][0]
    assert (await call(client, owner, "GET", f"/stock/qr/{loc['qr_token']}"))["location_id"] == l1
    await call(client, owner, "PATCH", f"/stock/locations/{l1}", 409, json={"is_active": False, "version": loc["version"]})
    # Súčet pozícií a množstva bez pozície vždy sedí so stavom skladu aj so súčtom pohybov.
    with psycopg.connect(TEST_DSN) as conn:
        bad = conn.execute("SELECT count(*) FROM stock.balances b WHERE b.organization_id = %s AND (b.quantity <> (SELECT sum(quantity) FROM stock.movements m WHERE m.warehouse_id = b.warehouse_id"
                           " AND m.material_id = b.material_id) OR b.value <> (SELECT sum(amount) FROM stock.movements m WHERE m.warehouse_id = b.warehouse_id AND m.material_id = b.material_id))", (oid,)).fetchone()[0]
        assert bad == 0
    dash = await call(client, owner, "GET", f"/organizations/{oid}/stock/dashboard")
    assert dash["warehouses"][0]["code"] == "HL" and D(dash["projects"][0]["value"]) == 75
    assert dash["item_count"] == 1 and dash["warehouse_count"] == 2 and dash["warehouses"][1]["items"] == 1

    # Iná firma: QR, pozície, operácie ani doklady nie sú dostupné.
    foreign = Actor(unique_email("so-foreign"))
    fid = (await register(client, foreign, 8491002))["id"]
    fw = (await warehouse(client, foreign, fid))["id"]
    fm = (await material(client, foreign, fid))["id"]
    await call(client, foreign, "GET", f"/stock/qr/{card['qr_token']}", 404)
    await call(client, foreign, "GET", f"/organizations/{oid}/stock/catalog", 403)
    await call(client, foreign, "GET", f"/organizations/{oid}/stock/dashboard", 403)
    await call(client, foreign, "GET", f"/stock-movements/{t['movement_ids'][0]}/document", 404)
    assert (await op(client, foreign, oid, "receive", a, m, 1, expect=403))
    assert (await client.post(f"{API}/organizations/{fid}/stock/operations", headers=foreign.headers, json={
        "id": str(uuid4()), "kind": "receive", "warehouse_id": a, "material_id": m, "quantity": "1"})).status_code in (404, 422)
    await op(client, foreign, fid, "receive", fw, fm, 5, unit_price="1")
    assert (await op(client, foreign, fid, "transfer", fw, fm, 1, to_warehouse_id=b, expect=404))
    assert (await client.post(f"{API}/organizations/{fid}/stock/operations", headers=foreign.headers, json={
        "id": str(uuid4()), "kind": "transfer", "warehouse_id": fw, "material_id": fm, "quantity": "1", "to_location_id": l1})).status_code in (404, 409, 422)


async def test_idempotency_and_offline(client):
    owner = Actor(unique_email("so-idem"))
    oid = (await register(client, owner, 8491003))["id"]
    wh = (await warehouse(client, owner, oid))["id"]
    m = (await material(client, owner, oid))["id"]
    oid_op = str(uuid4())
    # Ten istý zápis odoslaný päťkrát naraz vznikne iba raz.
    results = await asyncio.gather(*(op(client, owner, oid, "receive", wh, m, 10, op_id=oid_op, unit_price="2") for _ in range(5)))
    assert sum(not r["repeated"] for r in results) == 1 and len({r["movement_ids"][0] for r in results}) == 1
    assert await level(client, owner, oid, wh, m) == (D(10), D(20))
    # Rovnaké číslo s inými údajmi sa odmietne.
    await op(client, owner, oid, "receive", wh, m, 11, op_id=oid_op, unit_price="2", expect=409)
    # Neúspešný zápis nezanechá stopu a po oprave sa dá poslať s tým istým číslom.
    p = await new_project(client, owner, oid, "SO-2")
    bad = str(uuid4())
    await op(client, owner, oid, "issue", wh, m, 50, op_id=bad, project_id=p["id"], source="offline", expect=422)
    r = await op(client, owner, oid, "issue", wh, m, 4, op_id=bad, project_id=p["id"], source="offline", occurred_at=(datetime.now(UTC) - timedelta(hours=3)).isoformat())
    assert r["status"] == "done" and r["quantity_after"] == 6
    old = (datetime.now(UTC) - timedelta(days=40)).isoformat()
    await op(client, owner, oid, "issue", wh, m, 1, project_id=p["id"], occurred_at=old, expect=422)
    cat = await call(client, owner, "GET", f"/organizations/{oid}/stock/catalog")
    assert D(cat["places"][0]["quantity"]) == 6 and len(cat["materials"][0]["token"]) == 24 and cat["projects"][0]["id"] == p["id"]
    # Súbežné opakovania sa nesmú navzájom zablokovať (deadlock vznikal približne v 1 z 30 kôl).
    m2 = (await material(client, owner, oid, code="SO-RACE"))["id"]
    for _ in range(60):
        same = str(uuid4())
        results = await asyncio.gather(*(op(client, owner, oid, "receive", wh, m2, 1, op_id=same, unit_price="2") for _ in range(5)))
        assert sum(not r["repeated"] for r in results) == 1
    assert (await level(client, owner, oid, wh, m2))[0] == 60


async def test_approval_roles_and_confirmation(client):
    owner = Actor(unique_email("so-appr"))
    oid = (await register(client, owner, 8491004))["id"]
    p = await new_project(client, owner, oid, "SO-3")
    p2 = await new_project(client, owner, oid, "SO-4")
    keeper = await invite_and_join(client, owner, oid, "warehouse")
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    wh = (await warehouse(client, keeper, oid))["id"]
    m = (await material(client, keeper, oid))["id"]
    await op(client, keeper, oid, "receive", wh, m, 1000, unit_price="10")

    # Skladník nad limit 1 000 € a odpis: vznikne žiadosť, stav sa nezmení. Obísť sa to nedá ani pôvodnou výdajkou.
    big = await op(client, keeper, oid, "issue", wh, m, 100, project_id=p["id"])
    off = await op(client, keeper, oid, "writeoff", wh, m, 1, reason="Poškodené")
    assert big["status"] == off["status"] == "pending" and "hranicu" in big["approval_reason"]
    assert await level(client, owner, oid, wh, m) == (D(1000), D(10000))
    await issue(client, keeper, wh, m, "100", p["id"], expect=409)
    await issue(client, keeper, wh, m, "99", p["id"])
    await call(client, keeper, "POST", f"/stock/requests/{big['id']}/decide", 403, json={"approve": True})
    await call(client, site, "POST", f"/stock/requests/{big['id']}/decide", 403, json={"approve": True})
    pend = await call(client, owner, "GET", f"/organizations/{oid}/stock/requests")
    assert len(pend) == 2 and D(pend[1]["estimated_value"]) == 1000
    ok = await call(client, owner, "POST", f"/stock/requests/{big['id']}/decide", json={"approve": True})
    assert ok["status"] == "done" and ok["quantity_after"] == 801
    await call(client, owner, "POST", f"/stock/requests/{big['id']}/decide", 409, json={"approve": True})
    await call(client, owner, "POST", f"/stock/requests/{off['id']}/decide", 422, json={"approve": False})
    await call(client, owner, "POST", f"/stock/requests/{off['id']}/decide", json={"approve": False, "note": "Doložte fotografiu"})
    assert (await level(client, owner, oid, wh, m))[0] == 801
    mv = await call(client, owner, "GET", f"/stock-movements/{ok['movement_ids'][0]}")
    box = (await client.get(f"{API}/organizations/{oid}/inbox", headers=keeper.headers)).json()
    assert "Skladová operácia zamietnutá" in str(box)

    # Citlivá položka vyžaduje schválenie aj pri malej hodnote a pri presune.
    s = (await material(client, keeper, oid, "MED", requires_approval=True))["id"]
    await op(client, keeper, oid, "receive", wh, s, 5, unit_price="1")
    assert (await op(client, keeper, oid, "issue", wh, s, 1, project_id=p["id"]))["status"] == "pending"

    # Prevzatie: potvrdí stavbyvedúci stavby, nie ten, kto vydal, ani človek bez vzťahu k stavbe.
    assert mv["confirmed_at"] is None
    await call(client, keeper, "POST", f"/stock/receipts/{mv['id']}/confirm", 403)
    await call(client, worker, "GET", f"/stock/receipts/{mv['id']}", 404)
    assert (await call(client, site, "GET", f"/stock/receipts/{mv['id']}"))["can_confirm"]
    await call(client, site, "POST", f"/stock/receipts/{mv['id']}/confirm", 204)
    await call(client, site, "POST", f"/stock/receipts/{mv['id']}/confirm", 403)
    # Určená osoba bez prístupu k skladu dostane upozornenie a vidí iba svoj doklad.
    emp = [e for e in (await call(client, owner, "GET", f"/organizations/{oid}/employees")) if e.get("user_id") == str(worker.id)]
    wid = emp[0]["id"] if emp else (await call(client, owner, "POST", f"/organizations/{oid}/employees", 201, json={"first_name": "Pavol", "last_name": "Robotník", "user_id": str(worker.id)}))["id"]
    i = await op(client, keeper, oid, "issue", wh, m, 1, project_id=p["id"], person_employee_id=wid)
    rec = await call(client, worker, "GET", f"/stock/receipts/{i['movement_ids'][0]}")
    assert rec["can_confirm"] and rec["doc_no"].startswith("VYD-")
    await call(client, worker, "POST", f"/stock/receipts/{i['movement_ids'][0]}/confirm", 204)
    await call(client, worker, "GET", f"/organizations/{oid}/stock/catalog", 403)

    # Stavbyvedúci vydáva a vracia iba na svojej stavbe a nespravuje pozície ani pravidlá.
    await op(client, site, oid, "issue", wh, m, 1, project_id=p2["id"], expect=403)
    await op(client, site, oid, "return", wh, m, 1, project_id=p2["id"], expect=403)
    await op(client, site, oid, "return", wh, m, 1, project_id=p["id"])
    await call(client, site, "POST", f"/warehouses/{wh}/locations", 403, json={"code": "X"})
    st = await call(client, owner, "GET", f"/organizations/{oid}/stock/settings")
    await call(client, keeper, "PATCH", f"/organizations/{oid}/stock/settings", 403, json={"approval_value": None, "version": st["version"]})
    st = await call(client, owner, "PATCH", f"/organizations/{oid}/stock/settings", json={"approval_value": None, "version": st["version"]})
    assert st["approval_value"] is None
    assert (await op(client, keeper, oid, "issue", wh, m, 200, project_id=p["id"]))["status"] == "done"
    # Osobné údaje: skladník dostane iba mená na výber.
    ppl = (await call(client, keeper, "GET", f"/organizations/{oid}/stock/options"))["people"]
    assert ppl and set(ppl[0]) == {"id", "name"}


async def test_tool_loans(client):
    owner = Actor(unique_email("so-loan"))
    oid = (await register(client, owner, 8491005))["id"]
    wh = (await warehouse(client, owner, oid))["id"]
    drill = (await material(client, owner, oid, "VRT", "ks", item_type="tool", serial_number="SN1"))["id"]
    cem = (await material(client, owner, oid, "CEM"))["id"]
    await op(client, owner, oid, "receive", wh, drill, 3, unit_price="200")
    await op(client, owner, oid, "receive", wh, cem, 3, unit_price="1")
    a, b = await employee(client, owner, oid, "Prvý"), await employee(client, owner, oid, "Druhý")
    await op(client, owner, oid, "lend", wh, drill, 2, person_employee_id=a)
    await op(client, owner, oid, "lend", wh, cem, 1, person_employee_id=a, expect=422)
    await op(client, owner, oid, "lend", wh, drill, 2, person_employee_id=b, expect=422)
    held = await call(client, owner, "GET", f"/organizations/{oid}/stock/loans")
    assert [(h["name"], D(h["quantity"])) for h in held] == [("Prvý Ján", D(2))]
    await op(client, owner, oid, "lend_return", wh, drill, 1, person_employee_id=b, expect=422)
    await op(client, owner, oid, "lend_return", wh, drill, 2, person_employee_id=a)
    assert await call(client, owner, "GET", f"/organizations/{oid}/stock/loans") == []
    assert await level(client, owner, oid, wh, drill) == (D(3), D(600))


async def plan(client, actor, oid, wh, expect=201, **extra):
    return await call(client, actor, "POST", f"/organizations/{oid}/stock/inventories", expect, json={
        "warehouse_id": wh, "name": "Inventúra", "starts_on": str(date.today()), "deadline": str(date.today() + timedelta(days=3)), **extra})


async def count(client, actor, inv, mat, qty, expect=200, **extra):
    return await call(client, actor, "POST", f"/stock/inventories/{inv}/counts", expect, json={"id": str(uuid4()), "material_id": mat, "quantity": str(qty), **extra})


async def test_inventory(client):
    owner = Actor(unique_email("so-inv"))
    oid = (await register(client, owner, 8491006))["id"]
    keeper = await invite_and_join(client, owner, oid, "warehouse")
    p = await new_project(client, owner, oid, "SO-6")
    wh = (await warehouse(client, owner, oid))["id"]
    loc = (await location(client, owner, wh, "A-01"))["id"]
    cem, sand, brick, lost = [(await material(client, owner, oid, c))["id"] for c in ("CEM", "PIESOK", "TEHLA", "STRATA")]
    for mat, qty in ((cem, 100), (sand, 50), (brick, 10), (lost, 4)):
        await op(client, owner, oid, "receive", wh, mat, qty, unit_price="5")
    await op(client, owner, oid, "transfer", wh, brick, 10, to_location_id=loc)

    inv = (await plan(client, keeper, oid, wh, blind=True, repeat_months=6))["id"]
    await count(client, keeper, inv, cem, 92, expect=409)                      # ešte nespustená
    assert (await call(client, keeper, "POST", f"/stock/inventories/{inv}/start"))["lines"] == 4
    # Slepá inventúra skladníkovi neukáže evidovaný stav.
    await count(client, keeper, inv, cem, 90)
    c2 = str(uuid4())
    for _ in range(2):                                                         # opakované odoslanie sa nepripočíta dvakrát
        r = await call(client, keeper, "POST", f"/stock/inventories/{inv}/counts", json={"id": c2, "material_id": cem, "quantity": "2", "mode": "add"})
    assert r["repeated"] and r["counted"] == 92
    assert all(x["expected"] is None and x["diff"] is None for x in (await call(client, keeper, "GET", f"/stock/inventories/{inv}"))["lines"])
    # Starší počet z iného telefónu neprepíše novší.
    d = await call(client, owner, "GET", f"/stock/inventories/{inv}")
    late = await count(client, owner, inv, cem, 70, counted_at=d["started_at"])
    assert late["superseded"] and late["counted"] == 92
    await count(client, keeper, inv, cem, 1, counted_at=(datetime.now(UTC) - timedelta(days=1)).isoformat(), expect=409)
    # Počas počítania sa ďalej vydáva; výdaj po spočítaní nesmie vytvoriť falošný rozdiel.
    await count(client, keeper, inv, sand, 50)
    await op(client, owner, oid, "issue", wh, sand, 10, project_id=p["id"])
    # Tehla je na inej pozícii, než hovorí evidencia, a navyše jeden kus.
    await count(client, keeper, inv, brick, 0, location_id=loc)
    await count(client, keeper, inv, brick, 11)
    before = [await level(client, owner, oid, wh, x) for x in (cem, sand, brick, lost)]
    assert before[0] == (D(100), D(500))                                       # počítanie stav nemení
    await call(client, keeper, "POST", f"/stock/inventories/{inv}/submit", 204)
    await count(client, keeper, inv, cem, 100, expect=409)

    d = await call(client, owner, "GET", f"/stock/inventories/{inv}")
    st = {(x["code"], x["location_code"]): (x["state"], x["diff"] and D(x["diff"])) for x in d["lines"]}
    assert st == {("CEM", None): ("shortage", D(-8)), ("PIESOK", None): ("match", 0) if ("PIESOK", None) in st and st[("PIESOK", None)][1] == 0 else ("match", D(0)),
                  ("TEHLA", "A-01"): ("not_found", D(-10)), ("TEHLA", None): ("surplus", D(11)), ("STRATA", None): ("unchecked", None)}
    assert D(d["summary"]["shortage_value"]) == 90 and D(d["summary"]["surplus_value"]) == 55 and d["summary"]["unchecked"] == 1
    # Bez schválenia sa nič nezapíše; skladník schváliť nesmie; zastaraná verzia sa odmietne.
    await call(client, keeper, "POST", f"/stock/inventories/{inv}/approve", 403, json={"version": d["version"]})
    await call(client, owner, "POST", f"/stock/inventories/{inv}/approve", 409, json={"version": d["version"] - 1})
    assert [await level(client, owner, oid, wh, x) for x in (cem, sand, brick, lost)] == before
    # Vrátenie na prepočítanie a opätovné odoslanie.
    line = [x for x in d["lines"] if x["code"] == "CEM"][0]["id"]
    await call(client, owner, "POST", f"/stock/inventories/{inv}/reopen", 204, json={"line_ids": [line], "note": "Skontrolujte paletu pri vchode"})
    await count(client, keeper, inv, cem, 92)
    await call(client, keeper, "POST", f"/stock/inventories/{inv}/submit", 204)
    assert len(await call(client, owner, "GET", f"/stock/inventories/{inv}/lines/{line}/counts")) == 4
    v = (await call(client, owner, "GET", f"/stock/inventories/{inv}"))["version"]
    res = await call(client, owner, "POST", f"/stock/inventories/{inv}/approve", json={"version": v, "note": "Schválené"})
    assert res["corrections"] == 3 and D(str(res["value"])) == D(-35)
    assert await level(client, owner, oid, wh, cem) == (D(92), D(460))
    assert await level(client, owner, oid, wh, sand) == (D(40), D(200))
    assert await level(client, owner, oid, wh, brick) == (D(11), D(55))
    assert await level(client, owner, oid, wh, lost) == (D(4), D(20))           # neskontrolované ostáva
    mv = await call(client, owner, "GET", f"/organizations/{oid}/stock-movements?inventory_id={inv}")
    assert len(mv) == 3 and all(x["kind"] == "adjustment" and x["doc_no"].startswith("INV-") for x in mv)
    # Firemný sklad: manko nezaťaží žiadnu stavbu. Opakovaná inventúra je naplánovaná.
    assert await actual_cost(client, owner, p["id"]) == D(50)
    rows = await call(client, owner, "GET", f"/organizations/{oid}/stock/inventories")
    assert [r["status"] for r in rows] == ["planned", "approved"]
    dash = await call(client, owner, "GET", f"/organizations/{oid}/stock/dashboard")
    assert D(dash["inventory"]["shortage_value"]) == 90 and D(dash["inventory"]["surplus_value"]) == 55


async def test_parallel_inventories_scope_and_project_cost(client):
    owner = Actor(unique_email("so-inv2"))
    oid = (await register(client, owner, 8491007))["id"]
    p = await new_project(client, owner, oid, "SO-7")
    wh = (await warehouse(client, owner, oid, "ST", project_id=p["id"], kind="site"))["id"]
    loc = (await location(client, owner, wh, "A-01"))["id"]
    m = (await material(client, owner, oid, "CEM", category="Suché"))["id"]
    x = (await material(client, owner, oid, "KLIN", category="Spojovací"))["id"]
    await op(client, owner, oid, "receive", wh, m, 100, unit_price="2")
    await op(client, owner, oid, "receive", wh, x, 10, unit_price="1", location_id=loc)
    # Dve inventúry spočítajú to isté manko; po schválení oboch sa zapíše iba raz.
    a = (await plan(client, owner, oid, wh, scope="category", scope_category="suché"))["id"]
    b = (await plan(client, owner, oid, wh, scope="items", scope_materials=[m]))["id"]
    for i in (a, b):
        assert (await call(client, owner, "POST", f"/stock/inventories/{i}/start"))["lines"] == 1
        await count(client, owner, i, m, 92)
    await count(client, owner, a, x, 1, expect=422)                             # mimo rozsahu
    for i in (a, b):
        await call(client, owner, "POST", f"/stock/inventories/{i}/submit", 204)
        v = (await call(client, owner, "GET", f"/stock/inventories/{i}"))["version"]
        await call(client, owner, "POST", f"/stock/inventories/{i}/approve", json={"version": v})
    assert await level(client, owner, oid, wh, m) == (D(92), D(184))
    assert await actual_cost(client, owner, p["id"]) == D(16)                   # manko v sklade stavby je nákladom stavby
    # Pozícia a zóna; neskontrolované vyhlásené za nenájdené; iný schvaľovateľ.
    s = await call(client, owner, "GET", f"/organizations/{oid}/stock/settings")
    await call(client, owner, "PATCH", f"/organizations/{oid}/stock/settings", json={"separate_approver": True, "version": s["version"]})
    z = (await plan(client, owner, oid, wh, scope="location", scope_location_id=loc, kind="extraordinary"))["id"]
    assert (await call(client, owner, "POST", f"/stock/inventories/{z}/start"))["lines"] == 1
    await count(client, owner, z, x, 9, location_id=loc)
    await call(client, owner, "POST", f"/stock/inventories/{z}/submit", 204)
    v = (await call(client, owner, "GET", f"/stock/inventories/{z}"))["version"]
    await call(client, owner, "POST", f"/stock/inventories/{z}/approve", 403, json={"version": v})
    acc = await invite_and_join(client, owner, oid, "accountant")
    await call(client, acc, "POST", f"/stock/inventories/{z}/approve", json={"version": v})
    assert (await level(client, owner, oid, wh, x))[0] == 9
    # Priama úprava stavu v databáze nie je možná.
    with psycopg.connect(TEST_DSN) as conn:
        for stmt in (f"UPDATE stock.location_balances SET quantity = 1 WHERE location_id = '{loc}'", f"UPDATE stock.inventory_lines SET counted = 1 WHERE inventory_id = '{a}'",
                     f"DELETE FROM stock.requests WHERE organization_id = '{oid}'", f"UPDATE stock.qr_codes SET token = '{'0' * 24}' WHERE organization_id = '{oid}'",
                     f"SELECT stock._book('{wh}', '{m}', 5, 1, 'adjustment', current_date, 'x', NULL, false)"):
            conn.execute("SET ROLE authenticated")
            conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(stmt)
            conn.rollback()


async def test_alerts_suggestions_and_needs(client):
    owner = Actor(unique_email("so-alert"))
    oid = (await register(client, owner, 8491008))["id"]
    p = await new_project(client, owner, oid, "SO-8")
    wh = (await warehouse(client, owner, oid))["id"]
    await location(client, owner, wh, "A-01")
    low = (await material(client, owner, oid, "LOW", min_quantity="20"))["id"]
    use = (await material(client, owner, oid, "USE", min_quantity="1", purchase_price="3"))["id"]
    await op(client, owner, oid, "receive", wh, low, 5, unit_price="1")
    await op(client, owner, oid, "receive", wh, use, 200)
    for q in (2, 2, 2, 50):
        await op(client, owner, oid, "issue", wh, use, q, project_id=p["id"])
    await plan(client, owner, oid, wh, starts_on=str(date.today() - timedelta(days=5)), deadline=str(date.today() - timedelta(days=1)))
    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        conn.execute("UPDATE stock.settings SET confirm_days = 0 WHERE organization_id = %s", (oid,))
    kinds = [a["kind"] for a in await call(client, owner, "GET", f"/organizations/{oid}/stock/alerts")]
    assert {"below_minimum", "unusual", "no_location", "inventory_missed", "unconfirmed"} <= set(kinds) and kinds.count("unusual") == 1
    # Potreba stavby na najbližších 30 dní zvýši návrh; už vydané sa odpočíta; vzdialená potreba sa neráta.
    await call(client, owner, "POST", f"/projects/{p['id']}/material-needs", 201, json={"material_id": low, "quantity": "100", "needed_on": str(date.today() + timedelta(days=10))})
    far = await call(client, owner, "POST", f"/projects/{p['id']}/material-needs", 201, json={"material_id": low, "quantity": "999", "needed_on": str(date.today() + timedelta(days=100))})
    await op(client, owner, oid, "issue", wh, low, 5, project_id=p["id"])
    s = {x["code"]: x for x in await call(client, owner, "GET", f"/organizations/{oid}/stock/suggestions")}
    assert D(s["LOW"]["planned_need"]) == 95 and D(s["LOW"]["suggested"]) == 115
    assert "USE" not in s or D(s["USE"]["suggested"]) >= 0
    # AI vychádza z tých istých výpočtov, objednávku nevytvorí a neposiela mená osôb.
    for agent, question, tool, expected in (("material_manager", "Čo treba doobjednať?", "stock", "115"), ("fleet_manager", "Ako sú na tom vozidlá?", "fleet", "Vozidlá a stroje: 0")):
        conv = await call(client, owner, "POST", f"/organizations/{oid}/ai/conversations", 201, json={"agent": agent})
        answer = (await call(client, owner, "POST", f"/ai/conversations/{conv['id']}/messages", json={"question": question}))["messages"][-1]
        assert expected in answer["content"] and "nepodarilo" not in answer["content"] and any(x["tool"] == tool for x in answer["sources"])
    assert await call(client, owner, "GET", f"/organizations/{oid}/purchase-orders") == []
    needs = await call(client, owner, "GET", f"/projects/{p['id']}/material-needs")
    assert len(needs) == 2 and D(needs[0]["issued"]) == 5
    await call(client, owner, "DELETE", f"/stock/needs/{far['id']}?version=1", 204)
    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        conn.execute("SET ROLE service_role")
        n1 = conn.execute("SELECT stock.run_daily()").fetchone()[0]
        conn.execute("SELECT stock.run_daily()")
        conn.execute("RESET ROLE")
        assert n1 >= 1 and conn.execute("SELECT count(*) FROM core.inbox WHERE organization_id = %s AND kind = 'stock_alert'", (oid,)).fetchone()[0] == 1


async def test_labels(client):
    owner = Actor(unique_email("so-label"))
    oid = (await register(client, owner, 8491009))["id"]
    wh = (await warehouse(client, owner, oid, "HL", address="Dlhá 1, Trnava"))["id"]
    w2 = (await warehouse(client, owner, oid, "BA", address="Krátka 2, Bratislava"))["id"]
    z = (await call(client, owner, "POST", f"/warehouses/{wh}/zones", 201, json={"code": "A", "name": "Hala A"}))["id"]
    loc = (await location(client, owner, wh, "A-01", zone_id=z, rack="R1"))["id"]
    ids = []
    for i in range(30):
        m = await material(client, owner, oid, f"MAT-{i:02d}", category="Tehly" if i < 10 else "Káble", manufacturer="Výrobca s veľmi dlhým názvom", item_type="tool" if i == 29 else "consumable")
        ids.append(m["id"])
    await op(client, owner, oid, "receive", wh, ids[0], 5, unit_price="1", location_id=loc)
    await op(client, owner, oid, "receive", w2, ids[1], 5, unit_price="1")

    async def preview(**f):
        return await call(client, owner, "POST", f"/organizations/{oid}/stock/labels", json=f)
    x = await preview()
    assert (x["count"], x["columns"], x["rows"], x["pages"]) == (30, 3, 8, 2)      # A4, 70 × 37 mm
    for f, n in (({"category": "tehly"}, 10), ({"item_type": "tool"}, 1), ({"warehouse_id": wh}, 1), ({"address": "trnava"}, 1), ({"zone_id": z}, 1), ({"rack": "R1"}, 1), ({"location_id": loc}, 1),
                 ({"stock_state": "in_stock"}, 2), ({"stock_state": "empty"}, 28), ({"ids": ids[:3], "copies": 4}, 12), ({"q": "MAT-1"}, 10), ({"target": "locations"}, 1), ({"manufacturer": "nikto"}, 0)):
        assert (await preview(**f))["count"] == n, f
    one = (await preview(ids=[ids[0]]))["items"][0]
    assert one["place"] == "HL / A-01" and one["url"].endswith("/q/" + one["token"])
    r = await call(client, owner, "POST", f"/organizations/{oid}/stock/labels/pdf", json={"skip": 20})
    pdf = PdfReader(io.BytesIO(r.content))
    assert len(pdf.pages) == 3 and "MAT-00" in pdf.pages[0].extract_text()
    r = await call(client, owner, "POST", f"/organizations/{oid}/stock/labels/pdf", json={"ids": ids[:2], "printer": "thermal", "width": 50, "height": 30})
    pdf = PdfReader(io.BytesIO(r.content))
    assert len(pdf.pages) == 2 and round(float(pdf.pages[0].mediabox.width) / 72 * 25.4) == 50 and round(float(pdf.pages[0].mediabox.height) / 72 * 25.4) == 30
    await call(client, owner, "POST", f"/organizations/{oid}/stock/labels/pdf", 422, json={"manufacturer": "nikto"})
    await call(client, owner, "POST", f"/organizations/{oid}/stock/labels", 422, json={"width": 200, "margin_left": 50})


async def test_files(client, s3):
    owner = Actor(unique_email("so-file"))
    oid = (await register(client, owner, 8491010))["id"]
    wh = (await warehouse(client, owner, oid))["id"]
    m = (await material(client, owner, oid))["id"]
    r = await op(client, owner, oid, "receive", wh, m, 1, unit_price="1")
    data = b"\xff\xd8\xff" + b"0" * 100
    for kind, extra in (("photo", {}), ("movement", {"request_id": r["id"]})):
        t = await call(client, owner, "POST", f"/materials/{m}/files", 201, json={"kind": kind, "file_name": "a.jpg", "mime_type": "image/jpeg", "size_bytes": len(data), **extra})
        s3.put_object(Bucket="acm-test", Key=f"org/{oid}/stock/{m}/{t['file_id']}", Body=data)
        await call(client, owner, "POST", f"/stock/files/{t['file_id']}/complete")
        assert "url" in await call(client, owner, "GET", f"/stock/files/{t['file_id']}/download")
    assert (await call(client, owner, "GET", f"/materials/{m}"))["photo_id"]
    assert len((await call(client, owner, "GET", f"/stock-movements/{r['movement_ids'][0]}"))["file_ids"]) == 1
    await call(client, owner, "POST", f"/stock/files/{t['file_id']}/archive", 409)      # doklad pohybu ostáva
    await call(client, owner, "POST", f"/materials/{m}/files", 404, json={"kind": "movement", "request_id": str(uuid4()), "file_name": "a.jpg", "mime_type": "image/jpeg", "size_bytes": 5})
