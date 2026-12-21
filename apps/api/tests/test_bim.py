"""Etapa 23: BIM / IFC model – čítanie IFC (presné množstvá z Qto), oprávnenia, prepojenia s rozpočtom a harmonogramom,
5D výkaz oproti rozpočtu (rozpočet sa nemení), 4D dáta, prenos prepojení do novej verzie podľa GlobalId a RLS priamo v DB."""
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import psycopg
import pytest

from app import bim

from .conftest import TEST_DSN, Actor, unique_email
from .ifc_samples import make_ifc
from .test_budget_controlling import approve, make_budget
from .test_core_flows import API, invite_and_join, new_project, register
from .test_documents import key_from_url
from .test_schedule import act as activity
from .test_schedule import find

FIXED_GUID = "0AbCdEfGhIjKlMnOpQrStU"


def test_parse_exact_quantities_and_rejects():
    r = bim.parse(make_ifc(walls=3, slab_area=40))
    assert r["schema"] == "IFC4" and r["project"] == "Test stavba" and [s["name"] for s in r["storeys"]] == ["1.NP", "2.NP"]
    classes = sorted(e["ifc_class"] for e in r["elements"])
    assert classes == ["IfcColumn", "IfcSlab", "IfcWall", "IfcWall", "IfcWall"]   # otvor (IfcOpeningElement) sa vynechá
    walls = [e for e in r["elements"] if e["ifc_class"] == "IfcWall"]
    assert all(w["length_m"] == 5.0 and w["area_m2"] == 12.5 and w["volume_m3"] == 3.75 for w in walls)
    assert {w["storey"] for w in walls} == {"1.NP", "2.NP"} and walls[0]["type_name"] == "Obvodová stena 300"
    assert walls[0]["material"] == "Tehla Porotherm 30"
    slab = next(e for e in r["elements"] if e["ifc_class"] == "IfcSlab")
    assert slab["area_m2"] == 40.0 and slab["volume_m3"] == 8.0 and slab["material"] == "Betón C25/30"
    col = next(e for e in r["elements"] if e["ifc_class"] == "IfcColumn")
    assert col["length_m"] is None and col["area_m2"] is None and col["volume_m3"] is None   # nič sa nedopočítava
    assert bim.parse(make_ifc(schema="IFC2X3"))["schema"] == "IFC2X3"
    for bad in (b"%PDF-1.7 ...", b"ISO-10303-21;\nHEADER;\nNIECO POKAZENE"):
        with pytest.raises(bim.IfcError):
            bim.parse(bad)


async def ifc_upload(client, s3, actor, pid, content, document_id=None, mime="application/octet-stream", name="model.ifc"):
    r = await client.post(f"{API}/projects/{pid}/documents/uploads", headers=actor.headers, json={
        "document_id": document_id, "title": "BIM model", "category": "drawing", "file_name": name,
        "mime_type": mime, "size_bytes": len(content)})
    assert r.status_code == 201, r.text
    t = r.json()
    s3.put_object(Bucket="acm-test", Key=key_from_url(t["upload_url"]), Body=content, ContentType=mime)
    r = await client.post(f"{API}/document-versions/{t['version_id']}/complete", headers=actor.headers)
    assert r.status_code == 200, r.text
    return t["document_id"], t["version_id"]


async def budget_item(client, actor, budget_id, code, unit, qty):
    r = await client.post(f"{API}/budgets/{budget_id}/items", headers=actor.headers, json={
        "code": code, "name": f"Položka {code}", "unit": unit, "quantity": qty, "unit_cost": "10", "unit_price": "12",
        "cost_type": "material"})
    assert r.status_code == 201, r.text
    return r.json()


