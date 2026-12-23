"""Etapa 49: portál investora."""

import io

import psycopg
import pytest
from PIL import Image

from .conftest import TEST_DSN, signature_png
from .test_changes import _co, _decide, _submit
from .test_core_flows import API, new_project
from .test_diary_media import add_photo, jpeg
from .test_documents import PDF
from .test_documents import upload as upload_document
from .test_outbound import db, inbox, mail, opts, send  # noqa: F401 – mail je fixture
from .test_outbound_documents import setup, text
from .test_passport import call


async def approved_change(client, pm, owner, pid, title="Zateplenie sokla", price="250"):
    lines = [{"description": "Doska XPS", "unit": "m2", "quantity": "10", "unit_price": price, "unit_cost": "17"}]
    co = await _submit(client, pm, await _co(client, pm, pid, title, lines, days=5))
    while co["status"] == "submitted":
        r = await _decide(client, owner, co)
        assert r.status_code == 200, r.text
        co = r.json()
    return co


async def test_portal_content_and_signing(client, s3, mail):  # noqa: F811
    owner, oid, pid, pm, worker, rival = await setup(client, "po", 9490001, contract_value="98765.00")
    base = f"/projects/{pid}/portal"
    await call(client, worker, "GET", base, expect=403)
    await call(client, rival, "GET", base, expect=404)
    await call(client, worker, "POST", f"{base}/links", {"label": "Investor"}, expect=403)
    await call(client, rival, "POST", f"{base}/links", {"label": "Investor"}, expect=404)

    phase = await client.post(f"{API}/projects/{pid}/schedule/phases", headers=owner.headers, json={"name": "Hrubá stavba", "position": 1})
    assert phase.status_code == 201, phase.text
    ph_id = phase.json()["id"]
    for a in (
        {"name": "Murovanie", "start_date": "2027-03-01", "end_date": "2027-03-10", "phase_id": ph_id,
         "description": "INTERNE: subdodávateľ mešká", "team": "INTERNE partia"},
        {"name": "Kolaudácia", "start_date": "2027-06-01", "end_date": "2027-06-01", "is_milestone": True},
    ):  # fmt: skip
        r = await client.post(f"{API}/projects/{pid}/schedule/activities", headers=owner.headers, json=a)
        assert r.status_code == 201, r.text
    db("UPDATE schedule.activities SET progress_pct = 50 WHERE project_id = %s AND NOT is_milestone", [pid])
    r = await client.post(
        f"{API}/projects/{pid}/diary",
        headers=owner.headers,
        json={"entry_date": "2026-01-10", "work_description": "INTERNE: betonáž", "workers_count": 4},
    )
    assert r.status_code == 201, r.text
    entry = r.json()
    shown = await add_photo(client, s3, owner, entry["id"], jpeg(), caption="Základová doska")
    secret = await add_photo(client, s3, owner, entry["id"], jpeg((0, 0, 0)), caption="TAJNÁ fotka")
    doc = await upload_document(client, s3, owner, pid, title="Stavebné povolenie")
    await call(client, owner, "POST", f"/document-versions/{doc['version_id']}/complete")
    co = await approved_change(client, pm, owner, pid)

    o = await call(client, owner, "GET", base)
    assert len(o["more_photos"]) == 2 and len(o["more_documents"]) == 1 and [c["code"] for c in o["more_changes"]] == ["ZL-01"]
    assert o["activities"] == 2 and not o["photos"] and o["can_sign_links"]
    await call(client, owner, "POST", f"{base}/photos", {"photo_ids": [shown["id"]]}, expect=204)
    await call(client, owner, "POST", f"{base}/documents", {"document_id": o["more_documents"][0]["id"]}, expect=204)
    await call(client, pm, "POST", f"{base}/changes", {"change_id": co["id"]}, expect=204)
    await call(client, pm, "POST", f"{base}/changes", {"change_id": co["id"]}, expect=409)
    s = {
        "message": "Vitajte na stavbe.",
        "contact_name": "Ján Vedúci",
        "contact_phone": "0905 111 222",
        "show_activities": True,
        "version": 0,
    }
    await call(client, owner, "PUT", base, s, expect=204)
    await call(client, owner, "PUT", base, s, expect=409)
    await call(client, owner, "PUT", base, {**s, "contact_phone": "volajte"}, expect=422)

    signer = await call(client, pm, "POST", f"{base}/links", {"label": "Investor", "can_sign": True}, expect=201)
    viewer = await call(client, pm, "POST", f"{base}/links", {"label": "Dozor"}, expect=201)
    url, look = (f"{API}/public/portals/{x['token']}" for x in (signer, viewer))
    r = await client.get(url)
    assert r.status_code == 200, r.text
    v = r.json()
    for hidden in ("INTERNE", "TAJNÁ", "98765", "17.00", "storage_key", "org/"):
        assert hidden not in r.text
    assert v["message"] == "Vitajte na stavbe." and v["end_date"] == "2027-06-01" and v["progress_pct"] == 45
    assert [(p["name"], [a["name"] for a in p["activities"]]) for p in v["phases"]] == [
        ("Hrubá stavba", ["Murovanie"]),
        ("Práce", ["Kolaudácia"]),
    ]
    assert [p["caption"] for p in v["photos"]] == ["Základová doska"] and [d["title"] for d in v["documents"]] == ["Stavebné povolenie"]
    change = v["changes"][0]
    assert change["total_net"] == "2500.00" and change["can_respond"]
    w = (await client.get(look)).json()
    assert w["changes"] == [] and w["photos"] and not w["can_sign"]

    img = await client.get(f"{url}/files/{v['photos'][0]['id']}?size=thumb")
    assert img.headers["content-type"] == "image/jpeg" and max(Image.open(io.BytesIO(img.content)).size) == 480
    assert "X-Amz-Signature" in (await client.get(f"{url}/files/{v['documents'][0]['id']}")).json()["url"]
    pdf = await client.get(f"{url}/files/{change['id']}")
    assert "Zateplenie sokla" in text(pdf.content) and "17,00" not in text(pdf.content)
    assert (await client.get(f"{look}/files/{change['id']}")).status_code == 404  # bez práva podpisovať
    assert (await client.get(f"{url}/files/{secret['id']}")).status_code == 404  # id fotky z denníka neotvorí nič

    ok = {"response": "approved", "name": "Eva Investorka", "signature": signature_png()}
    answer = f"{url}/changes/{change['id']}/answer"
    assert (await client.post(f"{look}/changes/{change['id']}/answer", json=ok)).status_code == 404
    assert (await client.post(answer, json={**ok, "signature": None})).status_code == 422
    assert (await client.post(answer, json={"response": "rejected", "name": "Eva"})).status_code == 422
    r = await client.post(answer, json=ok)
    assert r.status_code == 204, r.text
    assert (await client.post(answer, json=ok)).status_code == 409
    c = (await client.get(url)).json()["changes"][0]
    assert c["response"] == "approved" and not c["can_respond"] and c["response_name"] == "Eva Investorka"
    assert inbox(pm, "change_response") == ["Objednávateľ schválil: ZL-01 Zateplenie sokla"]
    h = (await opts(client, pm, "change_order", co["id"]))["history"][0]
    assert h["channel"] == "portal" and h["signed"]
    r = await client.get(f"{API}/change-orders/{co['id']}/pdf", headers=pm.headers)
    assert "Eva Investorka" in text(r.content)

    # Odoslanie odkazu, iba míľniky, odobratie položiek a zrušenie odkazu.
    mail.clear()
    r = await send(client, pm, "portal_link", signer["id"], channel="email", to="eva@investor.sk", token=signer["token"])
    assert r["url"].endswith(f"/share/portal/{signer['token']}") and mail
    r = await client.post(f"{API}/send/portal_link/{signer['id']}", headers=pm.headers,
                          json={"channel": "link", "message": "Odkaz", "token": viewer["token"]})  # fmt: skip
    assert r.status_code == 409
    await opts(client, worker, "portal_link", signer["id"], 403)
    await opts(client, rival, "portal_link", signer["id"], 404)
    o = await call(client, owner, "GET", base)
    await call(client, owner, "PUT", base, {**s, "show_activities": False, "version": o["settings"]["version"]}, expect=204)
    v = (await client.get(url)).json()
    assert [len(p["activities"]) for p in v["phases"]] == [0, 1] and v["phases"][0]["progress_pct"] == 50
    await call(client, rival, "DELETE", f"/portal-items/{o['photos'][0]['id']}", expect=404)
    for i in (o["photos"][0]["id"], o["changes"][0]["item_id"]):
        await call(client, owner, "DELETE", f"/portal-items/{i}", expect=204)
    v = (await client.get(url)).json()
    assert v["photos"] == [] and v["changes"] == []
    r = await client.get(f"{API}/change-orders/{co['id']}/pdf", headers=pm.headers)
    assert "Eva Investorka" in text(r.content)  # podpis ostáva aj po odobratí z portálu
    await call(client, rival, "POST", f"/portal-links/{signer['id']}/revoke", expect=404)
    await call(client, pm, "POST", f"/portal-links/{signer['id']}/revoke", expect=204)
    assert (await client.get(url)).status_code == 410 and (await client.get(f"{API}/public/portals/{'0' * 64}")).status_code == 410
    links = {x["label"]: x for x in (await call(client, owner, "GET", base))["links"]}
    assert not links["Investor"]["active"] and links["Investor"]["access_count"] == 4 and links["Dozor"]["active"]


