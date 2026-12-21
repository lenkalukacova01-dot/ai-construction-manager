"""AI asistent: vymeniteľný poskytovateľ (skúšobný režim aj OpenAI-kompatibilné API cez MockTransport),
súhlas s externým poskytovateľom, oprávnenia nástrojov, súkromie konverzácií, limity a audit."""
import json

import httpx
import psycopg
import pytest

from app import ai_providers
from app.config import get_settings

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio


async def put_settings(client, actor, oid, expect=200, **body):
    payload = {"provider": "mock", "allow_external": False, **body}
    r = await client.put(f"{API}/organizations/{oid}/ai/settings", headers=actor.headers, json=payload)
    assert r.status_code == expect, r.text
    return r.json()


async def conversation(client, actor, oid, agent="assistant", project_id=None, expect=201):
    r = await client.post(f"{API}/organizations/{oid}/ai/conversations", headers=actor.headers,
                          json={"agent": agent, **({"project_id": project_id} if project_id else {})})
    assert r.status_code == expect, r.text
    return r.json()


async def ask(client, actor, conv_id, question, expect=200):
    r = await client.post(f"{API}/ai/conversations/{conv_id}/messages", headers=actor.headers, json={"question": question})
    assert r.status_code == expect, r.text
    return r.json()


def runs(oid):
    with psycopg.connect(TEST_DSN) as c:
        return c.execute("SELECT agent, provider, status, error, tools FROM ai.runs WHERE organization_id = %s ORDER BY created_at",
                         [oid]).fetchall()


async def test_mock_assistant_permissions_and_privacy(client):
    owner = Actor(unique_email("ai-owner"))
    org = await register(client, owner, 8800001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "AI-1")
    q = await new_project(client, owner, oid, "AI-2")
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    sub = await invite_and_join(client, owner, oid, "subcontractor", [p["id"]])

    r = await client.post(f"{API}/projects/{p['id']}/issues", headers=site.headers,
                          json={"title": "Prasklina v stene osi B", "severity": "high"})
    assert r.status_code == 201, r.text
    r = await client.post(f"{API}/projects/{q['id']}/issues", headers=owner.headers, json={"title": "Tajný nedostatok inej stavby"})
    assert r.status_code == 201, r.text

    s = (await client.get(f"{API}/organizations/{oid}/ai/settings", headers=site.headers)).json()
    assert s["provider"] == "mock" and s["can_manage"] is False
    assert next(x for x in s["providers"] if x["code"] == "mock")["configured"] is True

    # Agenti podľa oprávnení: subdodávateľ AI nemá, zamestnanec nemá agenta kvality.
    assert (await client.get(f"{API}/organizations/{oid}/ai/agents", headers=sub.headers)).json() == []
    await conversation(client, sub, oid, expect=403)
    worker_agents = {a["code"] for a in (await client.get(f"{API}/organizations/{oid}/ai/agents", headers=worker.headers)).json()}
    assert "quality_inspector" not in worker_agents and "cost_controller" not in worker_agents
    site_agents = {a["code"] for a in (await client.get(f"{API}/organizations/{oid}/ai/agents", headers=site.headers)).json()}
    assert "quality_inspector" in site_agents

    conv = await conversation(client, site, oid, agent="quality_inspector")
    d = await ask(client, site, conv["id"], "Aké nedostatky máme otvorené?")
    answer = d["messages"][-1]
    assert d["title"] == "Aké nedostatky máme otvorené?" and [m["role"] for m in d["messages"]] == ["user", "assistant"]
    assert "Prasklina v stene osi B" in answer["content"] and "Tajný nedostatok" not in answer["content"]   # RLS stavby
    assert answer["provider"] == "mock" and any(x["tool"] == "quality" for x in answer["sources"])

    # Zamestnanec: všeobecný asistent nedostane údaje o kvalite ani ekonomike.
    wc = await conversation(client, worker, oid)
    wd = await ask(client, worker, wc["id"], "Aké nedostatky a náklady má stavba?")
    tools = {x["tool"] for x in wd["messages"][-1]["sources"]}
    assert "quality" not in tools and "economics" not in tools
    assert "Prasklina" not in wd["messages"][-1]["content"]

    # Konverzácie sú súkromné; projektová konverzácia iba na prístupnom projekte.
    assert (await client.get(f"{API}/ai/conversations/{conv['id']}", headers=owner.headers)).status_code == 404
    assert (await client.post(f"{API}/ai/conversations/{conv['id']}/messages", headers=worker.headers,
                              json={"question": "ukáž"})).status_code == 404
    await conversation(client, site, oid, project_id=q["id"], expect=404)
    pc = await conversation(client, owner, oid, agent="quality_inspector", project_id=p["id"])
    pd = await ask(client, owner, pc["id"], "Nedostatky tejto stavby")
    assert "Prasklina" in pd["messages"][-1]["content"] and "Tajný" not in pd["messages"][-1]["content"]

    rival = Actor(unique_email("ai-rival"))
    await register(client, rival, 8800002)
    assert (await client.get(f"{API}/ai/conversations/{conv['id']}", headers=rival.headers)).status_code == 404
    assert (await client.get(f"{API}/organizations/{oid}/ai/settings", headers=rival.headers)).status_code == 403

    # Správy sú nemenné.
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{site.id}"}}',))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE ai.messages SET content = 'x'")

    # Audit vidí iba správca.
    assert (await client.get(f"{API}/organizations/{oid}/ai/runs", headers=site.headers)).status_code == 403
    audit = (await client.get(f"{API}/organizations/{oid}/ai/runs", headers=owner.headers)).json()
    assert len(audit) == 3 and {a["status"] for a in audit} == {"ok"}

    r = await client.delete(f"{API}/ai/conversations/{conv['id']}", headers=site.headers)
    assert r.status_code == 204
    assert [c["id"] for c in (await client.get(f"{API}/organizations/{oid}/ai/conversations", headers=site.headers)).json()] == []


