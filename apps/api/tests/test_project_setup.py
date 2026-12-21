"""Príprava stavby z podkladov: návrh kategórií, rozpočtu z CSV a údajov stavby; nič sa nezapíše bez potvrdenia;
použitie je všetko alebo nič a rešpektuje oprávnenia."""
import pytest

from app.routers.project_setup import classify

from .conftest import Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_doc_search import DOCX_MIME, key_from_url, make_docx
from .test_ocr_drawings import PLAN_DXF


BUDGET_CSV = "Kód;Názov;MJ;Množstvo;Jednotkový náklad\n271-01;Základové pásy;m3;12,5;95\n311-02;Murivo obvodové;m2;140;38,4\n"


async def upload(client, s3, actor, pid, content: bytes, file_name: str, mime: str, category="other") -> str:
    r = await client.post(f"{API}/projects/{pid}/documents/uploads", headers=actor.headers, json={
        "document_id": None, "title": file_name.rsplit(".", 1)[0], "category": category, "file_name": file_name,
        "mime_type": mime, "size_bytes": len(content)})
    assert r.status_code == 201, r.text
    t = r.json()
    s3.put_object(Bucket="acm-test", Key=key_from_url(t["upload_url"]), Body=content, ContentType=mime)
    assert (await client.post(f"{API}/document-versions/{t['version_id']}/complete", headers=actor.headers)).status_code == 200
    return t["document_id"]


def test_classify_rules():
    assert classify("D1_podorys_1NP.pdf", "D1 podorys", "", "application/pdf", False)[0] == "drawing"
    assert classify("plan.dwg", "plan", "", "application/acad", False)[0] == "drawing"
    assert classify("TS.pdf", "TS", "Súhrnná technická správa stavby", "application/pdf", False)[0] == "technical_report"
    assert classify("ZoD_2026.pdf", "Zmluva o dielo", "", "application/pdf", False)[0] == "contract"
    assert classify("foto.jpg", "foto", "", "image/jpeg", False)[0] == "photo"
    assert classify("xyz.pdf", "xyz", "", "application/pdf", False)[0] is None


@pytest.mark.asyncio
async def test_project_setup_flow(client, s3):
    owner = Actor(unique_email("setup-owner"))
    oid = (await register(client, owner, 8901501))["id"]
    p = await new_project(client, owner, oid, "PS-1")
    pid = p["id"]
    worker = await invite_and_join(client, owner, oid, "employee", [pid])

    ts = await upload(client, s3, owner, pid, make_docx([
        "Súhrnná technická správa", "Investor: Mesto Žilina", "Miesto stavby: Hlavná 5, 010 01 Žilina",
        "Nosné konštrukcie z betónu C30/37."]), "sprava.docx", DOCX_MIME)
    dxf = await upload(client, s3, owner, pid, PLAN_DXF.encode(), "podorys-1np.dxf", "application/dxf")
    csv_id = await upload(client, s3, owner, pid, BUDGET_CSV.encode("utf-8"), "rozpocet.csv", "text/csv")
    bad_csv = await upload(client, s3, owner, pid, b"nieco;ine\n1;2\n", "zly.csv", "text/csv")
    kept = await upload(client, s3, owner, pid, make_docx(["Zmluva o dielo"]), "zod.docx", DOCX_MIME, category="contract")

    r = await client.post(f"{API}/projects/{pid}/documents/text-index", headers=owner.headers)
    assert r.status_code == 200, r.text

    r = await client.get(f"{API}/projects/{pid}/setup/proposal", headers=owner.headers)
    assert r.status_code == 200, r.text
    prop = r.json()
    cats = {c["document_id"]: c for c in prop["categories"]}
    assert cats[ts]["suggested"] == "technical_report" and cats[ts]["apply_by_default"]
    assert cats[dxf]["suggested"] == "drawing"
    assert kept not in cats                       # správna kategória sa nemení
    budgets = {b["document_id"]: b for b in prop["budgets"]}
    assert budgets[csv_id]["items"] == 2 and budgets[csv_id]["errors"] == []
    assert budgets[bad_csv]["items"] == 0 and budgets[bad_csv]["errors"]
    fields = {f["field"]: f for f in prop["fields"]}
    assert fields["client_name"]["value"] == "Mesto Žilina" and "sprava" in fields["client_name"]["source"]
    assert fields["site_address"]["value"].startswith("Hlavná 5")
    assert ts in prop["technical_reports"]

    # Návrh nič nezapísal.
    doc = (await client.get(f"{API}/documents/{ts}", headers=owner.headers)).json()
    assert doc["category"] == "other"
    assert (await client.get(f"{API}/projects/{pid}/budgets", headers=owner.headers)).json() == []

    body = {"project_version": prop["project_version"],
            "categories": [{"document_id": c["document_id"], "version": c["version"], "category": c["suggested"]}
                           for c in prop["categories"]],
            "budget_document_ids": [csv_id], "client_name": "Mesto Žilina", "site_address": fields["site_address"]["value"]}

    # Bez oprávnení sa nezmení nič; chybný súbor rozpočtu vráti 422 a nezmení nič (všetko alebo nič).
    assert (await client.post(f"{API}/projects/{pid}/setup/apply", headers=worker.headers, json=body)).status_code in (403, 404)
    r = await client.post(f"{API}/projects/{pid}/setup/apply", headers=owner.headers,
                          json={**body, "budget_document_ids": [csv_id, bad_csv]})
    assert r.status_code == 422
    assert (await client.get(f"{API}/documents/{ts}", headers=owner.headers)).json()["category"] == "other"

    r = await client.post(f"{API}/projects/{pid}/setup/apply", headers=owner.headers, json=body)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["project_updated"] and len(res["budgets"]) == 1 and res["categories"] == len(prop["categories"])
    assert (await client.get(f"{API}/documents/{ts}", headers=owner.headers)).json()["category"] == "technical_report"
    proj = (await client.get(f"{API}/projects/{pid}", headers=owner.headers)).json()
    assert proj["client_name"] == "Mesto Žilina" and proj["site_address"].startswith("Hlavná 5")
    b = (await client.get(f"{API}/budgets/{res['budgets'][0]}", headers=owner.headers)).json()
    assert b["status"] == "draft" and [i["code"] for i in b["items"]] == ["271-01", "311-02"]

    # Opakované použitie so starou verziou záznamu skončí konfliktom.
    assert (await client.post(f"{API}/projects/{pid}/setup/apply", headers=owner.headers, json=body)).status_code == 409
