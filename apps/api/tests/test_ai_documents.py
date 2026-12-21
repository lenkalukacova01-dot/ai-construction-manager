"""Etapa 17: AI čítanie PDF – profesia a technické parametre so zdrojom, faktúry s kontrolami a porovnaním s objednávkou,
návrhy potvrdzuje iba človek s právom zápisu, faktúra vzniká iba z potvrdených údajov, overovanie úryvkov z modelu, OCR skenu."""
import json

import httpx
import psycopg
import pytest

from app import ai_providers
from app.config import get_settings

from . import pdf_samples as ps
from .conftest import TEST_DSN, Actor, ico, unique_email
from .test_ai import put_settings, runs
from .test_core_flows import API, invite_and_join, new_project, register
from .test_documents import upload
from .test_procurement import L, act, order, supplier

pytestmark = pytest.mark.asyncio


async def doc(client, s3, actor, pid, content, mime="application/pdf", title="Technická správa"):
    t = await upload(client, s3, actor, pid, content=content, mime=mime, title=title)
    r = await client.post(f"{API}/document-versions/{t['version_id']}/complete", headers=actor.headers)
    assert r.status_code == 200, r.text
    return t["document_id"]


async def analyze(client, actor, doc_id, kind="technical", expect=201):
    r = await client.post(f"{API}/documents/{doc_id}/ai-analysis", headers=actor.headers, json={"kind": kind})
    assert r.status_code == expect, r.text
    return r.json()


async def decide(client, actor, fid, status="confirmed", expect=200):
    r = await client.patch(f"{API}/ai-findings/{fid}", headers=actor.headers, json={"status": status})
    assert r.status_code == expect, r.text
    return r.json()


def by_cat(a, cat):
    return [f for f in a["findings"] if f["category"] == cat]


def check(a, code):
    return next(c for c in a["checks"] if c["code"] == code)


