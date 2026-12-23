"""Etapa 50: portál subdodávateľa."""

import io
from datetime import timedelta

import psycopg
import pytest
from PIL import Image

from .conftest import TEST_DSN
from .test_core_flows import API, new_project
from .test_diary_media import jpeg
from .test_documents import PDF
from .test_documents import upload as upload_document
from .test_outbound import TODAY, db, inbox, mail, opts, send  # noqa: F401 – mail je fixture
from .test_outbound_documents import setup
from .test_passport import call
from .test_procurement import L, act, order, supplier
from .test_quality import issue


async def test_supplier_portal(client, s3, mail):  # noqa: F811
    owner, oid, pid, pm, worker, rival = await setup(client, "sp", 9500001, contract_value="98765.00")
    ours = await supplier(client, owner, oid, "Fasády s.r.o.", email="majster@fasady.sk", phone="0905 222 333")
    other = await supplier(client, owner, oid, "Strechy s.r.o.")
    page = f"/projects/{pid}/supplier-portal"
    base = f"{page}/{ours['id']}"
    await call(client, worker, "GET", page, expect=403)
    await call(client, rival, "GET", page, expect=404)
    await call(client, worker, "POST", f"{base}/links", {"label": "Majster"}, expect=403)
    await call(client, rival, "POST", f"{base}/links", {"label": "Majster"}, expect=404)

    today = str(TODAY)
    mine = await issue(client, pm, pid, title="Prasklina v omietke", responsible_supplier_id=ours["id"], due_date=today, location="1. NP")
    foreign = await issue(client, pm, pid, title="CUDZÍ nedostatok", responsible_supplier_id=other["id"])
    soon = str(TODAY + timedelta(days=5))
    po = await order(client, pm, pid, ours["id"], [L("Omietka", "10", "25")], title="Omietka na fasádu", delivery_date=soon)
    draft = await order(client, pm, pid, ours["id"], [L("Návrh", "1", "777")], title="NÁVRH objednávky")
    cudzia = await order(client, pm, pid, other["id"], [L("Krytina", "1", "555")], title="CUDZIA objednávka")
    for o in (po, cudzia):
        await act(client, pm, o["id"], "submit")
        await act(client, owner, o["id"], "decide", approve=True)
    for name in ("Omietanie", "TAJNÁ činnosť"):
        r = await client.post(
            f"{API}/projects/{pid}/schedule/activities",
            headers=owner.headers,
            json={"name": name, "start_date": "2027-03-01", "end_date": "2027-03-10", "description": "INTERNE", "team": "INTERNE"},
        )
        assert r.status_code == 201, r.text
    doc = await upload_document(client, s3, owner, pid, title="Výkres fasády")
    await call(client, owner, "POST", f"/document-versions/{doc['version_id']}/complete")

    o = await call(client, owner, "GET", page)
    assert o["supplier_id"] is None and {s["name"]: (s["open_issues"], s["orders"]) for s in o["suppliers"]} == {
        "Fasády s.r.o.": (1, 1),
        "Strechy s.r.o.": (1, 1),
    }
    o = await call(client, owner, "GET", f"{page}?supplier_id={ours['id']}")
    activity = next(a for a in o["more_activities"] if a["name"] == "Omietanie")
    drawing = o["more_documents"][0]
    await call(client, owner, "POST", f"{base}/items", {}, expect=422)
    await call(client, rival, "POST", f"{base}/items", {"activity_id": activity["id"]}, expect=404)
    for _ in range(2):  # opakované pridanie nič nezdvojí
        await call(client, owner, "POST", f"{base}/items", {"activity_id": activity["id"]}, expect=204)
        await call(client, owner, "POST", f"{base}/items", {"document_id": drawing["id"]}, expect=204)

    full = await call(client, pm, "POST", f"{base}/links", {"label": "Majster", "show_orders": True}, expect=201)
    plain = await call(client, pm, "POST", f"{base}/links", {"label": "Predák"}, expect=201)
    url, look = (f"{API}/public/supplier-portals/{x['token']}" for x in (full, plain))
    r = await client.get(url)
    assert r.status_code == 200, r.text
    v = r.json()
    for hidden in ("CUDZ", "TAJNÁ", "INTERNE", "NÁVRH", "98765", "Strechy", "storage_key", "org/"):
        assert hidden not in r.text
    assert v["supplier"] == "Fasády s.r.o." and [a["name"] for a in v["activities"]] == ["Omietanie"]
    assert [i["title"] for i in v["issues"]] == ["Prasklina v omietke"] and v["issues"][0]["answer"] is None
    assert [(p["title"], p["total_net"], p["can_respond"]) for p in v["orders"]] == [("Omietka na fasádu", "250.00", True)]
    w = (await client.get(look)).json()
    assert w["orders"] == [] and w["issues"]

    # Odkazy investora a subdodávateľa sú oddelené.
    investor = await call(client, pm, "POST", f"/projects/{pid}/portal/links", {"label": "Investor", "can_sign": True}, expect=201)
    assert (await client.get(f"{API}/public/portals/{full['token']}")).status_code == 410
    assert (await client.get(f"{API}/public/supplier-portals/{investor['token']}")).status_code == 410
    assert [x["label"] for x in (await call(client, owner, "GET", f"/projects/{pid}/portal"))["links"]] == ["Investor"]

    # Dokument je vždy v platnej verzii.
    f = v["documents"][0]
    assert f["version_no"] == 1 and "X-Amz-Signature" in (await client.get(f"{url}/files/{f['id']}")).json()["url"]
    new = await upload_document(client, s3, owner, pid, content=PDF + b"2", document_id=drawing["id"])
    await call(client, owner, "POST", f"/document-versions/{new['version_id']}/complete")
    assert (await client.get(url)).json()["documents"][0]["version_no"] == 2
    assert (await client.get(f"{url}/files/{drawing['id']}")).status_code == 404  # id dokumentu z aplikácie neotvorí nič

    # Fotka nedostatku: iba vlastného.
    keys = {}
    for i in (mine, foreign):
        key = f"org/{oid}/projects/{pid}/quality/{i['id']}"
        s3.put_object(Bucket="acm-test", Key=key, Body=jpeg())
        keys[i["id"]] = db(
            "INSERT INTO quality.attachments (organization_id, project_id, issue_id, storage_key, file_name, mime_type, size_bytes, status)"
            " VALUES (%s, %s, %s, %s, 'f.jpg', 'image/jpeg', 100, 'ready') RETURNING id",
            [oid, pid, i["id"], key],
        )[0][0]
    assert (await client.get(url)).json()["issues"][0]["photos"] == [str(keys[mine["id"]])]
    img = await client.get(f"{url}/files/{keys[mine['id']]}?size=thumb")
    assert max(Image.open(io.BytesIO(img.content)).size) == 480
    assert (await client.get(f"{url}/files/{keys[foreign['id']]}")).status_code == 404

    # Odpovede
    q, p = f"{url}/quality_issue/{mine['id']}/answer", f"{url}/purchase_order/{po['id']}/answer"
    late = {"response": "other_date", "name": "Ján Majster", "due": str(TODAY + timedelta(days=5))}
    assert (await client.post(q, json={**late, "due": str(TODAY - timedelta(days=1))})).status_code == 422
    assert (await client.post(q, json={**late, "due": None})).status_code == 422
    assert (await client.post(p, json={"response": "done", "name": "Ján"})).status_code == 422
    assert (await client.post(f"{look}/purchase_order/{po['id']}/answer", json=late)).status_code == 404
    assert (await client.post(f"{url}/quality_issue/{foreign['id']}/answer", json=late)).status_code == 404
    assert (await client.post(f"{url}/purchase_order/{cudzia['id']}/answer", json=late)).status_code == 404
    assert (await client.post(f"{url}/purchase_order/{draft['id']}/answer", json=late)).status_code == 404
    assert (await client.post(q, json=late)).status_code == 204
    assert (await client.post(q, json={"response": "done", "name": "Ján Majster", "note": "Opravené."})).status_code == 204
    assert (await client.post(p, json=late)).status_code == 204
    v = (await client.get(url)).json()
    assert v["issues"][0]["answer"]["response"] == "done" and v["issues"][0]["status"] == "open"  # stav mení iba firma
    assert v["orders"][0]["answer"]["response"] == "confirmed"
    assert inbox(pm, "quality_response") == [
        "Subdodávateľ navrhol termín: Prasklina v omietke",
        "Subdodávateľ hlási odstránenie: Prasklina v omietke",
    ]
    assert len(inbox(pm, "order_response")) == 1
    h = (await opts(client, pm, "quality_issue", mine["id"]))["history"]
    assert [(x["channel"], x["response"]) for x in h] == [("portal", "done"), ("portal", "other_date")]
    o = await call(client, owner, "GET", f"{page}?supplier_id={ours['id']}")
    assert [a["subject_type"] for a in o["answers"]] == ["purchase_order", "quality_issue", "quality_issue"]
    db(
        "INSERT INTO portal.supplier_answers (organization_id, project_id, supplier_id, link_id, subject_type, subject_id, response, name)"
        " SELECT organization_id, project_id, supplier_id, link_id, subject_type, subject_id, 'done', name FROM portal.supplier_answers,"
        " generate_series(1, 30) WHERE link_id = %s AND subject_type = 'purchase_order'",
        [full["id"]],
    )
    assert (await client.post(q, json=late)).status_code == 429

    # Odoslanie odkazu, odobratie a zrušenie
    s = await opts(client, pm, "portal_link", full["id"])
    assert s["recipients"][0]["email"] == "majster@fasady.sk" and s["short_message"].isascii() and "objednávky" in s["message"]
    mail.clear()
    r = await send(client, pm, "portal_link", full["id"], channel="email", to="majster@fasady.sk", token=full["token"])
    assert r["url"].endswith(f"/share/supplier/{full['token']}") and mail
    r = await send(client, owner, "portal_link", plain["id"], channel="sms", to="0905 999 888", token=plain["token"], save_contact=True)
    assert db("SELECT phone FROM procurement.suppliers WHERE id = %s", [ours["id"]])[0][0] == "+421905999888"
    await call(client, rival, "DELETE", f"/supplier-portal-items/{o['documents'][0]['id']}", expect=404)
    for i in (o["documents"][0]["id"], o["activities"][0]["id"]):
        await call(client, owner, "DELETE", f"/supplier-portal-items/{i}", expect=204)
    v = (await client.get(url)).json()
    assert v["documents"] == [] and v["activities"] == []
    await call(client, pm, "POST", f"/portal-links/{full['id']}/revoke", expect=204)
    assert (await client.get(url)).status_code == 410 and (await client.post(q, json=late)).status_code == 410


