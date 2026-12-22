"""Denník hlasom: prepis cez poskytovateľa, návrh z AI aj z pravidiel, uloženie iba potvrdeného návrhu jednou transakciou."""
import json
from datetime import date
from decimal import Decimal

import httpx
import psycopg
import pytest

from app import ai_providers
from app import diary_voice as dv
from app.config import get_settings

from .conftest import TEST_DSN, Actor, unique_email
from .test_ai import put_settings
from .test_core_flows import API, invite_and_join, new_project, register
from .test_diary_tasks import entry

DAY = date(2026, 12, 18)
WAV = b"RIFF\x00\x10\x00\x00WAVEfmt " + b"\x00" * 4000
ANSWER = {
    "work_description": "Dokončená výstuž stropu.", "workers_count": 6, "weather": "tornado", "temperature_min": 3,
    "events": "Chýba betón.", "tasks": [{"title": "Objednať pumpu", "due_date": "2026-12-19", "priority": "high"},
                                        {"title": "x"}, {"title": "Upratať", "due_date": "2020-01-01", "priority": "zle"}],
    "material_requests": [{"name": "betón C25/30", "quantity": 12, "unit": "m3", "needed_on": None}]}


def test_rules_without_ai():
    r = dv.rules("dnes šiesti ľudia hotová výstuž chýba betón", DAY)
    assert r["workers_count"] == 6 and "hotová výstuž" in r["work_description"]
    assert r["events"] == "Chýba betón." and [m["name"] for m in r["material_requests"]] == ["betón"]
    r = dv.rules("Prší, od mínus dva do päť stupňov. Na stavbe bolo dvadsaťpäť pracovníkov. Murovali sme priečky na 2. NP. Zajtra treba "
                 "upratať sklad. Treba objednať 12 m3 betónu. Prišla kontrola z inšpektorátu.", DAY)
    assert (r["weather"], r["temperature_min"], r["temperature_max"], r["workers_count"]) == ("rain", Decimal("-2.0"), Decimal("5.0"), 25)
    assert "Murovali sme priečky" in r["work_description"] and "kontrola" in r["inspections"]
    assert r["tasks"] == [{"title": "Upratať sklad", "priority": "normal", "due_date": date(2026, 12, 19)}]
    assert r["material_requests"][0] | {"needed_on": None} == {"name": "betónu", "quantity": Decimal(12), "unit": "m3", "needed_on": None}


def test_parse_flags_numbers_that_were_not_said():
    ok = dv.parse(ANSWER, "сьогодні шість людей, арматура готова, треба дванадцять кубів бетону", DAY)
    assert ok["workers_count"] == 6 and ok["warnings"] == [] and ok["weather"] is None and ok["temperature_min"] is None
    assert [(t["title"], t["due_date"], t["priority"]) for t in ok["tasks"]] == [
        ("Objednať pumpu", date(2026, 12, 19), "high"), ("Upratať", None, "normal")]
    bad = dv.parse(ANSWER, "dnes hotová výstuž, chýba betón", DAY)
    assert len(bad["warnings"]) == 2 and "6" in bad["warnings"][0]


@pytest.mark.parametrize("code,key", [("openai", "ai_openai_api_key"), ("groq", "ai_groq_api_key"),
                                      ("mistral", "ai_mistral_api_key"), ("gemini", "ai_gemini_api_key")])
async def test_transcription_request_per_provider(monkeypatch, code, key):
    monkeypatch.setattr(get_settings(), key, "kluc-1234567890")
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path.endswith("/chat/completions"):
            return httpx.Response(200, json={"choices": [{"message": {"content": "Ahoj"}}]})
        return httpx.Response(200, json={"text": " Ahoj "})

    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(handler))
    assert await ai_providers.transcribe(code, "moj-model", WAV, "uk", dv.HINT["uk"]) == "Ahoj"
    body = seen[0].content
    if code == "gemini":
        assert json.loads(body)["model"] == "moj-model" and json.loads(body)["messages"][0]["content"][1]["input_audio"]["format"] == "wav"
    else:
        assert ai_providers.PROVIDERS[code].stt_model.encode() in body and WAV in body and b"moj-model" not in body