async def test_technical_pdf_rules_sources_and_decisions(client, s3):
    owner = Actor(unique_email("aid-owner"))
    org = await register(client, owner, 8900001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "AID-1")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    outsider = Actor(unique_email("aid-out"))
    await register(client, outsider, 8900002, "Iná firma s.r.o.")

    d = await doc(client, s3, pm, p["id"], ps.make_pdf(ps.TECH))
    a = await analyze(client, foreman, d)                                 # stačí čítanie dokumentu + ai.use
    assert a["status"] == "ok" and a["method"] == "rules" and a["provider"] == "mock" and a["page_count"] == 2
    assert a["result"]["profession"]["code"] == "statika" and by_cat(a, "profession")[0]["value"] == "Statika"
    concrete = {f["value"]: f for f in by_cat(a, "param.concrete")}
    assert set(concrete) == {"C30/37", "C25/30"}
    assert concrete["C30/37"]["page"] == 1 and concrete["C25/30"]["page"] == 2              # zdroj: strana
    assert "C25/30" in concrete["C25/30"]["excerpt"] and concrete["C25/30"]["source_verified"] is True
    values = {f["value"] for f in a["findings"]}
    assert {"B500B", "XC1", "REI 60", "220 mm", "512,40 m²", "3,0 kN/m²", "215,350 m n. m."} <= values
    assert all(f["status"] == "proposed" and 0 < float(f["confidence"]) <= 1 for f in a["findings"])
    assert a["can_decide"] is False and a["checks"] is None
    assert "bezpečn" not in (a["summary"] or "").lower()                  # AI nepotvrdzuje statickú bezpečnosť

    # potvrdzovať smie iba ten, kto smie upravovať dokumentáciu stavby
    fid = concrete["C30/37"]["id"]
    await decide(client, foreman, fid, expect=403)
    f = await decide(client, pm, fid)
    assert f["status"] == "confirmed" and f["decided_by_name"] and f["decided_at"]
    f = await decide(client, pm, concrete["C25/30"]["id"], "rejected")
    assert f["status"] == "rejected"
    f = await decide(client, pm, fid, "proposed")
    assert f["decided_by_name"] is None and f["decided_at"] is None
    await decide(client, outsider, fid, expect=404)

    # cudzia firma analýzu nevidí ani nespustí
    assert (await client.get(f"{API}/documents/{d}/ai-analyses", headers=outsider.headers)).status_code == 404
    await analyze(client, outsider, d, expect=404)
    lst = (await client.get(f"{API}/documents/{d}/ai-analyses", headers=pm.headers)).json()
    assert len(lst) == 1 and lst[0]["can_decide"] is True

    # databáza: nový návrh je vždy "navrhnutý", výsledok analýzy je nemenný, rozhodnutia sú v audite
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        c.execute("INSERT INTO ai.findings (organization_id, project_id, analysis_id, position, category, label, value, status,"
                  " decided_by) SELECT organization_id, project_id, id, 999, 'x', 'x', 'x', 'confirmed', created_by"
                  " FROM ai.document_analyses WHERE id = %s", [a["id"]])
        row = c.execute("SELECT status, decided_by FROM ai.findings WHERE analysis_id = %s AND position = 999", [a["id"]]).fetchone()
        assert row == ("proposed", None)
        c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE ai.document_analyses SET summary = 'x' WHERE id = %s", [a["id"]])
        c.execute("RESET ROLE")
        n = c.execute("SELECT count(*) FROM core.audit_logs WHERE record_id = %s AND table_name = 'findings'", [fid]).fetchone()[0]
        assert n >= 2

    # sken bez textu v skúšobnom režime: žiadne vymyslené údaje, jasná správa o OCR
    scan = await doc(client, s3, pm, p["id"], ps.scan_pdf(), title="Sken")
    a2 = await analyze(client, pm, scan)
    assert a2["status"] == "no_text" and a2["findings"] == [] and "OCR" in a2["message"]
    # iba PDF; poškodené PDF sa uloží ako chybná analýza
    img = await doc(client, s3, pm, p["id"], b"\x89PNG\r\n" + b"0" * 100, mime="image/png", title="Foto")
    await analyze(client, pm, img, expect=422)
    bad = await doc(client, s3, pm, p["id"], b"%PDF-1.7\nnot really a pdf" + b"0" * 200, title="Zlé")
    a3 = await analyze(client, pm, bad)
    assert a3["status"] == "error" and a3["findings"] == []

    # subdodávateľ AI nepoužíva
    sub = await invite_and_join(client, owner, oid, "subcontractor", [p["id"]])
    r = await client.post(f"{API}/documents/{d}/ai-analysis", headers=sub.headers, json={"kind": "technical"})
    assert r.status_code in (403, 404)
    assert [x[0] for x in runs(oid)].count("document_analyst") == 3


