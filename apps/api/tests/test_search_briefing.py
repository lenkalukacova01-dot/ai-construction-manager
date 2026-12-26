"""Jedno hľadanie, ranný súhrn a potvrdenie zápisu pred odpoveďou."""

import json
from datetime import date, timedelta

import httpx
import pytest
from fastapi.routing import APIRoute

from app import ai_providers, deps
from app.config import get_settings
from app.main import app

from .conftest import Actor, unique_email
from .test_ai import put_settings, runs
from .test_core_flows import API, invite_and_join, new_project, register
from .test_finance import add_line, new_invoice
from .test_workforce import add_employee

TODAY = date.today()


def test_every_write_is_committed_before_response():
    """Predvolený rozsah závislosti by transakciu potvrdil až po odoslaní odpovede."""

    def walk(d):
        yield d
        for sub in d.dependencies:
            yield from walk(sub)

    routers = [r.original_router for r in app.routes if hasattr(r, "original_router")]
    routes = [r for x in routers for r in x.routes if isinstance(r, APIRoute)]
    scopes = [d.scope for r in routes for d in walk(r.dependant) if d.call in (deps.user_db, deps.anon_db)]
    assert len(scopes) > 300 and set(scopes) == {"function"}


async def get(client, actor, path, expect=200, **params):
    r = await client.get(API + path, headers=actor.headers, params=params)
    assert r.status_code == expect, r.text
    return r.json()


@pytest.mark.asyncio
async def test_search_respects_permissions(client):
    owner, other = Actor(unique_email("se-owner")), Actor(unique_email("se-other"))
    oid = (await register(client, owner, 9500001))["id"]
    foreign = (await register(client, other, 9500002))["id"]
    p = await new_project(client, owner, oid, "SE-1", site_address="Jarná 8, Košice")
    await new_project(client, owner, oid, "SE-2")
    await new_project(client, other, foreign, "SE-9", site_address="Jarná 9, Košice")
    inv = await new_invoice(client, owner, p["id"], partner_name="Betón Východ s.r.o.", number="DF_77")
    emp = await add_employee(client, owner, oid, "Šimon", "Ďurčo", position="Murár")
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])

    async def find(actor, q, org=oid):
        d = await get(client, actor, f"/organizations/{org}/search", q=q)
        return {g["key"]: [i["link"] for i in g["items"]] for g in d["groups"]}

    # bez dĺžňov a mäkčeňov, slová v ľubovoľnom poradí
    assert await find(owner, "KOSICE jarna") == {"projects": [f"/projects/{p['id']}"]}
    assert (await find(owner, "vychod beton"))["invoices"] == [f"/invoices/{inv['id']}"]
    assert await find(owner, "durco simon") == {"people": [f"/employees/{emp['id']}"]}
    assert (await find(owner, "test employee"))["people"] == ["/settings/users"]
    # špeciálne znaky sú obyčajný text
    assert (await find(owner, "DF_77"))["invoices"] == [f"/invoices/{inv['id']}"]
    assert await find(owner, "DF%77") == {} and await find(owner, "%%") == {} and await find(owner, "   ") == {}
    # robotník vidí iba svoju stavbu, žiadne faktúry ani ľudí
    assert await find(worker, "SE-") == {"projects": [f"/projects/{p['id']}"]}
    assert await find(worker, "beton") == {} and await find(worker, "durco") == {}
    await get(client, other, f"/organizations/{oid}/search", expect=403, q="jarna")
    await get(client, owner, f"/organizations/{oid}/search", expect=422, q="a")


@pytest.mark.asyncio
async def test_briefing(client, monkeypatch):
    owner = Actor(unique_email("br-owner"))
    oid = (await register(client, owner, 9500003))["id"]
    p = await new_project(client, owner, oid, "BR-1")
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    r = await client.post(
        f"{API}/projects/{p['id']}/tasks", headers=owner.headers, 
        json={"title": "Objednať debnenie", "due_date": str(TODAY - timedelta(days=2))},
    )
    assert r.status_code == 201, r.text
    late = await new_invoice(client, owner, p["id"], due_date=str(TODAY - timedelta(days=3)))
    await add_line(client, owner, late["id"], "1", "100")
    draft = (await get(client, owner, f"/organizations/{oid}/briefing"))["sections"]
    assert [(s["key"], s["count"]) for s in draft] == [("late", 1), ("unpaid", 0), ("approve", 1)]
    detail = await get(client, owner, f"/invoices/{late['id']}")
    r = await client.post(f"{API}/invoices/{late['id']}/approve", headers=owner.headers, json={"version": detail["version"]})
    assert r.status_code == 200, r.text

    b = await get(client, owner, f"/organizations/{oid}/briefing")
    by = {s["key"]: s for s in b["sections"]}
    assert by["late"]["items"][0]["title"] == "Objednať debnenie" and by["approve"]["count"] == 0
    assert by["unpaid"]["items"][0]["amount"] == "123.00" and by["unpaid"]["items"][0]["link"] == f"/invoices/{late['id']}"
    assert b["ai_ready"] is False and b["text"] is None and b["can_set_ai"] is True
    assert "unpaid" not in {s["key"] for s in (await get(client, worker, f"/organizations/{oid}/briefing"))["sections"]}
    # bez nastavenej AI sa nič nevolá
    url = f"{API}/organizations/{oid}/briefing"
    assert (await client.post(url, headers=owner.headers)).status_code == 409

    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        text = f"Najprv vyriešte debnenie [Ranný prehľad]. {len(sent)}"
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}], "usage": {}})

    monkeypatch.setattr(get_settings(), "ai_mistral_api_key", "sk-test-mistral-1234567890")
    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(handler))
    await put_settings(client, owner, oid, provider="mistral", allow_external=True)
    first = await client.post(url, headers=owner.headers)
    assert first.status_code == 200 and first.json()["text"] == "Najprv vyriešte debnenie. 1", first.text
    assert "Objednať debnenie" in sent[0]["messages"][-1]["content"] and "/invoices/" not in sent[0]["messages"][-1]["content"]
    # druhé otvorenie v ten istý deň už AI nevolá, obnovenie áno a ostáva v tej istej konverzácii
    assert (await client.post(url, headers=owner.headers)).json() == first.json() and len(sent) == 1
    again = (await client.post(url, headers=owner.headers, params={"refresh": True})).json()
    assert again["text"].endswith("2") and again["conversation_id"] == first.json()["conversation_id"]
    b = await get(client, owner, f"/organizations/{oid}/briefing")
    assert b["ai_ready"] is True and b["text"]["text"] == again["text"]
    # text je súkromný a výpadok poskytovateľa nechá zoznamy funkčné
    assert (await get(client, worker, f"/organizations/{oid}/briefing"))["text"] is None
    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(lambda _: httpx.Response(500)))
    assert (await client.post(url, headers=owner.headers, params={"refresh": True})).status_code == 502
    assert [x[2] for x in runs(oid) if x[0] == "briefing"] == ["ok", "ok", "error"]
