"""Etapa 18: súlad parametrov v dokumentácii (medzi dokumentmi a revíziami) a cenové podklady pre rozpočet z vlastnej histórie."""
import pytest

from . import pdf_samples as ps
from .conftest import Actor, unique_email
from .test_ai_documents import analyze, decide, doc
from .test_budget_controlling import make_budget
from .test_core_flows import API, invite_and_join, new_project, register
from .test_documents import upload
from .test_finance import add_line, approve_inv, new_invoice
from .test_procurement import L, act, order, supplier

pytestmark = pytest.mark.asyncio

ARCH = [["SÚHRNNÁ TECHNICKÁ SPRÁVA – ARCHITEKTONICKÉ RIEŠENIE", "Pôdorys 1. NP, pohľady a rezy.",
         "Zastavaná plocha: 498,00 m2", "Úžitková plocha: 820,50 m2", "Podlahy: betón C25/30, skladba podláh podľa výkresu."]]


def issue(c, kind, cat):
    return next((i for i in c["issues"] if i["kind"] == kind and i["category"] == cat), None)


async def test_documentation_consistency_between_documents_and_revisions(client, s3):
    owner = Actor(unique_email("cons-owner"))
    org = await register(client, owner, 8900101)
    p = await new_project(client, owner, org["id"], "CON-1")
    pm = await invite_and_join(client, owner, org["id"], "project_manager", [p["id"]])
    outsider = Actor(unique_email("cons-out"))
    await register(client, outsider, 8900102, "Cudzia s.r.o.")

    statika = await doc(client, s3, pm, p["id"], ps.make_pdf(ps.TECH), title="Statika")
    arch = await doc(client, s3, pm, p["id"], ps.make_pdf(ARCH), title="Architektúra")
    a1, a2 = await analyze(client, pm, statika), await analyze(client, pm, arch)
    c = (await client.get(f"{API}/projects/{p['id']}/ai-consistency", headers=pm.headers)).json()
    assert c["analysed"] == 2 and c["documents"] == 2
    conflict = issue(c, "conflict", "param.built_area")
    assert conflict["severity"] == "warn" and {o["value"] for o in conflict["items"]} == {"512,40 m²", "498,00 m²"}
    assert {o["title"] for o in conflict["items"]} == {"Statika", "Architektúra"} and all(o["page"] == 1 for o in conflict["items"])
    cov = issue(c, "coverage", "param.concrete")
    assert cov["severity"] == "info" and {o["value"] for o in cov["items"]} == {"C30/37"}          # C25/30 je v oboch
    assert "statickej bezpečnosti" in c["note"]

    # obe hodnoty potvrdené → skutočný rozpor
    for a in (a1, a2):
        await decide(client, pm, next(f["id"] for f in a["findings"] if f["category"] == "param.built_area"))
    c = (await client.get(f"{API}/projects/{p['id']}/ai-consistency", headers=pm.headers)).json()
    assert issue(c, "conflict", "param.built_area")["severity"] == "fail" and c["issues"][0]["severity"] == "fail"
    # zamietnutá hodnota sa nepočíta
    await decide(client, pm, next(f["id"] for f in a2["findings"] if f["category"] == "param.built_area"), "rejected")
    c = (await client.get(f"{API}/projects/{p['id']}/ai-consistency", headers=pm.headers)).json()
    assert issue(c, "conflict", "param.built_area") is None

    # nová revízia statiky zmení triedu betónu
    tech2 = [[line.replace("C30/37", "C35/45") for line in ps.TECH[0]], ps.TECH[1]]
    t = await upload(client, s3, pm, p["id"], content=ps.make_pdf(tech2), document_id=statika)
    assert (await client.post(f"{API}/document-versions/{t['version_id']}/complete", headers=pm.headers)).status_code == 200
    await analyze(client, pm, statika)
    c = (await client.get(f"{API}/projects/{p['id']}/ai-consistency", headers=pm.headers)).json()
    rev = issue(c, "revision_change", "param.concrete")
    assert rev and "zrušené C30/37" in rev["detail"] and "pridané C35/45" in rev["detail"] and "verzia 1 → 2" in rev["detail"]
    assert {(o["version_no"], o["value"]) for o in rev["items"]} == {(1, "C30/37"), (2, "C35/45")}

    assert (await client.get(f"{API}/projects/{p['id']}/ai-consistency", headers=outsider.headers)).status_code == 404