async def test_portal_versions_rejection_and_isolation(client, s3):
    owner, oid, pid, pm, worker, rival = await setup(client, "pv", 9490003)
    other = (await new_project(client, owner, oid, "PV-2"))["id"]
    base = f"/projects/{pid}/portal"
    doc = await upload_document(client, s3, owner, pid)
    await call(client, owner, "POST", f"/document-versions/{doc['version_id']}/complete")
    did = (await call(client, owner, "GET", base))["more_documents"][0]["id"]
    await call(client, owner, "POST", f"/projects/{other}/portal/documents", {"document_id": did}, expect=404)
    await call(client, owner, "POST", f"{base}/documents", {"document_id": did}, expect=204)
    new = await upload_document(client, s3, owner, pid, content=PDF + b"2", document_id=did)
    await call(client, owner, "POST", f"/document-versions/{new['version_id']}/complete")
    d = (await call(client, owner, "GET", base))["documents"]
    assert [(x["version_no"], x["current_version_no"]) for x in d] == [(1, 2)]  # nová verzia sa sama nezverejní
    await call(client, owner, "POST", f"{base}/documents", {"document_id": did}, expect=204)
    d = (await call(client, owner, "GET", base))["documents"]
    assert [(x["version_no"], x["current_version_no"]) for x in d] == [(2, 2)]
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        c.execute("UPDATE documents.documents SET category = 'invoice' WHERE id = %s", [did])
    await call(client, owner, "POST", f"{base}/documents", {"document_id": did}, expect=422)

    draft = await _co(client, pm, pid, "Návrh", [{"description": "x", "unit": "ks", "quantity": "1", "unit_price": "1"}])
    await call(client, pm, "POST", f"{base}/changes", {"change_id": draft["id"]}, expect=409)
    co = await approved_change(client, pm, owner, pid, "Drahšie okná")
    await call(client, owner, "POST", f"/projects/{other}/portal/changes", {"change_id": co["id"]}, expect=422)
    await call(client, pm, "POST", f"{base}/changes", {"change_id": co["id"]}, expect=204)
    link = await call(client, pm, "POST", f"{base}/links", {"label": "Investor", "can_sign": True}, expect=201)
    url = f"{API}/public/portals/{link['token']}"
    item = (await client.get(url)).json()["changes"][0]["id"]
    r = await client.post(f"{url}/changes/{item}/answer", json={"response": "rejected", "name": "Eva", "note": "Príliš drahé."})
    assert r.status_code == 204, r.text
    o = await call(client, pm, "GET", base)
    assert o["changes"][0]["response"] == "rejected" and o["changes"][0]["response_note"] == "Príliš drahé."
    assert [c["id"] for c in o["more_changes"]] == [co["id"]]  # po zamietnutí sa dá ponúknuť znova
    await call(client, pm, "POST", f"{base}/changes", {"change_id": co["id"]}, expect=204)
    changes = (await client.get(url)).json()["changes"]
    assert len(changes) == 1 and changes[0]["can_respond"]
    # Podpis cez samostatný odkaz platí aj v portáli a druhýkrát sa podpísať nedá.
    r = await send(client, pm, "change_order", co["id"], channel="link")
    ok = {"response": "approved", "name": "Eva", "signature": signature_png()}
    assert (await client.post(f"{API}/public/documents/{r['url'].rsplit('/', 1)[1]}/answer", json=ok)).status_code == 200
    c = (await client.get(url)).json()["changes"][0]
    assert c["response"] == "approved" and not c["can_respond"]
    assert (await client.post(f"{url}/changes/{c['id']}/answer", json=ok)).status_code == 409

    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE anon")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT * FROM portal.links")
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, true)", [f'{{"sub": "{rival.id}", "role": "authenticated"}}'])
        assert c.execute("SELECT (SELECT count(*) FROM portal.items) + (SELECT count(*) FROM portal.settings)").fetchone()[0] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT token_hash FROM portal.links")
