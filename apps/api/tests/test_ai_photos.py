"""Etapa 22: AI analýza fotiek – iba poskytovateľ s obrázkami, fotka bez metadát, istota najviac 0,6, vyradenie tvrdení
o statickej bezpečnosti, rozhodnutie a nedostatok iba človekom s právom na kvalitu, oprávnenia a limity."""
import base64
import io
import json

import httpx
import psycopg
import pytest
from PIL import Image

from app import ai_photos as ap
from app import ai_providers
from app.config import get_settings

from .conftest import TEST_DSN, Actor, unique_email
from .test_ai import put_settings
from .test_core_flows import API, invite_and_join, new_project, register
from .test_diary_media import add_photo
from .test_diary_tasks import entry


def jpeg_with_exif() -> bytes:
    img = Image.new("RGB", (3000, 2000), (120, 120, 120))
    exif = Image.Exif()
    exif[0x010F] = "TajnyFotoaparat"          # výrobca
    exif[0x8825] = {2: (48.0, 8.0, 0.0)}      # GPS
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


ANSWER = {
    "summary": "Betonáž stropnej dosky, pracovníci pri okraji dosky.",
    "items": [
        {"category": "safety", "label": "Nezabezpečený okraj stropnej dosky", "description": "Na okraji chýba zábradlie.",
         "severity": "high", "region": {"x1": 0.7, "y1": 0.2, "x2": 0.95, "y2": 0.6}, "confidence": 0.9},
        {"category": "safety", "label": "Pracovník bez prilby", "description": "Pracovník vľavo nemá prilbu.",
         "severity": "medium", "region": {"x1": 2, "y1": 0, "x2": 0.1, "y2": 0.1}, "confidence": 0.7},
        {"category": "quality", "label": "Konštrukcia je staticky bezpečná", "description": "Všetko v poriadku.", "confidence": 0.99},
        {"category": "progress", "label": "Betonáž stropu 2.NP", "severity": "high", "confidence": "x"},
        {"category": "nonsense", "label": "", "confidence": 0.5},
    ]}


