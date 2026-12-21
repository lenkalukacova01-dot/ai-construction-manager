"""Etapa 29: čítanie textu dokumentov na pozadí (plánovaná úloha, service_role, vypnutie vo firme, opakované zlyhanie)
a dopad schválených zmenových listov na controlling (upravená zmluvná cena, plán nákladov, marža) a termín harmonogramu."""
from decimal import Decimal as D

import psycopg
import pytest

from app import storage
from app.config import get_settings

from .conftest import TEST_DSN, Actor, unique_email
from .test_budget_controlling import add_cost, add_item, approve, make_budget
from .test_changes import _co, _decide, _submit
from .test_core_flows import API, invite_and_join, new_project, register
from .test_doc_search import DOCX_MIME, make_docx, put_doc
from .test_ocr_drawings import PLAN_DXF

pytestmark = pytest.mark.asyncio
SECRET = "cron-test-secret-1234567890"


def _sql(query: str, params: list):
    with psycopg.connect(TEST_DSN) as c:
        return c.execute(query, params).fetchall()


async def _run(client, n=6):
    """Spúšťa úlohu, kým nie je fronta prázdna (iné testy v tej istej DB môžu mať vlastné čakajúce dokumenty)."""
    total = 0
    for _ in range(n):
        r = await client.get(f"{API}/internal/documents/text-index/run", headers={"Authorization": f"Bearer {SECRET}"})
        assert r.status_code == 200, r.text
        total += r.json()["indexed"]
        if not r.json()["remaining"]:
            break
    return total


async def test_background_text_index(client, s3, monkeypatch):
    monkeypatch.setattr(get_settings(), "cron_secret", SECRET)
    owner = Actor(unique_email("bg-owner"))
    oid = (await register(client, owner, 8901201))["id"]
    pid = (await new_project(client, owner, oid, "BG-1"))["id"]
    other = Actor(unique_email("bg-other"))
    oid2 = (await register(client, other, 8901202))["id"]
    pid2 = (await new_project(client, other, oid2, "BG-2"))["id"]
    r = await client.patch(f"{API}/organizations/{oid2}/security", headers=other.headers, json={"auto_index_documents": False})
    assert r.status_code == 200 and r.json()["auto_index_documents"] is False

    d1 = await put_doc(client, s3, owner, pid, make_docx(["Tepelná izolácia: minerálna vlna 200 mm."]), "TS.docx", DOCX_MIME, "TS")
    d2 = await put_doc(client, s3, owner, pid, PLAN_DXF.encode(), "podorys.dxf", "application/dxf", "Pôdorys")
    d3 = await put_doc(client, s3, other, pid2, make_docx(["Tajné"]), "x.docx", DOCX_MIME, "Druhá firma")
    d4 = await put_doc(client, s3, owner, pid, make_docx(["Zlý"]), "zly.docx", DOCX_MIME, "Nedostupný súbor")

    # Bez kľúča alebo so zlým kľúčom sa úloha nespustí.
    assert (await client.get(f"{API}/internal/documents/text-index/run")).status_code == 401
    assert (await client.get(f"{API}/internal/documents/text-index/run", headers={"Authorization": "Bearer zly"})).status_code == 401

    real = storage.read_bytes
    bad_key = _sql("SELECT v.storage_key FROM documents.document_versions v WHERE v.document_id = %s", [d4])[0][0]

    def read(key, limit):
        if key == bad_key:
            raise OSError("S3 nedostupné")
        return real(key, limit)

    monkeypatch.setattr(storage, "read_bytes", read)
    await _run(client)

    got = (await client.get(f"{API}/documents/{d1}/text-index", headers=owner.headers)).json()
    assert got["status"] == "ok" and got["format"] == "docx"
    got = (await client.get(f"{API}/documents/{d2}/text-index", headers=owner.headers)).json()
    assert got["drawing"]["drawing_number"] == "D.1.1-03"
    assert (await client.get(f"{API}/documents/{d3}/text-index", headers=other.headers)).json() is None   # firma to vypla
    assert (await client.get(f"{API}/documents/{d4}/text-index", headers=owner.headers)).json() is None   # zlyhalo
    assert _sql("SELECT attempts FROM documents.index_attempts a JOIN documents.document_versions v ON v.id = a.version_id"
                " WHERE v.document_id = %s", [d4]) == [(1,)]
    # Zlyhaný súbor sa hneď znova neskúša (najskôr o 15 minút, najviac 3-krát).
    pending = _sql("SELECT document_id FROM documents.pending_text_index(100)", [])
    assert (d4,) not in [(str(x[0]),) for x in pending]
    # Text zapísaný úlohou je ako pri používateľovi: indexed_by je prázdne (systém), vyhľadávanie a RLS fungujú.
    assert _sql("SELECT indexed_by FROM documents.text_index WHERE document_id = %s", [d1]) == [(None,)]
    s = (await client.get(f"{API}/projects/{pid}/documents/search", headers=owner.headers, params={"q": "mineralna vlna"})).json()
    assert s["hits"][0]["document_id"] == d1

    # service_role smie iba výslovne povolené funkcie, nie priamy zápis do tabuliek.
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE service_role")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("DELETE FROM documents.text_chunks")
    # Bežný používateľ funkcie plánovanej úlohy volať nesmie.
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT * FROM documents.pending_text_index(5)")