async def test_voice_diary_flow(client, monkeypatch):
    owner = Actor(unique_email("dv-owner"))
    oid = (await register(client, owner, 9100501))["id"]
    p = await new_project(client, owner, oid, "DV-1")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    outsider = Actor(unique_email("dv-out"))
    await register(client, outsider, 9100502, "Iná firma s.r.o.")
    base = f"{API}/projects/{p['id']}/diary/voice"

    async def post(actor, path, expect, **body):
        r = await client.post(f"{base}/{path}", headers=actor.headers, json=body)
        assert r.status_code == expect, r.text
        return r.json()

    async def target(day="2026-12-18"):
        return (await client.get(f"{base}/target", headers=foreman.headers, params={"day": day})).json()

    async def tasks():
        return (await client.get(f"{API}/projects/{p['id']}/tasks", headers=foreman.headers)).json()

    # Prístup: iba kto smie zapisovať do denníka.
    assert (await client.get(base, headers=worker.headers)).status_code == 403
    assert (await client.get(base, headers=outsider.headers)).status_code == 404
    await post(worker, "save", 403, entry_date="2026-12-18", mode="create", work_description="x")

    # Bez AI: prepisuje prehliadač, delia pravidlá, ukrajinčina sa odmietne.
    info = (await client.get(base, headers=foreman.headers)).json()
    assert (info["transcription"], info["ai"], info["languages"], info["can_create_tasks"]) == ("browser", False, ["sk"], True)
    r = await post(foreman, "propose", 200, text="Dnes šiesti ľudia, hotová výstuž, chýba betón", entry_date="2026-12-18")
    assert r["ai"] is False and r["workers_count"] == 6 and r["material_requests"][0]["name"] == "betón"
    await post(foreman, "propose", 422, text="бракує бетону", language="uk", entry_date="2026-12-18")
    r = await client.post(f"{base}/transcribe", headers=foreman.headers, files={"file": ("a.wav", WAV, "audio/wav")})
    assert r.status_code == 422
    assert (await target())["mode"] == "create" and await tasks() == []          # návrh nič nezapísal

    # So skutočným poskytovateľom.
    monkeypatch.setattr(get_settings(), "ai_openai_api_key", "sk-test-openai-1234567890")
    await put_settings(client, owner, oid, provider="openai", allow_external=True)
    sent = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/audio/transcriptions"):
            return httpx.Response(200, json={"text": "сьогодні шість людей"})
        sent.append(json.loads(req.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(ANSWER)}}]})

    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(handler))
    info = (await client.get(base, headers=foreman.headers)).json()
    assert info["transcription"] == "server" and info["languages"] == ["sk", "uk"]
    for data, expect in ((WAV, 200), (b"<html>" + b"x" * 2000, 422), (b"RIFF" + b"0" * 4_000_001, 413)):
        r = await client.post(f"{base}/transcribe", headers=foreman.headers, data={"language": "uk"},
                              files={"file": ("a.wav", data, "audio/wav")})
        assert r.status_code == expect, r.text
    r = await post(foreman, "propose", 200, text="шість людей, 12 кубів бетону", language="uk", entry_date="2026-12-18")
    assert r["ai"] and r["warnings"] == [] and "2026-12-18 (piatok)" in sent[0]["messages"][1]["content"]

    # Uloženie: záznam, úloha aj požiadavka na materiál naraz.
    save = {"entry_date": "2026-12-18", "work_description": r["work_description"], "workers_count": 6, "events": r["events"],
            "tasks": [{"title": "Objednať pumpu", "due_date": "2026-12-19", "priority": "high"}],
            "material_requests": [{"name": "betón C25/30", "quantity": "12.000", "unit": "m3"}]}
    # Neplatný riešiteľ zruší celé uloženie, nezostane ani záznam.
    await post(foreman, "save", 422, mode="create", **save | {"tasks": [{"title": "Úloha", "assignee_id": str(outsider.id)}]})
    assert (await target())["mode"] == "create"
    s = await post(foreman, "save", 201, mode="create", **save)
    assert s["tasks_created"] == 2
    assert sorted(t["title"] for t in await tasks()) == ["Objednať materiál: betón C25/30 (12 m3)", "Objednať pumpu"]
    await post(foreman, "save", 409, mode="create", **save)                      # dvojklik nič nezdvojí
    assert len(await tasks()) == 2

    # Druhý diktát v ten istý deň sa pripojí k návrhu, stará verzia sa odmietne.
    t = await target()
    assert t["mode"] == "append" and t["workers_count"] == 6
    more = {"entry_date": "2026-12-18", "mode": "append", "work_description": "Poobede debnenie.", "version": t["version"]}
    await post(foreman, "save", 201, **more)
    await post(foreman, "save", 409, **more)
    e = (await client.get(f"{API}/diary/{s['entry_id']}", headers=foreman.headers)).json()
    assert e["work_description"] == "Dokončená výstuž stropu.\nPoobede debnenie."
    assert e["workers_count"] == 6 and e["events"] == "Chýba betón."
    await post(foreman, "save", 422, entry_date="2026-12-18", mode="append", version=e["version"])

    # Po podpise iba ako doplnok, podpísaný text sa nemení.
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SELECT set_config('app.diary_sign', 'on', true)")
        c.execute("UPDATE diary.entries SET status = 'signed', signed_at = now(), signed_by = %s WHERE id = %s", [owner.id, e["id"]])
    await post(foreman, "save", 409, **more)
    assert (await target())["mode"] == "addendum"
    await post(foreman, "save", 201, entry_date="2026-12-18", mode="addendum", work_description="Dobetónované.", workers_count=7)
    e2 = (await client.get(f"{API}/diary/{e['id']}", headers=foreman.headers)).json()
    assert e2["work_description"] == e["work_description"]
    assert e2["addenda"][0]["text"] == "Vykonané práce: Dobetónované.\nPočet pracovníkov: 7"

    # Výpadok poskytovateľa: slovenský diktát sa nestratí, ukrajinský sa neuloží nepreložený.
    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(lambda req: httpx.Response(500)))
    r = await post(foreman, "propose", 200, text="murovali sme priečky", entry_date="2026-12-17")
    assert r["ai"] is False and "500" in r["message"] and r["work_description"] == "Murovali sme priečky."
    await post(foreman, "propose", 502, text="клали цеглу", language="uk", entry_date="2026-12-17")
    await entry(client, foreman, p["id"], "2026-12-17")                          # ručný zápis funguje bez zmeny
    with psycopg.connect(TEST_DSN) as c:
        runs = c.execute("SELECT tools[1], status, count(*) FROM ai.runs WHERE organization_id = %s AND agent = 'diary_voice'"
                         " GROUP BY 1, 2", [oid]).fetchall()
    assert set(runs) == {("speech_to_text", "ok", 1), ("diary_proposal", "ok", 1), ("diary_proposal", "error", 2)}