async def test_budget_price_hints_from_own_history(client):
    owner = Actor(unique_email("ph-owner"))
    org = await register(client, owner, 8900111)
    oid = org["id"]
    pa = await new_project(client, owner, oid, "PH-A")
    pb = await new_project(client, owner, oid, "PH-B")
    pm_a = await invite_and_join(client, owner, oid, "project_manager", [pa["id"]])
    pm_b = await invite_and_join(client, owner, oid, "project_manager", [pb["id"]])

    sup = await supplier(client, owner, oid, name="Betonáreň s.r.o.")
    po = await order(client, pm_a, pa["id"], sup["id"], [L("Betón C25/30 XC2", "10", "110", unit="m3"),
                                                      L("Betón C25/30 XC2 čerpaný", "5", "120", unit="m3")])
    await act(client, pm_a, po["id"], "submit")
    po = await act(client, owner, po["id"], "decide", approve=True)
    inv = await new_invoice(client, owner, pa["id"])
    await add_line(client, owner, inv["id"], "4", "115", unit="m3", description="Betón C25/30 XC2")
    await approve_inv(client, owner, inv["id"])
    draft_po = await order(client, pm_a, pa["id"], sup["id"], [L("Betón C25/30 XC2", "1", "999", unit="m3")])   # neschválená
    assert draft_po["status"] == "draft"

    b = await make_budget(client, owner, pb["id"])
    for code, name, unit, cost in (("01", "Betón C25/30 XC2 do základov", "m³", "160"), ("02", "Výstuž B500B", "t", "900"),
                                   ("03", "Betón C25/30 XC2", "m2", "50"), ("04", "Betón C25/30 XC2 základy", "m3", "0")):
        r = await client.post(f"{API}/budgets/{b['id']}/items", headers=owner.headers, json={
            "code": code, "name": name, "unit": unit, "quantity": "10", "unit_cost": cost, "unit_price": "0", "cost_type": "material"})
        assert r.status_code == 201, r.text
    h = (await client.get(f"{API}/budgets/{b['id']}/ai-price-hints", headers=owner.headers)).json()
    it = {x["code"]: x for x in h["items"]}
    assert it["01"]["samples"] == 3 and it["01"]["median"] == "115.00" and it["01"]["min"] == "110.0000" and it["01"]["max"] == "120.0000"
    assert it["01"]["flag"] == "high" and it["01"]["deviation_pct"] == "39.1"                       # (160 − 115) / 115
    assert {s["source"] for s in it["01"]["sources"]} == {"purchase_order", "invoice"}
    assert all(s["project_number"] == "PH-A" and s["unit_price"] != "999.0000" for s in it["01"]["sources"])
    assert it["02"]["flag"] == "no_data" and it["02"]["samples"] == 0                               # nič nevymýšľa
    assert it["03"]["flag"] == "no_data"                                                            # iná jednotka
    assert it["04"]["flag"] == "zero"
    assert "Nie je to cenová ponuka" in h["note"]

    # PM druhej stavby nevidí objednávky ani faktúry prvej → žiadne podklady (RLS)
    r = await client.get(f"{API}/budgets/{b['id']}/ai-price-hints", headers=pm_b.headers)
    if r.status_code == 200:
        assert all(x["samples"] == 0 for x in r.json()["items"])
    else:
        assert r.status_code == 404
    assert (await client.get(f"{API}/budgets/{b['id']}/ai-price-hints", headers=pm_a.headers)).status_code == 404
