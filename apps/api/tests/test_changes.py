"""Etapa 26: zmenové listy a nastaviteľné schvaľovacie postupy (viac krokov, princíp štyroch očí, uzamknutie)."""
import json as _json

import psycopg
import pytest

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio


async def _co(client, actor, pid, title, lines, days=0):
    r = await client.post(f"{API}/projects/{pid}/changes", headers=actor.headers,
                          json={"title": title, "reason": "client_request", "days_extension": days, "lines": lines})
    assert r.status_code == 201, r.text
    return r.json()


async def _submit(client, actor, co):
    r = await client.post(f"{API}/change-orders/{co['id']}/submit", headers=actor.headers, json={"version": co["version"]})
    assert r.status_code == 200, r.text
    return r.json()


async def _decide(client, actor, co, approve=True, comment=None):
    cur = (await client.get(f"{API}/change-orders/{co['id']}", headers=actor.headers)).json()
    return await client.post(f"{API}/change-orders/{co['id']}/decide", headers=actor.headers,
                             json={"version": cur["version"], "approve": approve, "comment": comment})


def _inbox(user_id, kind):
    with psycopg.connect(TEST_DSN) as c:
        return c.execute("SELECT count(*) FROM core.inbox WHERE user_id = %s AND kind = %s", [user_id, kind]).fetchone()[0]