async def test_change_orders_in_controlling_and_schedule(client):
    owner = Actor(unique_email("chi-owner"))
    oid = (await register(client, owner, 8901203))["id"]
    p = await new_project(client, owner, oid, "CHI-1", contract_value="100000.00", start_date="2026-03-01", end_date="2026-10-31")
    pid = p["id"]
    acc = await invite_and_join(client, owner, oid, "accountant", [])
    site = await invite_and_join(client, owner, oid, "site_manager", [pid])
    b = await make_budget(client, owner, pid)
    await add_item(client, owner, b["id"], "100", "1", "50000", "60000")
    await add_item(client, owner, b["id"], "200", "1", "20000", "25000")
    await approve(client, owner, b["id"])
    await add_cost(client, owner, pid, "30000", "other", "100")

    base = (await client.get(f"{API}/projects/{pid}/indicators", headers=owner.headers)).json()
    assert D(base["forecast_margin"]) == D("30000.00") and base["changes"]["approved_count"] == 0
    assert D(base["revised_contract_value"]) == D("100000.00")

    # Zmena 1: viacpráce na kóde 100 s odhadom nákladu; jeden riadok bez kódu a bez odhadu.
    co1 = await _co(client, owner, pid, "Rozšírenie terasy", [
        {"description": "Betón terasy", "unit": "m3", "quantity": "10", "unit_price": "500", "unit_cost": "350", "budget_code": "100"},
        {"description": "Zábradlie", "unit": "m", "quantity": "4", "unit_price": "250"}], days=14)
    # Zmena 2: menej práce na kóde 200 (záporné množstvo), čaká na schválenie – do ekonomiky sa ešte nepočíta.
    co2 = await _co(client, owner, pid, "Vypustenie dlažby", [
        {"description": "Dlažba", "unit": "m2", "quantity": "-20", "unit_price": "40", "unit_cost": "30", "budget_code": "200"}])
    await _submit(client, owner, co1)
    await _submit(client, owner, co2)
    ind = (await client.get(f"{API}/projects/{pid}/indicators", headers=owner.headers)).json()
    assert ind["changes"]["approved_count"] == 0 and D(ind["changes"]["pending_price"]) == D("5200.00")   # 6000 + (-800)
    assert (await _decide(client, acc, co1)).status_code == 200

    ind = (await client.get(f"{API}/projects/{pid}/indicators", headers=owner.headers)).json()
    ch = ind["changes"]
    assert ch["approved_count"] == 1 and D(ch["approved_price"]) == D("6000.00") and D(ch["approved_cost"]) == D("3500.00")
    assert ch["lines_without_cost"] == 1 and ch["extension_days"] == 14
    assert D(ind["revised_contract_value"]) == D("106000.00") and D(ind["revised_planned_cost"]) == D("73500.00")
    assert D(ind["revised_planned_margin"]) == D("32500.00")
    assert D(ind["planned_cost"]) == D("70000.00")                                    # pôvodný rozpočet sa nemení
    item = {i["code"]: i for i in ind["items"]}["100"]
    assert D(item["change_cost"]) == D("3500.00") and D(item["revised_planned_cost"]) == D("53500.00")
    assert D(ind["forecast_cost"]) == D("73500.00") and D(ind["forecast_margin"]) == D("32500.00")

    # Súhrn zmien: náklad vidí iba ten, kto vidí ekonomiku.
    s = (await client.get(f"{API}/projects/{pid}/changes", headers=owner.headers)).json()["summary"]
    assert D(s["approved_cost"]) == D("3500.00") and s["approved_lines_without_cost"] == 1
    detail = (await client.get(f"{API}/change-orders/{co1['id']}", headers=owner.headers)).json()
    assert D(detail["lines"][0]["unit_cost"]) == D("350.0000") and D(detail["lines"][0]["cost_amount"]) == D("3500.00")
    detail = (await client.get(f"{API}/change-orders/{co1['id']}", headers=site.headers)).json()   # stavbyvedúci má aj ekonomiku
    assert detail["lines"][1]["unit_cost"] is None and detail["lines"][1]["cost_amount"] is None            # riadok bez odhadu

    # Harmonogram a predikcia počítajú s predĺženým termínom.
    sch = (await client.get(f"{API}/projects/{pid}/schedule", headers=owner.headers)).json()
    assert sch["contract_end"] == "2026-10-31" and sch["extension_days"] == 14 and sch["revised_end"] == "2026-11-14"
    r = await client.post(f"{API}/projects/{pid}/schedule/activities", headers=owner.headers, json={
        "name": "Hrubá stavba", "start_date": "2026-03-01", "end_date": "2026-11-20"})
    assert r.status_code == 201, r.text
    assert r.json()["finish_vs_deadline_days"] == 6
    fc = (await client.get(f"{API}/projects/{pid}/ai-forecast", headers=owner.headers)).json()
    assert fc["schedule"]["contract_finish"] == "2026-11-14"