async def test_invoice_pdf_checks_po_match_and_invoice_creation(client, s3):
    owner = Actor(unique_email("aii-owner"))
    org = await register(client, owner, 8900011)
    oid = org["id"]
    p = await new_project(client, owner, oid, "AII-1")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    sup_ico, sup_iban = ico(8900012), ps.iban_sk("09000000005012345678")
    sup = await supplier(client, owner, oid, name="Betón Plus s.r.o.", ico=sup_ico, iban=sup_iban)
    po = await order(client, pm, p["id"], sup["id"], [L("Betón C25/30", "8", "125")])
    await act(client, pm, po["id"], "submit")
    po = await act(client, owner, po["id"], "decide", approve=True)
    assert po["number"] and po["total_net"] == "1000.00"

    d = await doc(client, s3, pm, p["id"], ps.invoice(org["ico"], sup_ico, sup_iban, order_ref=po["number"]), title="Faktúra Betón Plus")
    a = await analyze(client, pm, d, "invoice")
    assert a["status"] == "ok" and a["kind"] == "invoice"
    v = {f["category"]: f["value"] for f in a["findings"]}
    assert v["invoice.number"] == "2026-0457" and v["invoice.supplier_ico"] == sup_ico and v["invoice.iban"] == sup_iban
    assert v["invoice.issue_date"] == "2026-12-05" and v["invoice.due_date"] == "2026-12-19"
    assert v["invoice.total_net"] == "1000.00" and v["invoice.total_vat"] == "230.00" and v["invoice.total_gross"] == "1230.00"
    assert v["invoice.supplier_name"] == "Betón Plus s.r.o." and v["invoice.order_ref"] == po["number"]
    lines = by_cat(a, "invoice.line")
    assert [json.loads(x["value"]) for x in lines] == [
        {"description": "Betón C25/30 XC2", "quantity": "8", "unit": "m3", "unit_price": "112.50", "vat_rate": 23, "net": "900.00"},
        {"description": "Čerpanie betónu", "quantity": "2", "unit": "hod", "unit_price": "50.00", "vat_rate": 23, "net": "100.00"}]
    assert lines[0]["source_verified"] and "112,50" in lines[0]["excerpt"] and lines[1]["page"] == 1
    for code in ("customer", "ico", "iban", "totals", "vat_rate", "lines", "dates", "supplier", "iban_registry", "duplicate", "po"):
        assert check(a, code)["status"] == "ok", (code, check(a, code))
    assert a["purchase_orders"][0]["id"] == po["id"] and a["purchase_orders"][0]["reference_match"] is True

    # faktúra vznikne iba z potvrdených údajov
    r = await client.post(f"{API}/document-analyses/{a['id']}/invoice", headers=pm.headers, json={})
    assert r.status_code == 422 and "potvrďte" in r.json()["detail"]
    for f in a["findings"]:
        await decide(client, pm, f["id"], "rejected" if f["id"] == lines[1]["id"] else "confirmed")
    r = await client.post(f"{API}/document-analyses/{a['id']}/invoice", headers=pm.headers, json={})
    assert r.status_code == 422 and "riadkov" in r.json()["detail"]                    # chýba riadok → nesedí základ
    await decide(client, pm, lines[1]["id"])
    r = await client.post(f"{API}/document-analyses/{a['id']}/invoice", headers=foreman.headers, json={})
    assert r.status_code == 403                                             # majster faktúry nezadáva
    r = await client.post(f"{API}/document-analyses/{a['id']}/invoice", headers=pm.headers, json={"purchase_order_id": po["id"]})
    assert r.status_code == 201, r.text
    inv_id = r.json()["invoice_id"]
    assert r.json()["total_gross"] == "1230.00" and r.json()["warning"] is None and r.json()["lines"] == 2
    inv = (await client.get(f"{API}/invoices/{inv_id}", headers=pm.headers)).json()
    assert inv["status"] == "draft" and inv["number"] == "2026-0457" and inv["partner_ico"] == sup_ico
    assert inv["purchase_order_id"] == po["id"] and inv["total_vat"] == "230.00" and "PDF" in inv["note"]
    assert inv["due_date"] == "2026-12-19" and inv["variable_symbol"] == "20260457"
    assert [(x["description"], x["quantity"], x["unit"], x["net_amount"]) for x in inv["lines"]] == [
        ("Betón C25/30 XC2", "8.0000", "m3", "900.00"), ("Čerpanie betónu", "2.0000", "hod", "100.00")]

    # druhýkrát nie – duplicita
    r = await client.post(f"{API}/document-analyses/{a['id']}/invoice", headers=pm.headers, json={})
    assert r.status_code == 409 and r.json()["invoice_id"] == inv_id
    a2 = (await client.get(f"{API}/documents/{d}/ai-analyses", headers=pm.headers)).json()[0]
    assert check(a2, "duplicate")["status"] == "fail" and check(a2, "duplicate")["link_id"] == inv_id

    # podvodná faktúra: iný IBAN ako v registri, vyššia suma ako objednávka, nie je adresovaná nám
    fake_iban = ps.iban_sk("11000000002612345678")
    pdf = ps.invoice("99999999", sup_ico, fake_iban, number="2026-0999", net="1 200,00",
                     lines=["Betón C25/30 XC2 8 m3 112,50 23 % 1 100,00", "Čerpanie betónu 2 hod 50,00 23 % 100,00"])
    d2 = await doc(client, s3, pm, p["id"], pdf, title="Podozrivá faktúra")
    b = await analyze(client, pm, d2, "invoice")
    assert check(b, "iban_registry")["status"] == "fail" and "podvod" in check(b, "iban_registry")["detail"]
    assert check(b, "customer")["status"] == "warn"
    assert check(b, "totals")["status"] == "fail"                            # 1200 + 230 ≠ 1230
    assert check(b, "lines")["status"] == "fail" and "1" in check(b, "lines")["detail"]   # 8 × 112,50 ≠ 1 100
    assert check(b, "po")["status"] == "fail" and "200.00" in check(b, "po")["detail"]
    # potvrdené rozporné sumy faktúru nevytvoria
    for f in b["findings"]:
        await decide(client, pm, f["id"])
    r = await client.post(f"{API}/document-analyses/{b['id']}/invoice", headers=pm.headers, json={})
    assert r.status_code == 422 and "nesedia" in r.json()["detail"]
    # zamietnutý údaj sa do kontrol nepočíta
    await decide(client, pm, by_cat(b, "invoice.iban")[0]["id"], "rejected")
    b2 = (await client.get(f"{API}/document-analyses/{b['id']}", headers=pm.headers)).json()
    assert not any(c["code"] in ("iban", "iban_registry") for c in b2["checks"])

    # majster bez práva na objednávky a dodávateľov dostane kontroly "nevidíte", nie cudzie údaje
    c_foreman = (await client.get(f"{API}/document-analyses/{a['id']}", headers=foreman.headers)).json()
    assert check(c_foreman, "duplicate")["status"] == "unknown"