async def test_provider_switch_consent_and_external_call(client, monkeypatch):
    owner = Actor(unique_email("aip-owner"))
    org = await register(client, owner, 8800003)
    oid = org["id"]
    p = await new_project(client, owner, oid, "AIP-1")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    s = get_settings()
    monkeypatch.setattr(s, "ai_mistral_api_key", None)

    await put_settings(client, pm, oid, provider="mock", expect=403)                      # iba správca
    await put_settings(client, owner, oid, provider="mistral", allow_external=True, expect=422)   # chýba kľúč
    monkeypatch.setattr(s, "ai_mistral_api_key", "sk-test-mistral-1234567890")
    await put_settings(client, owner, oid, provider="mistral", expect=422)                # bez súhlasu
    st = await put_settings(client, owner, oid, provider="mistral", allow_external=True, model="mistral-small-latest")
    assert st["provider"] == "mistral" and st["effective_model"] == "mistral-small-latest"
    assert next(x for x in st["providers"] if x["code"] == "mistral")["configured"] is True
    assert "sk-test" not in json.dumps(st)                                                # kľúč sa nikdy nevracia
    with psycopg.connect(TEST_DSN) as c:
        with pytest.raises(psycopg.errors.CheckViolation):                                 # súhlas vynúti aj databáza
            c.execute("UPDATE ai.settings SET allow_external = false WHERE organization_id = %s", [oid])

    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "Stavba AIP-1 je v príprave [Register projektov]."}}],
                                         "usage": {"prompt_tokens": 321, "completion_tokens": 12}})

    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(handler))
    r = await client.post(f"{API}/organizations/{oid}/ai/settings/test", headers=owner.headers)
    assert r.status_code == 200 and r.json()["ok"] is True

    conv = await conversation(client, pm, oid, agent="project_manager")
    d = await ask(client, pm, conv["id"], "Aký je stav stavby?")
    a = d["messages"][-1]
    assert a["content"].startswith("Stavba AIP-1") and a["provider"] == "mistral" and a["model"] == "mistral-small-latest"
    req = captured[-1]
    assert str(req.url) == "https://api.mistral.ai/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer sk-test-mistral-1234567890"
    body = json.loads(req.content)
    assert body["model"] == "mistral-small-latest" and body["messages"][0]["role"] == "system"
    assert "Nikdy nepotvrdzuj statickú bezpečnosť" in body["messages"][0]["content"]
    assert "AIP-1" in body["messages"][-1]["content"] and "Aký je stav stavby?" in body["messages"][-1]["content"]

    # Druhá otázka nesie históriu konverzácie.
    await ask(client, pm, conv["id"], "A čo termíny?")
    body2 = json.loads(captured[-1].content)
    assert [m["role"] for m in body2["messages"]] == ["system", "user", "assistant", "user"]

    # Chyba poskytovateľa: zrozumiteľná správa, zapísaná v audite, kľúč nikde.
    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(lambda req: httpx.Response(401, json={"error": "bad key"})))
    r = await client.post(f"{API}/ai/conversations/{conv['id']}/messages", headers=pm.headers, json={"question": "Ešte raz?"})
    assert r.status_code == 502 and "odmietol kľúč" in r.json()["detail"] and "sk-test" not in r.text
    assert len((await client.get(f"{API}/ai/conversations/{conv['id']}", headers=pm.headers)).json()["messages"]) == 4
    log = runs(oid)
    assert [x[2] for x in log] == ["test", "ok", "ok", "error"] and all("sk-test" not in (x[3] or "") for x in log)
    assert log[1][4] and "projects" in log[1][4]

    # Prepnutie späť na skúšobný režim kedykoľvek; vypnutie AI.
    await put_settings(client, owner, oid, provider="mock")
    d = await ask(client, pm, conv["id"], "Stav?")
    assert d["messages"][-1]["provider"] == "mock"
    await put_settings(client, owner, oid, provider="mock", enabled=False)
    r = await client.post(f"{API}/ai/conversations/{conv['id']}/messages", headers=pm.headers, json={"question": "Stav?"})
    assert r.status_code == 403

    # Lokálna Ollama nepotrebuje súhlas, ale potrebuje adresu.
    monkeypatch.setattr(s, "ai_ollama_url", None)
    await put_settings(client, owner, oid, provider="ollama", expect=422)
    monkeypatch.setattr(s, "ai_ollama_url", "http://localhost:11434/v1")
    assert (await put_settings(client, owner, oid, provider="ollama"))["provider"] == "ollama"


async def test_hourly_limit(client):
    owner = Actor(unique_email("ail-owner"))
    org = await register(client, owner, 8800004)
    oid = org["id"]
    await new_project(client, owner, oid, "AIL-1")
    await put_settings(client, owner, oid, provider="mock", user_hourly_limit=2)
    conv = await conversation(client, owner, oid)
    await ask(client, owner, conv["id"], "Projekty?")
    await ask(client, owner, conv["id"], "Projekty znova?")
    r = await client.post(f"{API}/ai/conversations/{conv['id']}/messages", headers=owner.headers, json={"question": "Tretia?"})
    assert r.status_code == 429
    assert [x[2] for x in runs(oid)] == ["ok", "ok", "limited"]