async def test_supplier_portal_isolation(client, s3):
    owner, oid, pid, pm, worker, rival = await setup(client, "si", 9500003)
    sup = await supplier(client, owner, oid)
    rid = str(db("SELECT organization_id FROM core.user_roles WHERE user_id = %s", [rival.id])[0][0])
    theirs = await supplier(client, rival, rid, "Cudzí dodávateľ")
    second = (await new_project(client, owner, oid, "SI-2"))["id"]
    await call(client, owner, "GET", f"/projects/{pid}/supplier-portal?supplier_id={theirs['id']}", expect=404)
    await call(client, owner, "POST", f"/projects/{pid}/supplier-portal/{theirs['id']}/links", {"label": "Omyl"}, expect=404)
    doc = await upload_document(client, s3, owner, pid, title="Zmluva")
    await call(client, owner, "POST", f"/document-versions/{doc['version_id']}/complete")
    path = f"/projects/{pid}/supplier-portal/{sup['id']}/items"
    did = (await call(client, owner, "GET", f"/projects/{pid}/supplier-portal?supplier_id={sup['id']}"))["more_documents"][0]["id"]
    await call(client, owner, "POST", f"/projects/{second}/supplier-portal/{sup['id']}/items", {"document_id": did}, expect=404)
    await call(client, owner, "POST", path, {"document_id": did}, expect=204)
    link = await call(client, owner, "POST", f"/projects/{pid}/supplier-portal/{sup['id']}/links", {"label": "Firma"}, expect=201)
    url = f"{API}/public/supplier-portals/{link['token']}"
    item = (await client.get(url)).json()["documents"][0]["id"]
    db("UPDATE documents.documents SET category = 'contract' WHERE id = %s", [did])  # preradenie medzi zmluvy ho z portálu skryje
    assert (await client.get(url)).json()["documents"] == [] and (await client.get(f"{url}/files/{item}")).status_code == 404
    await call(client, owner, "POST", path, {"document_id": did}, expect=422)

    for role, query in (("anon", "SELECT * FROM portal.supplier_items"), ("anon", "SELECT * FROM portal._any_by_token('x', true)"),
                        ("authenticated", "SELECT portal.supplier_view('x')")):  # fmt: skip
        with psycopg.connect(TEST_DSN) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(f"SET ROLE {role}")
            c.execute(query)
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, true)", [f'{{"sub": "{rival.id}", "role": "authenticated"}}'])
        assert c.execute("SELECT count(*) FROM portal.supplier_items").fetchone()[0] == 0