async def test_model_extraction_source_verification_and_vision_ocr(client, s3, monkeypatch):
    owner = Actor(unique_email("aim-owner"))
    org = await register(client, owner, 8900021)
    oid = org["id"]
    p = await new_project(client, owner, oid, "AIM-1")
    s = get_settings()
    monkeypatch.setattr(s, "ai_gemini_api_key", "gm-test-key-1234567890")
    monkeypatch.setattr(s, "ai_groq_api_key", "gq-test-key-1234567890")
    await put_settings(client, owner, oid, provider="gemini", allow_external=True)

    calls = []
    answer = {
        "summary": "Statický výpočet železobetónového skeletu.", "profession": "Statika", "profession_confidence": 0.9,
        "items": [
            {"key": "param.concrete", "label": "Trieda betónu", "value": "C30/37", "page": 1,
             "excerpt": "Betón C30/37, stupeň vplyvu prostredia XC1", "confidence": 0.8},
            {"key": "param.cover", "label": "Krytie výstuže", "value": "35 mm", "page": 1,
             "excerpt": "krytie výstuže 35 mm", "confidence": 0.9},                       # v texte nie je → neoverené
            {"key": "param.snow_load", "label": "Zaťaženie snehom", "value": "1,05 kN/m2", "page": 7,
             "excerpt": "Betón C30/37", "confidence": 0.95},                               # strana neexistuje
        ]}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        return httpx.Response(200, json={"choices": [{"message": {"content": "```json\n" + json.dumps(answer) + "\n```"}}],
                                         "usage": {"prompt_tokens": 900, "completion_tokens": 200}})

    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(handler))
    d = await doc(client, s3, owner, p["id"], ps.make_pdf(ps.TECH))
    a = await analyze(client, owner, d)
    assert a["method"] == "ai_text" and a["provider"] == "gemini" and a["summary"].startswith("Statický")
    sent = calls[-1]["messages"][1]["content"]
    assert "=== STRANA 2 ===" in sent and "C25/30" in sent
    c30 = [f for f in by_cat(a, "param.concrete") if f["value"] == "C30/37"]
    assert len(c30) == 1 and float(c30[0]["confidence"]) >= 0.9                  # zhoda pravidla a modelu
    cover = by_cat(a, "param.cover")[0]
    assert cover["source_verified"] is False and float(cover["confidence"]) <= 0.3
    snow = by_cat(a, "param.snow_load")[0]
    assert snow["source_verified"] is False and float(snow["confidence"]) <= 0.3
    assert runs(oid)[-1][:3] == ("document_analyst", "gemini", "ok")

    # OCR skenu: model s obrázkami dostane vykreslené strany; nič nie je "overené"
    scan = await doc(client, s3, owner, p["id"], ps.scan_pdf(), title="Sken")
    a2 = await analyze(client, owner, scan)
    assert a2["method"] == "ai_vision" and a2["status"] == "ok"
    parts = calls[-1]["messages"][1]["content"]
    assert any(x["type"] == "image_url" and x["image_url"]["url"].startswith("data:image/jpeg;base64,") for x in parts)
    assert a2["findings"] and all(not f["source_verified"] and float(f["confidence"]) <= 0.5 for f in a2["findings"])

    # výpadok modelu: pravidlá stačia, používateľ je upozornený
    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(lambda r: httpx.Response(500)))
    a3 = await analyze(client, owner, d)
    assert a3["status"] == "ok" and a3["method"] == "rules" and "iba pravidlá" in a3["message"] and a3["findings"]
    # nečitateľná odpoveď modelu
    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "Neviem."}}]})))
    a4 = await analyze(client, owner, d)
    assert a4["method"] == "rules" and "nečitateľnú" in a4["message"]

    # poskytovateľ bez obrázkov skenu nerozumie – povie to, nevymýšľa
    await put_settings(client, owner, oid, provider="groq", allow_external=True)
    a5 = await analyze(client, owner, scan)
    assert a5["status"] == "no_text" and a5["findings"] == []
    assert "gm-test" not in json.dumps(a3) and all("gm-test" not in str(x) for x in runs(oid))

    # vypnutá AI: nič sa nečíta, pokus je v audite
    await put_settings(client, owner, oid, provider="mock", enabled=False)
    r = await client.post(f"{API}/documents/{d}/ai-analysis", headers=owner.headers, json={"kind": "technical"})
    assert r.status_code == 403 and runs(oid)[-1][2] == "disabled"


