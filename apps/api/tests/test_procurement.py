"""MVP 3: dodávatelia a objednávky – register s kontrolou IČO/IBAN, hodnotenie, návrh → schválenie (limit, nie vlastné)
→ príjem (aj na sklad) → faktúra, zaviazané náklady, storno a uzavretie, roly a izolácia. Sumy sú vypočítané ručne."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from .conftest import Actor, ico, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_finance import add_line as inv_line
from .test_finance import approve_inv, new_invoice
from .test_stock import level, material, warehouse

pytestmark = pytest.mark.asyncio
TODAY = date.today()
YEAR = TODAY.year


async def supplier(client, actor, oid, name="Stavmat s.r.o.", expect=201, **extra):
    r = await client.post(f"{API}/organizations/{oid}/suppliers", headers=actor.headers, json={"name": name, **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def order(client, actor, pid, sup, lines=(), expect=201, **extra):
    r = await client.post(f"{API}/projects/{pid}/purchase-orders", headers=actor.headers,
                          json={"supplier_id": sup, "title": "Objednávka materiálu", "lines": list(lines), **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def get(client, actor, oid_, expect=200):
    r = await client.get(f"{API}/purchase-orders/{oid_}", headers=actor.headers)
    assert r.status_code == expect, r.text
    return r.json()


async def act(client, actor, po_id, action, expect=200, **body):
    if "version" not in body:
        body["version"] = (await get(client, actor, po_id))["version"] if expect != 404 else 1
    r = await client.post(f"{API}/purchase-orders/{po_id}/{action}", headers=actor.headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


async def take(client, actor, po_id, items, expect=200, on=None, **extra):
    r = await client.post(f"{API}/purchase-orders/{po_id}/receive", headers=actor.headers, json={
        "received_on": str(on or TODAY), "lines": [{"line_id": i, "quantity": q} for i, q in items], **extra})
    assert r.status_code == expect, r.text
    return r.json()


async def summary(client, actor, pid, expect=200):
    r = await client.get(f"{API}/projects/{pid}/procurement", headers=actor.headers)
    assert r.status_code == expect, r.text
    return r.json()


def L(desc, qty, price, rate="23", **extra):  # noqa: N802
    return {"description": desc, "quantity": qty, "unit_price": price, "vat_rate": rate, **extra}


# ------------------------------------------------------------ register dodávateľov
async def test_suppliers_register_and_evaluation(client):
    owner = Actor(unique_email("pr-sup"))
    org = await register(client, owner, 8500001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "PR-S1")
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    acc = await invite_and_join(client, owner, oid, "accountant")
    sub = await invite_and_join(client, owner, oid, "subcontractor", [p["id"]])

    s = await supplier(client, owner, oid, ico=ico(8500101), iban="sk31 1200 0000 1987 4263 7541", email="obchod@stavmat.sk",
                       trades="betón, výstuž")
    assert s["iban"] == "SK3112000000198742637541" and s["rating"] is None and s["evaluations"] == 0 and s["can_manage"]
    await supplier(client, owner, oid, name="Iný názov", ico=ico(8500101), expect=409)           # rovnaké IČO vo firme
    bad = ico(8500102)[:7] + str((int(ico(8500102)[7]) + 1) % 10)
    await supplier(client, owner, oid, name="Zlé IČO", ico=bad, expect=422)                       # kontrolná číslica
    await supplier(client, owner, oid, name="Zlý IBAN", iban="SK3112000000198742637542", expect=422)
    await supplier(client, owner, oid, name="Stavmat s.r.o.", expect=201)                       # bez IČO: názov...
    await supplier(client, owner, oid, name="Stavmat s.r.o.", expect=409)                       # ...musí byť jedinečný
    sc = await supplier(client, acc, oid, name="Elektro Novák", kind="subcontractor", ico=ico(8500103))  # účtovník smie
    await supplier(client, site, oid, name="Stavbyvedúci", expect=403)                          # stavbyvedúci iba číta

    r = await client.get(f"{API}/organizations/{oid}/suppliers", headers=site.headers, params={"kind": "subcontractor"})
    assert r.status_code == 200 and [x["id"] for x in r.json()] == [sc["id"]]
    r = await client.get(f"{API}/organizations/{oid}/suppliers", headers=site.headers, params={"q": "výstuž"})
    assert [x["id"] for x in r.json()] == [s["id"]]
    assert (await client.get(f"{API}/organizations/{oid}/suppliers", headers=sub.headers)).status_code == 403

    # Hodnotenie: každý používateľ má jedno hodnotenie na dodávateľa a stavbu; opakované ho prepíše.
    ev = {"price_score": 5, "quality_score": 4, "deadline_score": 3, "communication_score": 4}
    r = await client.post(f"{API}/suppliers/{s['id']}/evaluations", headers=owner.headers, json={**ev, "project_id": p["id"]})
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/suppliers/{s['id']}/evaluations", headers=site.headers,
                          json={"price_score": 2, "quality_score": 2, "deadline_score": 2, "communication_score": 2,
                                "project_id": p["id"], "comment": "Meškanie 2 týždne"})
    d = r.json()
    assert r.status_code == 200 and d["evaluations"] == 2 and D(d["rating"]) == D("3.00")
    r = await client.post(f"{API}/suppliers/{s['id']}/evaluations", headers=owner.headers, json={**ev, "quality_score": 5,
                                                                                                "project_id": p["id"]})
    d = r.json()
    assert d["evaluations"] == 2 and D(d["rating"]) == D("3.13")      # (4,25 + 2) / 2 = 3,125 -> 3,13
    assert sorted(e["own"] for e in d["evaluation_list"]) == [False, True]
    r = await client.post(f"{API}/suppliers/{s['id']}/evaluations", headers=owner.headers, json={**ev, "price_score": 6})
    assert r.status_code == 422

    # Deaktivácia: dodávateľ zmizne zo zoznamu a nedá sa naň objednať.
    r = await client.patch(f"{API}/suppliers/{s['id']}", headers=site.headers, json={"is_active": False, "version": d["version"]})
    assert r.status_code in (403, 404)
    r = await client.patch(f"{API}/suppliers/{s['id']}", headers=owner.headers, json={"is_active": False, "version": d["version"]})
    assert r.status_code == 200 and r.json()["is_active"] is False
    ids = [x["id"] for x in (await client.get(f"{API}/organizations/{oid}/suppliers", headers=owner.headers)).json()]
    assert s["id"] not in ids
    await order(client, owner, p["id"], s["id"], [L("Betón", "1", "100")], expect=422)
    r = await client.patch(f"{API}/suppliers/{s['id']}", headers=owner.headers, json={"is_active": True, "version": d["version"]})
    assert r.status_code == 409                                                                    # stará verzia

    rival = Actor(unique_email("pr-rival"))
    rorg = await register(client, rival, 8500002)
    assert (await client.get(f"{API}/suppliers/{s['id']}", headers=rival.headers)).status_code == 404
    assert (await client.get(f"{API}/organizations/{oid}/suppliers", headers=rival.headers)).status_code in (403, 404)
    rs = await supplier(client, rival, rorg["id"], name="Stavmat s.r.o.", ico=ico(8500101))        # iná firma: OK
    rp = await new_project(client, rival, rorg["id"], "PR-R1")
    await order(client, owner, p["id"], rs["id"], [L("X", "1", "1")], expect=422)                 # cudzí dodávateľ
    await order(client, rival, p["id"], rs["id"], [L("X", "1", "1")], expect=404)                 # cudzia stavba
    await order(client, rival, rp["id"], sc["id"], [L("X", "1", "1")], expect=422)


# ------------------------------------------------------------ celý postup objednávky
async def test_order_approval_receipt_invoice_and_committed(client):
    owner = Actor(unique_email("pr-flow"))
    org = await register(client, owner, 8500003)
    oid = org["id"]
    p = await new_project(client, owner, oid, "PR-F1")
    q = await new_project(client, owner, oid, "PR-F2")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    site2 = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    store = await invite_and_join(client, owner, oid, "warehouse")
    sub = await invite_and_join(client, owner, oid, "subcontractor", [p["id"]])
    other = await invite_and_join(client, owner, oid, "site_manager", [q["id"]])

    r = await client.put(f"{API}/organizations/{oid}/procurement/settings", headers=site.headers,
                         json={"approval_limit": "1000", "allow_self_approval": False})
    assert r.status_code == 403
    r = await client.put(f"{API}/organizations/{oid}/procurement/settings", headers=owner.headers,
                         json={"approval_limit": "1000", "allow_self_approval": False})
    assert r.status_code == 200 and D(r.json()["approval_limit"]) == D(1000)

    s = await supplier(client, owner, oid, ico=ico(8500301))
    wh = await warehouse(client, owner, oid)
    mat = await material(client, owner, oid)

    # Návrh: 10 × 5,50 (23 %) = 55,00 ; doprava 120,00 (23 %) ; 3,333 × 0,30 = 0,9999 -> 1,00 (5 %)
    # DPH zo súčtu sadzby: 175,00 × 23 % = 40,25 ; 1,00 × 5 % = 0,05 -> 40,30 ; spolu 216,30.
    await order(client, foreman, p["id"], s["id"], [L("Zlá sadzba", "1", "1", "20")], expect=422)
    o1 = await order(client, foreman, p["id"], s["id"], [L("Cement 25 kg", "10", "5.50", material_id=mat["id"], unit="vrece"),
                                                         L("Doprava", "1", "120"), L("Klinec", "3.333", "0.30", "5")])
    assert o1["status"] == "draft" and o1["number"] is None and o1["currency"] == "EUR"
    assert (D(o1["total_net"]), D(o1["total_vat"]), D(o1["total_gross"])) == (D("176.00"), D("40.30"), D("216.30"))
    assert [D(x["net_amount"]) for x in o1["lines"]] == [D("55.00"), D("120.00"), D("1.00")] and o1["can_submit"]
    empty = await order(client, foreman, p["id"], s["id"])
    await act(client, foreman, empty["id"], "submit", expect=422)                                    # bez položiek
    r = await client.delete(f"{API}/purchase-orders/{empty['id']}", headers=foreman.headers)
    assert r.status_code == 204

    o1 = await act(client, foreman, o1["id"], "submit")
    assert o1["status"] == "submitted" and not o1["can_edit"]
    r = await client.patch(f"{API}/purchase-orders/{o1['id']}", headers=foreman.headers, json={"title": "Zmena", "version": o1["version"]})
    assert r.status_code == 409                                                                       # odoslaná je uzamknutá
    await act(client, foreman, o1["id"], "decide", expect=403, approve=True)                         # majster neschvaľuje
    await act(client, sub, o1["id"], "decide", expect=404, approve=True)                             # subdodávateľ ju nevidí
    o1 = await act(client, site, o1["id"], "decide", approve=True)
    assert o1["status"] == "approved" and o1["number"] == f"OBJ-{YEAR}-0001" and o1["approved_by_name"]

    # Nad limitom: stavbyvedúci (limit 1000) nesmie, projektový manažér (bez limitu) áno; vlastnú nikto.
    o2 = await order(client, site, p["id"], s["id"], [L("Debnenie", "1", "5000")])
    o2 = await act(client, site, o2["id"], "submit")
    await act(client, site, o2["id"], "decide", expect=403, approve=True)                            # vlastná
    await act(client, site2, o2["id"], "decide", expect=403, approve=True)                           # limit
    queue = lambda a: client.get(f"{API}/organizations/{oid}/purchase-orders", headers=a.headers, params={"scope": "approve"})  # noqa: E731
    assert [x["id"] for x in (await queue(site2)).json()] == []
    assert [x["id"] for x in (await queue(pm)).json()] == [o2["id"]]
    await act(client, pm, o2["id"], "decide", expect=422, approve=False)                             # zamietnutie bez dôvodu
    o2 = await act(client, pm, o2["id"], "decide", approve=False, reason="Chýba cenová ponuka")
    assert o2["status"] == "draft" and o2["rejection_reason"] == "Chýba cenová ponuka" and o2["number"] is None
    r = await client.patch(f"{API}/purchase-order-lines/{o2['lines'][0]['id']}", headers=site.headers,
                           json={"unit_price": "4800", "version": o2["lines"][0]["version"]})
    assert r.status_code == 200 and D(r.json()["total_net"]) == D("4800.00")
    o2 = await act(client, site, o2["id"], "submit")
    o2 = await act(client, pm, o2["id"], "decide", approve=True)
    assert o2["number"] == f"OBJ-{YEAR}-0002" and o2["rejection_reason"] is None
    r = await client.post(f"{API}/purchase-orders/{o2['id']}/lines", headers=site.headers, json=L("Navyše", "1", "1"))
    assert r.status_code == 409                                                                       # schválená je uzamknutá
    r = await client.delete(f"{API}/purchase-orders/{o2['id']}", headers=owner.headers)
    assert r.status_code == 409

    # Príjem: čiastočný na sklad, prekročenie, budúci dátum, zvyšok.
    l_mat, l_trans, l_nail = (x["id"] for x in o1["lines"])
    await take(client, sub, o1["id"], [(l_mat, "1")], expect=404)
    await take(client, foreman, o1["id"], [(l_mat, "4")], on=TODAY + timedelta(days=1), warehouse_id=wh["id"], expect=422)
    # Majster prijíma priamo na stavbu; príjem na sklad vyžaduje skladové oprávnenie (overí ho stock.receive).
    await take(client, foreman, o1["id"], [(l_mat, "4")], warehouse_id=wh["id"], expect=403)
    o1 = await take(client, store, o1["id"], [(l_mat, "4")], warehouse_id=wh["id"], delivery_note="DL-77")
    assert o1["status"] == "partially_received" and D(o1["received_value"]) == D("22.00")
    assert await level(client, owner, oid, wh["id"], mat["id"]) == (D(4), D("22.00"))               # skladová karta
    await take(client, store, o1["id"], [(l_mat, "6.001")], warehouse_id=wh["id"], expect=422)        # nad objednané
    await take(client, store, o1["id"], [(l_mat, "6")], warehouse_id=wh["id"])
    o1 = await take(client, foreman, o1["id"], [(l_trans, "1"), (l_nail, "3.333")])
    assert o1["status"] == "received" and not o1["can_receive"] and len(o1["receipts"]) == 4
    assert await level(client, owner, oid, wh["id"], mat["id"]) == (D(10), D("55.00"))              # doprava a klince nie
    assert D(o1["received_value"]) == D("176.00")
    await act(client, pm, o1["id"], "cancel", expect=409, reason="Omyl")                             # už prijatá

    # Faktúra k objednávke: iba schválená objednávka, iba prijatá faktúra.
    draft = await order(client, site, p["id"], s["id"], [L("Piesok", "2", "30")])
    await new_invoice(client, owner, p["id"], purchase_order_id=draft["id"], expect=422)
    await new_invoice(client, owner, p["id"], direction="issued", purchase_order_id=o1["id"], expect=422)
    inv = await new_invoice(client, owner, p["id"], purchase_order_id=o1["id"])
    assert inv["purchase_order_number"] == f"OBJ-{YEAR}-0001"
    await inv_line(client, owner, inv["id"], "1", "180")
    o1d = await get(client, owner, o1["id"])
    assert D(o1d["invoiced_net"]) == 0                                                                # návrh faktúry sa nepočíta
    await approve_inv(client, owner, inv["id"])
    o1d = await get(client, owner, o1["id"])
    assert D(o1d["invoiced_net"]) == D("180.00") and D(o1d["invoice_difference"]) == D("4.00") and len(o1d["invoices"]) == 1
    sm = await summary(client, pm, p["id"])
    # objednané 176 + 4800 ; vyfakturované najviac do výšky objednávky 176 ; zaviazané 4800
    assert (D(sm["ordered_net"]), D(sm["invoiced_net"]), D(sm["committed_net"])) == (D("4976.00"), D("176.00"), D("4800.00"))

    # Storno schválenej: majster nie, bez dôvodu nie; potom zaviazané klesne.
    await act(client, foreman, o2["id"], "cancel", expect=403, reason="Nepotrebné")
    await act(client, pm, o2["id"], "cancel", expect=422, reason="x")
    o2 = await act(client, pm, o2["id"], "cancel", reason="Zmena technológie")
    assert o2["status"] == "cancelled" and o2["cancel_reason"] == "Zmena technológie"
    assert D((await summary(client, pm, p["id"]))["committed_net"]) == 0

    # Uzavretie čiastočne dodanej: zvyšok už nie je zaviazaný.
    draft = await act(client, site, draft["id"], "submit")
    await act(client, pm, draft["id"], "decide", approve=True)
    await take(client, foreman, draft["id"], [(draft["lines"][0]["id"], "1")])
    assert D((await summary(client, pm, p["id"]))["committed_net"]) == D("60.00")
    await act(client, foreman, draft["id"], "close", expect=403)
    closed = await act(client, pm, draft["id"], "close")
    assert closed["status"] == "closed" and not closed["can_receive"]
    await take(client, foreman, draft["id"], [(draft["lines"][0]["id"], "1")], expect=409)
    sm = await summary(client, owner, p["id"])
    assert D(sm["committed_net"]) == 0 and D(sm["ordered_net"]) == D("236.00")

    # Viditeľnosť: subdodávateľ ani stavbyvedúci inej stavby nevidia; sklad a účtovník vidia celú firmu.
    await get(client, sub, o1["id"], expect=404)
    await summary(client, sub, p["id"], expect=403)
    await get(client, other, o1["id"], expect=404)
    assert (await client.get(f"{API}/organizations/{oid}/purchase-orders", headers=other.headers)).json() == []
    assert len((await client.get(f"{API}/organizations/{oid}/purchase-orders", headers=store.headers)).json()) == 3
    await order(client, other, p["id"], s["id"], [L("X", "1", "1")], expect=404)

    rival = Actor(unique_email("pr-flow-r"))
    await register(client, rival, 8500004)
    await get(client, rival, o1["id"], expect=404)
    await take(client, rival, o1["id"], [(l_mat, "1")], expect=404)
    r = await client.get(f"{API}/organizations/{oid}/purchase-orders", headers=rival.headers)
    assert r.status_code in (403, 404)


async def test_self_approval_setting_and_stale_version(client):
    owner = Actor(unique_email("pr-self"))
    org = await register(client, owner, 8500005)
    oid = org["id"]
    p = await new_project(client, owner, oid, "PR-X1")
    s = await supplier(client, owner, oid)
    o = await order(client, owner, p["id"], s["id"], [L("Betón C25/30", "8", "95")])
    o = await act(client, owner, o["id"], "submit")
    await act(client, owner, o["id"], "decide", expect=403, approve=True)          # ani majiteľ bez povolenia
    r = await client.put(f"{API}/organizations/{oid}/procurement/settings", headers=owner.headers,
                         json={"approval_limit": None, "allow_self_approval": True})
    assert r.status_code == 200
    o = await act(client, owner, o["id"], "decide", approve=True)
    assert o["number"] == f"OBJ-{YEAR}-0001"
    stale = o["version"] - 1
    await act(client, owner, o["id"], "close", expect=409, version=stale)          # optimistické zamykanie