async def test_change_orders_with_configurable_workflows(client):
    owner = Actor(unique_email("co-owner"), "Vlastník Zmien")
    org = await register(client, owner, 8900901)
    oid = org["id"]
    p = await new_project(client, owner, oid, "ZL-1", contract_value="100000.00", start_date="2027-01-01", end_date="2027-06-30")
    pid = p["id"]
    sm = await invite_and_join(client, owner, oid, "site_manager", [pid])
    sm2 = await invite_and_join(client, owner, oid, "site_manager", [pid])
    pm = await invite_and_join(client, owner, oid, "project_manager", [pid])
    foreman = await invite_and_join(client, owner, oid, "foreman", [pid])

    # Nastavenie postupov: iba správca; neexistujúca rola sa odmietne.
    wf = {"name": "Malé zmeny", "min_amount": "0", "steps": [{"role_code": "site_manager"}]}
    assert (await client.post(f"{API}/organizations/{oid}/workflows", headers=pm.headers, json=wf)).status_code == 403
    bad = {"name": "Zlý", "min_amount": "1", "steps": [{"role_code": "neexistuje"}]}
    assert (await client.post(f"{API}/organizations/{oid}/workflows", headers=owner.headers, json=bad)).status_code == 422
    assert (await client.post(f"{API}/organizations/{oid}/workflows", headers=owner.headers, json=wf)).status_code == 201
    big = {"name": "Veľké zmeny", "min_amount": "5000", "steps": [
        {"role_code": "site_manager", "label": "Stavbyvedúci"}, {"role_code": "project_manager", "label": "Projektový manažér"},
        {"role_code": "owner", "label": "Konateľ"}]}
    r = await client.post(f"{API}/organizations/{oid}/workflows", headers=owner.headers, json=big)
    assert r.status_code == 201
    w = r.json()
    assert [x["name"] for x in w["workflows"]] == ["Malé zmeny", "Veľké zmeny"] and w["can_manage"] is True
    assert w["workflows"][0]["steps"][0]["label"] == "Stavbyvedúci"          # názov roly, ak krok nemá vlastný
    assert any(ro["code"] == "project_manager" for ro in w["roles"])

    # 1) Malá zmena: naviac + menej práce, predĺženie termínu.
    co = await _co(client, sm, pid, "Rozšírenie základov", [
        {"description": "Betón C25/30", "unit": "m3", "quantity": "10", "unit_price": "120", "budget_code": "274313611"},
        {"description": "Vypustené tvárnice", "unit": "ks", "quantity": "-2", "unit_price": "50"}], days=5)
    assert co["code"] == "ZL-01" and co["status"] == "draft" and float(co["total_net"]) == 1100
    assert (await client.get(f"{API}/projects/{pid}/changes", headers=foreman.headers)).status_code in (403, 404)
    co = await _submit(client, sm, co)
    assert co["status"] == "submitted" and co["workflow_name"] == "Malé zmeny" and co["current_step"] == "Stavbyvedúci"
    assert _inbox(sm2.id, "approval_request") == 1 and _inbox(sm.id, "approval_request") == 0
    assert (await client.patch(f"{API}/change-orders/{co['id']}", headers=sm.headers,
                               json={"version": co["version"], "title": "Iný názov"})).status_code == 409
    assert (await _decide(client, sm, co)).status_code == 403                  # vlastný zmenový list nie
    assert (await _decide(client, pm, co)).status_code == 403                  # krok patrí stavbyvedúcemu
    mine = (await client.get(f"{API}/organizations/{oid}/approvals", headers=sm2.headers)).json()
    assert [x["code"] for x in mine] == ["ZL-01"] and mine[0]["step_label"] == "Stavbyvedúci"
    assert (await client.get(f"{API}/organizations/{oid}/approvals", headers=pm.headers)).json() == []
    r = await _decide(client, sm2, co)
    assert r.status_code == 200, r.text
    co = r.json()
    assert co["status"] == "approved" and co["steps"][0]["status"] == "approved"
    assert co["steps"][0]["decided_by_name"] == "Test site_manager"
    assert _inbox(sm.id, "approval_decision") == 1
    # Schválený je uzamknutý: úprava, položky ani storno nejdú.
    assert (await client.patch(f"{API}/change-orders/{co['id']}", headers=sm.headers,
                               json={"version": co["version"], "title": "Iný"})).status_code == 409
    assert (await client.patch(f"{API}/change-order-lines/{co['lines'][0]['id']}", headers=sm.headers,
                               json={"version": co["lines"][0]["version"], "quantity": "11"})).status_code == 409
    assert (await client.post(f"{API}/change-orders/{co['id']}/cancel", headers=owner.headers,
                              json={"version": co["version"], "reason": "omyl"})).status_code == 409
    s = (await client.get(f"{API}/projects/{pid}/changes", headers=owner.headers)).json()["summary"]
    assert float(s["approved_net"]) == 1100 and float(s["current_value"]) == 101100 and s["revised_end"] == "2027-07-05"

    # 2) Veľká zmena: tri kroky v poradí, každý iná osoba s rolou kroku.
    co2 = await _submit(client, sm2, await _co(client, sm2, pid, "Zosilnenie stropu",
                                               [{"description": "Výstuž", "unit": "t", "quantity": "4", "unit_price": "2000"}]))
    assert co2["code"] == "ZL-02" and co2["workflow_name"] == "Veľké zmeny" and len(co2["steps"]) == 3
    assert (await _decide(client, pm, co2)).status_code == 403                 # najprv stavbyvedúci
    assert (await _decide(client, sm, co2)).status_code == 200
    assert _inbox(pm.id, "approval_request") == 1
    assert (await _decide(client, sm, co2)).status_code == 403                 # ten istý človek druhý krok nie
    assert (await _decide(client, pm, co2)).status_code == 200
    r = await _decide(client, owner, co2)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert [st["status"] for st in r.json()["steps"]] == ["approved"] * 3

    # 3) Zamietnutie vráti návrh s dôvodom; po oprave nové kolo.
    co3 = await _submit(client, sm, await _co(client, sm, pid, "Zmena obkladu",
                                              [{"description": "Obklad", "unit": "m2", "quantity": "20", "unit_price": "30"}]))
    assert (await _decide(client, sm2, co3, approve=False)).status_code == 422          # bez dôvodu nie
    r = await _decide(client, sm2, co3, approve=False, comment="Chýba ponuka investora")
    co3 = r.json()
    assert co3["status"] == "draft" and co3["rejection_reason"] == "Chýba ponuka investora"
    assert (await client.delete(f"{API}/change-orders/{co3['id']}", headers=sm.headers)).status_code == 409   # už bol odoslaný
    r = await client.patch(f"{API}/change-order-lines/{co3['lines'][0]['id']}", headers=sm.headers,
                           json={"version": co3["lines"][0]["version"], "quantity": "18"})
    co3 = await _submit(client, sm, r.json())
    assert float(co3["total_net"]) == 540 and {st["round"] for st in co3["steps"]} == {1, 2}
    assert (await client.post(f"{API}/change-orders/{co3['id']}/cancel", headers=sm.headers,
                              json={"version": co3["version"], "reason": "Investor odstúpil"})).json()["status"] == "cancelled"

    # Neodoslaný návrh možno zmazať; prázdny sa odoslať nedá.
    draft = await _co(client, sm, pid, "Prázdny návrh", [])
    assert (await client.post(f"{API}/change-orders/{draft['id']}/submit", headers=sm.headers,
                              json={"version": draft["version"]})).status_code == 422
    assert (await client.delete(f"{API}/change-orders/{draft['id']}", headers=sm.headers)).status_code == 204

    s = (await client.get(f"{API}/projects/{pid}/changes", headers=owner.headers)).json()
    assert float(s["summary"]["approved_net"]) == 9100 and s["summary"]["approved_count"] == 2
    assert [x["code"] for x in s["items"]] == ["ZL-03", "ZL-02", "ZL-01"]


async def test_change_order_db_guards(client):
    owner = Actor(unique_email("co-g-owner"))
    org = await register(client, owner, 8900902)
    p = await new_project(client, owner, org["id"], "ZL-G")
    other = Actor(unique_email("co-g-other"))
    await register(client, other, 8900903)
    co = await _co(client, owner, p["id"], "Bez postupu", [{"description": "X", "unit": "ks", "quantity": "1", "unit_price": "10"}])
    # Cudzia firma zmenový list nevidí.
    assert (await client.get(f"{API}/change-orders/{co['id']}", headers=other.headers)).status_code == 404
    # Bez nastaveného postupu platí jeden krok; vlastník nesmie schváliť vlastný.
    co = await _submit(client, owner, co)
    assert co["workflow_name"] == "Bez nastaveného postupu" and co["steps"][0]["label"] == "Schválenie"
    assert (await _decide(client, owner, co)).status_code == 403
    # Stav a sumu nemožno meniť priamo ani s právom zápisu.
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", [_json.dumps({"sub": str(owner.id)})])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE changes.change_orders SET status = 'approved' WHERE id = %s", [co["id"]])
        c.rollback()
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", [_json.dumps({"sub": str(owner.id)})])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE workflow.steps SET status = 'approved' WHERE entity_id = %s", [co["id"]])