async def test_model_invoice_lines_mixed_vat(client, s3, monkeypatch):
    owner = Actor(unique_email("ail-owner"))
    org = await register(client, owner, 8900031)
    oid = org["id"]
    p = await new_project(client, owner, oid, "AIL-1")
    monkeypatch.setattr(get_settings(), "ai_openai_api_key", "sk-test-openai-1234567890")
    await put_settings(client, owner, oid, provider="openai", allow_external=True)
    sup_ico = ico(8900032)
    answer = {"summary": "Faktúra so zmiešanými sadzbami.", "items": [
        {"key": "invoice.line", "value": {"description": "Kniha – norma STN", "quantity": 1, "unit": "ks", "unit_price": 100, "vat_rate": 5,
                                          "net": 100}, "page": 1, "excerpt": "Kniha – norma STN 1 ks 100,00 5 % 100,00", "confidence": 0.9},
        {"key": "invoice.line", "value": {"description": "nevalidný", "quantity": 0, "unit_price": 1, "net": 0}, "page": 1},
        {"key": "invoice.line", "value": "nie je objekt", "page": 1}]}
    monkeypatch.setattr(ai_providers, "_transport", httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})))
    lines = ["Kniha – norma STN 1 ks 100,00 5 % 100,00", "Lešenie prenájom 10 deň 90,00 23 % 900,00"]
    pdf = ps.invoice(org["ico"], sup_ico, ps.iban_sk("09000000005012345678"), number="77", lines=lines)
    d = await doc(client, s3, owner, p["id"], pdf, title="Faktúra zmiešaná DPH")
    a = await analyze(client, owner, d, "invoice")
    ls = by_cat(a, "invoice.line")
    assert len(ls) == 2                                                      # model a pravidlo sa zhodli, nevalidné vypadli
    assert float(next(x for x in ls if "Kniha" in x["value"])["confidence"]) >= 0.9
    assert check(a, "lines")["status"] == "ok"
    assert check(a, "vat_rate")["status"] == "fail" and "212.00" in check(a, "vat_rate")["detail"]   # 5 + 207 ≠ 230
    for f in a["findings"]:
        await decide(client, owner, f["id"])
    # DPH na PDF (230) nesedí so súčtom riadkov 5 + 207 = 212 → faktúra vznikne, ale s upozornením
    r = await client.post(f"{API}/document-analyses/{a['id']}/invoice", headers=owner.headers, json={})
    assert r.status_code == 201, r.text
    assert r.json()["lines"] == 2 and r.json()["warning"]
    inv = (await client.get(f"{API}/invoices/{r.json()['invoice_id']}", headers=owner.headers)).json()
    assert sorted(float(x["vat_rate"]) for x in inv["lines"]) == [5, 23] and inv["total_vat"] == "212.00"