async def test_bim_flow_links_5d_4d_carry_and_permissions(client, s3):
    owner = Actor(unique_email("bim-owner"))
    org = await register(client, owner, 8900601)
    oid = org["id"]
    p = await new_project(client, owner, oid, "BIM-1")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    outsider = Actor(unique_email("bim-out"))
    await register(client, outsider, 8900602, "Iná firma s.r.o.")

    doc_id, vid = await ifc_upload(client, s3, pm, p["id"], make_ifc(walls=2, extra_guid=FIXED_GUID))
    # Spracovať smie iba ten, kto zapisuje dokumenty; cudzia firma o verzii nevie.
    assert (await client.post(f"{API}/document-versions/{vid}/bim", headers=foreman.headers)).status_code == 403
    assert (await client.post(f"{API}/document-versions/{vid}/bim", headers=outsider.headers)).status_code == 404
    r = await client.post(f"{API}/document-versions/{vid}/bim", headers=pm.headers)
    assert r.status_code == 201, r.text
    model = r.json()
    mid = model["id"]
    assert model["element_count"] == 4 and model["ifc_schema"] == "IFC4" and model["version_no"] == 1 and model["link_count"] == 0
    assert (await client.post(f"{API}/document-versions/{vid}/bim", headers=pm.headers)).status_code == 409

    # Iný súbor ako IFC sa nespracuje; poškodený IFC vráti zrozumiteľnú chybu.
    _, pdf_vid = await ifc_upload(client, s3, pm, p["id"], b"%PDF-1.4 x", mime="application/pdf", name="vykres.pdf")
    assert (await client.post(f"{API}/document-versions/{pdf_vid}/bim", headers=pm.headers)).status_code == 422
    _, bad_vid = await ifc_upload(client, s3, pm, p["id"], b"ISO-10303-21;\nHEADER;\nZLE", name="zly.ifc")
    r = await client.post(f"{API}/document-versions/{bad_vid}/bim", headers=pm.headers)
    assert r.status_code == 422 and "poškodený" in r.json()["detail"]

    # Prehľad: vidí aj majster (číta dokumenty), cudzí nie.
    r = await client.get(f"{API}/bim-models/{mid}", headers=foreman.headers)
    assert r.status_code == 200, r.text
    s = r.json()
    assert [g["key"] for g in s["by_storey"]] == ["1.NP", "2.NP"] and s["can_manage"] is False
    first = s["by_storey"][0]
    assert first["count"] == 3 and first["area_m2"] == 62.5 and first["volume_m3"] == 13.75   # stena + strop + stĺp
    assert s["without_quantities"] == 1 and s["previous_model_id"] is None
    assert (await client.get(f"{API}/bim-models/{mid}", headers=outsider.headers)).status_code == 404
    assert (await client.get(f"{API}/projects/{p['id']}/bim-models", headers=outsider.headers)).json() == []

    els = (await client.get(f"{API}/bim-models/{mid}/elements", headers=pm.headers, params={"ifc_class": "IfcWall"})).json()
    assert els["total"] == 2
    wall_ids = [e["id"] for e in els["items"]]
    slab = (await client.get(f"{API}/bim-models/{mid}/elements", headers=pm.headers, params={"q": "Strop"})).json()["items"][0]
    col = (await client.get(f"{API}/bim-models/{mid}/elements", headers=pm.headers, params={"ifc_class": "IfcColumn"})).json()["items"][0]
    fixed = (await client.get(f"{API}/bim-models/{mid}/elements", headers=pm.headers, params={"global_ids": FIXED_GUID})).json()
    assert fixed["total"] == 1 and fixed["items"][0]["name"] == "Stena 1"

    # Rozpočet (schválený) a harmonogram.
    b = await make_budget(client, owner, p["id"])
    murivo = await budget_item(client, owner, b["id"], "311", "m3", "8")     # model: 2 × 3,75 = 7,5 → -6,25 %
    strop = await budget_item(client, owner, b["id"], "411", "m2", "50")     # model: 50 → v tolerancii
    stlpy = await budget_item(client, owner, b["id"], "331", "m3", "1")      # stĺp nemá objem → neúplné
    kusy = await budget_item(client, owner, b["id"], "999", "kpl", "1")      # jednotka bez základu
    await approve(client, owner, b["id"])
    before = (await client.get(f"{API}/budgets/{b['id']}", headers=owner.headers)).json()

    link = f"{API}/bim-models/{mid}/links"
    r = await client.post(link, headers=foreman.headers, json={"element_ids": wall_ids, "budget_item_id": murivo["id"]})
    assert r.status_code == 403
    r = await client.post(link, headers=pm.headers, json={"element_ids": wall_ids, "budget_item_id": murivo["id"]})
    assert r.status_code == 200 and r.json() == {"created": 2, "already": 0, "basis": "volume"}
    r = await client.post(link, headers=pm.headers, json={"element_ids": wall_ids, "budget_item_id": murivo["id"]})
    assert r.json()["created"] == 0 and r.json()["already"] == 2
    r = await client.post(link, headers=pm.headers, json={"element_ids": [slab["id"]], "budget_item_id": strop["id"]})
    assert r.json()["basis"] == "area"
    await client.post(link, headers=pm.headers, json={"element_ids": [col["id"]], "budget_item_id": stlpy["id"]})
    r = await client.post(link, headers=pm.headers, json={"element_ids": [col["id"]], "budget_item_id": kusy["id"]})
    assert r.status_code == 422 and "základ" in r.json()["detail"]
    r = await client.post(link, headers=pm.headers, json={"element_ids": [col["id"]], "budget_item_id": kusy["id"], "basis": "count"})
    assert r.status_code == 200 and r.json()["basis"] == "count"
    # obidva ciele naraz alebo prvok z iného modelu nejdú
    assert (await client.post(link, headers=pm.headers, json={"element_ids": [col["id"]]})).status_code == 422

    r = await client.get(f"{API}/bim-models/{mid}/budget-report", headers=pm.headers)
    assert r.status_code == 200, r.text
    rep = r.json()
    rows = {x["code"]: x for x in rep["rows"]}
    assert rows["311"]["model_quantity"] == 7.5 and rows["311"]["difference"] == -0.5 and rows["311"]["difference_pct"] == -6.2
    assert rows["311"]["state"] == "model_less" and rows["311"]["elements"] == 2
    assert rows["411"]["state"] == "ok" and rows["411"]["model_quantity"] == 50.0
    assert rows["331"]["state"] == "incomplete" and rows["331"]["elements_without_quantity"] == 1
    assert rows["999"]["model_quantity"] == 1.0 and rows["999"]["state"] == "ok"
    assert rep["elements_total"] == 4 and rep["elements_linked"] == 4 and "nemenia" in rep["note"]
    # s toleranciou 10 % je aj murivo v poriadku
    rep10 = (await client.get(f"{API}/bim-models/{mid}/budget-report", headers=pm.headers, params={"tolerance_pct": 10})).json()
    assert {x["code"]: x for x in rep10["rows"]}["311"]["state"] == "ok"
    # majster nemá právo čítať rozpočet → 5D nevidí
    assert (await client.get(f"{API}/bim-models/{mid}/budget-report", headers=foreman.headers)).status_code == 403
    after = (await client.get(f"{API}/budgets/{b['id']}", headers=owner.headers)).json()
    assert after["version"] == before["version"] and after["status"] == "approved"   # rozpočet sa nezmenil

    # Harmonogram (4D)
    today = date.today()
    sch = await activity(client, owner, p["id"], "Murivo 1.NP", str(today), str(today + timedelta(days=5)))
    act_id = find(sch, "Murivo 1.NP")["id"]
    r = await client.post(link, headers=pm.headers, json={"element_ids": wall_ids, "activity_id": act_id})
    assert r.status_code == 200 and r.json()["created"] == 2 and r.json()["basis"] is None
    four = (await client.get(f"{API}/bim-models/{mid}/schedule", headers=foreman.headers)).json()
    assert four["activities"][0]["name"] == "Murivo 1.NP" and len(four["activities"][0]["global_ids"]) == 2
    targets = (await client.get(f"{API}/bim-models/{mid}/link-targets", headers=pm.headers, params={"kind": "budget"})).json()
    assert {t["code"] for t in targets} == {"311", "411", "331", "999"} and "schválený" in targets[0]["group"]
    assert next(t for t in targets if t["code"] == "411")["basis"] == "area"

    # Prvky s prepojeniami; filter neprepojených
    e = (await client.get(f"{API}/bim-models/{mid}/elements", headers=pm.headers, params={"global_ids": FIXED_GUID})).json()["items"][0]
    assert {lk["kind"] for lk in e["links"]} == {"budget", "activity"}
    assert (await client.get(f"{API}/bim-models/{mid}/elements", headers=pm.headers, params={"linked": "false"})).json()["total"] == 0

    idx = (await client.get(f"{API}/bim-models/{mid}/element-index", headers=foreman.headers)).json()
    assert len(idx) == 4 and next(x for x in idx if x["g"] == FIXED_GUID) == {
        "g": FIXED_GUID, "s": "1.NP", "c": "IfcWall", "n": "Stena 1", "b": True, "a": True}
    assert (await client.get(f"{API}/bim-models/{mid}/element-index", headers=outsider.headers)).status_code == 404

    # Súbor pre 3D prehliadač: krátkodobá podpísaná adresa
    f = (await client.get(f"{API}/bim-models/{mid}/file", headers=foreman.headers)).json()
    assert f["file_name"] == "model.ifc" and int(parse_qs(urlparse(f["url"]).query)["X-Amz-Expires"][0]) <= 300

    # Nová verzia modelu: 3 steny, prvá má rovnaké GlobalId → prenesú sa jej prepojenia (rozpočet aj činnosť).
    _, vid2 = await ifc_upload(client, s3, pm, p["id"], make_ifc(walls=3, extra_guid=FIXED_GUID), document_id=doc_id)
    m2 = (await client.post(f"{API}/document-versions/{vid2}/bim", headers=pm.headers)).json()
    s2 = (await client.get(f"{API}/bim-models/{m2['id']}", headers=pm.headers)).json()
    assert s2["previous_model_id"] == mid and m2["version_no"] == 2
    assert (await client.post(f"{API}/bim-models/{m2['id']}/carry-links", headers=foreman.headers,
                              json={"from_model_id": mid})).status_code == 403
    r = await client.post(f"{API}/bim-models/{m2['id']}/carry-links", headers=pm.headers, json={"from_model_id": mid})
    assert r.status_code == 200, r.text
    c = r.json()
    total_links = 2 + 1 + 1 + 1 + 2
    assert c["copied"] == 2 and c["missing_elements"] == total_links - 2 and c["already"] == 0
    again = (await client.post(f"{API}/bim-models/{m2['id']}/carry-links", headers=pm.headers, json={"from_model_id": mid})).json()
    assert again["copied"] == 0 and again["already"] == 2

    # Zrušenie prepojenia a odstránenie modelu (súbor ostáva)
    lid = e["links"][0]["id"]
    assert (await client.delete(f"{API}/bim-links/{lid}", headers=foreman.headers)).status_code == 403
    assert (await client.delete(f"{API}/bim-links/{lid}", headers=pm.headers)).status_code == 204
    assert (await client.delete(f"{API}/bim-models/{m2['id']}", headers=foreman.headers)).status_code == 403
    assert (await client.delete(f"{API}/bim-models/{m2['id']}", headers=pm.headers)).status_code == 204
    assert (await client.get(f"{API}/documents/{doc_id}", headers=pm.headers)).json()["current_version_no"] == 2

    # RLS priamo v DB: cudzia firma nevidí nič, prvky nemožno meniť, prepojenie na položku cudzej stavby neprejde.
    p2 = await new_project(client, owner, oid, "BIM-2")
    b2 = await make_budget(client, owner, p2["id"])
    other_item = await budget_item(client, owner, b2["id"], "100", "m3", "1")
    async with await psycopg.AsyncConnection.connect(TEST_DSN, autocommit=True) as db:
        async def as_user(user, sql, args=()):
            async with db.transaction(force_rollback=True):
                await db.execute("SELECT set_config('request.jwt.claims', %s, true)",
                                 [f'{{"sub": "{user.id}", "role": "authenticated"}}'])
                await db.execute("SET LOCAL ROLE authenticated")
                cur = await db.execute(sql, args)
                return await cur.fetchall() if cur.description else cur.rowcount

        assert await as_user(outsider, "SELECT * FROM bim.elements WHERE model_id = %s", [mid]) == []
        assert await as_user(foreman, "SELECT count(*) FROM bim.elements WHERE model_id = %s", [mid]) == [(4,)]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await as_user(pm, "UPDATE bim.elements SET name = 'x' WHERE model_id = %s", [mid])
        with pytest.raises(psycopg.ProgrammingError):   # P0404 – položka z inej stavby
            await as_user(pm, "INSERT INTO bim.element_links (organization_id, project_id, model_id, element_id, budget_item_id, basis,"
                              " created_by) VALUES (%s, %s, %s, %s, %s, 'volume', %s)",
                          [oid, p["id"], mid, col["id"], other_item["id"], pm.id])
        # majster (bez práva zapisovať dokumenty) nevloží prvok ani prepojenie
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await as_user(foreman, "INSERT INTO bim.element_links (organization_id, project_id, model_id, element_id, activity_id,"
                                   " created_by) VALUES (%s, %s, %s, %s, %s, %s)", [oid, p["id"], mid, col["id"], act_id, foreman.id])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            # prvky vkladá iba autor spracovania modelu, nie ani konateľ
            await as_user(owner, "INSERT INTO bim.elements (organization_id, project_id, model_id, global_id, ifc_class)"
                                 " VALUES (%s, %s, %s, '1AbCdEfGhIjKlMnOpQrStU', 'IfcWall')", [oid, p["id"], mid])