@pytest.mark.asyncio
async def test_photo_analysis_decisions_and_issue(client, s3, monkeypatch):
    owner = Actor(unique_email("aip-owner"))
    org = await register(client, owner, 8900501)
    oid = org["id"]
    p = await new_project(client, owner, oid, "AIP-1")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    outsider = Actor(unique_email("aip-out"))
    await register(client, outsider, 8900502, "Iná firma s.r.o.")
    e = await entry(client, foreman, p["id"], "2026-12-18")
    ph = await add_photo(client, s3, foreman, e["id"], jpeg_with_exif(), caption="Strop 2.NP")

    # skúšobný poskytovateľ obrázky nečíta → zrozumiteľná chyba, nič sa neuloží
    r = await client.post(f"{API}/diary-photos/{ph['id']}/ai-analysis", headers=foreman.headers)
    assert r.status_code == 422 and "obrázky" in r.json()["detail"]
    info = (await client.get(f"{API}/diary-photos/{ph['id']}/ai", headers=foreman.headers)).json()
    assert info["vision_ready"] is False and info["analyses"] == [] and info["can_analyze"] is True

    s = get_settings()
    monkeypatch.setattr(s, "ai_openai_api_key", "sk-test-openai-1234567890")
    await put_settings(client, owner, oid, provider="openai", allow_external=True)
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(ANSWER, ensure_ascii=False)}}],
                                         "usage": {"prompt_tokens": 1200, "completion_tokens": 300}})

    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(handler))
    assert (await client.post(f"{API}/diary-photos/{ph['id']}/ai-analysis", headers=worker.headers)).status_code == 404
    assert (await client.post(f"{API}/diary-photos/{ph['id']}/ai-analysis", headers=outsider.headers)).status_code == 404
    r = await client.post(f"{API}/diary-photos/{ph['id']}/ai-analysis", headers=foreman.headers)
    assert r.status_code == 201, r.text
    a = r.json()

    # odoslaná fotka: zmenšená, bez EXIF a GPS; v pokynoch zákaz potvrdzovať statiku a identifikovať osoby
    msg = sent[-1]["messages"]
    assert "staticky bezpečná" in msg[0]["content"] and "Neidentifikuj osoby" in msg[0]["content"]
    assert "Strop 2.NP" in msg[1]["content"][0]["text"] and "AIP-1" in msg[1]["content"][0]["text"]
    raw = base64.b64decode(msg[1]["content"][1]["image_url"]["url"].split(",", 1)[1])
    sent_img = Image.open(io.BytesIO(raw))
    assert max(sent_img.size) == ap.MAX_EDGE and b"TajnyFotoaparat" not in raw and not sent_img.getexif()

    assert a["status"] == "ok" and a["provider"] == "openai" and a["summary"].startswith("Betonáž")
    assert "statickú bezpečnosť" in a["disclaimer"] and "Vyradené tvrdenia" in a["message"]
    labels = [f["label"] for f in a["findings"]]
    assert labels == ["Nezabezpečený okraj stropnej dosky", "Pracovník bez prilby", "Betonáž stropu 2.NP"]
    edge, helmet, progress = a["findings"]
    assert edge["confidence"] == 0.54 and edge["severity"] == "high" and edge["region"] == {"x1": 0.7, "y1": 0.2, "x2": 0.95, "y2": 0.6}
    assert helmet["region"] is None and progress["severity"] is None and progress["confidence"] == 0.18
    assert all(f["status"] == "proposed" and f["confidence"] <= 0.6 for f in a["findings"])

    # rozhodnutie: majster (právo na kvalitu) áno, robotník nie; nedostatok iba z kvality/BOZP
    r = await client.patch(f"{API}/ai-photo-findings/{helmet['id']}", headers=worker.headers, json={"status": "rejected"})
    assert r.status_code == 404
    r = await client.patch(f"{API}/ai-photo-findings/{helmet['id']}", headers=foreman.headers, json={"status": "rejected"})
    assert r.status_code == 200
    rej = next(f for f in r.json()["findings"] if f["id"] == helmet["id"])
    assert rej["status"] == "rejected" and rej["decided_by_name"] and rej["decided_at"]
    r = await client.post(f"{API}/ai-photo-findings/{progress['id']}/issue", headers=foreman.headers, json={})
    assert r.status_code == 422
    r = await client.post(f"{API}/ai-photo-findings/{edge['id']}/issue", headers=foreman.headers, json={"due_date": "2026-12-21"})
    assert r.status_code == 201, r.text
    done = next(f for f in r.json()["findings"] if f["id"] == edge["id"])
    assert done["status"] == "confirmed" and done["issue_id"]
    with psycopg.connect(TEST_DSN) as c:
        cat, sev, title, desc = c.execute("SELECT category::text, severity::text, title, description FROM quality.issues WHERE id = %s",
                                          [done["issue_id"]]).fetchone()
    assert (cat, sev, title) == ("safety", "high", "Nezabezpečený okraj stropnej dosky")
    assert "18.12.2026" in desc and "potvrdený človekom" in desc
    assert (await client.post(f"{API}/ai-photo-findings/{edge['id']}/issue", headers=foreman.headers, json={})).status_code == 409
    r = await client.patch(f"{API}/ai-photo-findings/{edge['id']}", headers=owner.headers, json={"status": "rejected"})
    assert r.status_code == 409                                           # z návrhu už vznikol nedostatok

    # databáza: analýza je nemenná, návrh nemožno prepísať (iba rozhodnutie), cudzí nedostatok nemožno pripojiť
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE ai.photo_analyses SET summary = 'x'")
        c.rollback()
        c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE ai.photo_findings SET label = 'x', confidence = 0.6")

    info = (await client.get(f"{API}/diary-photos/{ph['id']}/ai", headers=owner.headers)).json()
    assert info["vision_ready"] is True and len(info["analyses"]) == 1 and info["url"] and info["entry_date"] == "2026-12-18"
    with psycopg.connect(TEST_DSN) as c:
        run = c.execute("SELECT agent, tools, status, prompt_tokens FROM ai.runs WHERE organization_id = %s"
                        " ORDER BY created_at DESC LIMIT 1", [oid]).fetchone()
    assert run == ("quality_inspector", ["photo_analysis"], "ok", 1200)

    # chyba poskytovateľa sa uloží ako neúspešná analýza bez návrhov
    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(lambda req: httpx.Response(500)))
    r = await client.post(f"{API}/diary-photos/{ph['id']}/ai-analysis", headers=foreman.headers)
    assert r.status_code == 201 and r.json()["status"] == "error" and r.json()["findings"] == []

    # AI vypnutá vo firme
    await put_settings(client, owner, oid, provider="openai", allow_external=True, enabled=False)
    assert (await client.post(f"{API}/diary-photos/{ph['id']}/ai-analysis", headers=foreman.headers)).status_code == 403


def test_parse_rules():
    summary, items, dropped = ap.parse({"summary": "Stena spĺňa normu STN 73 1201.", "items": "zlé"})
    assert summary is None and items == [] and dropped == 1
    _, items, _ = ap.parse({"items": [{"category": "quality", "label": f"Trhlina {i}", "confidence": 1} for i in range(40)]})
    assert len(items) == ap.MAX_FINDINGS and all(f.confidence == 0.6 for f in items)
