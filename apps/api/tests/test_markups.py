"""Etapa 20: značenie vo výkresoch – strany ako obrázok, značky a oprávnenia, fotka pri značke, nedostatok/úloha zo značky,
prenos do novej revízie, zdieľanie odkazom (aj pre sociálne siete), e-mailom na adresy aj kolegom, zrušenie a limity."""
import io

import psycopg
import pytest
from PIL import Image

from app import mailer
from app.config import get_settings
from app.routers.notifications import run_notifications

from . import pdf_samples as ps
from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_documents import key_from_url, upload

pytestmark = pytest.mark.asyncio
PAGES = [["Pôdorys 1.NP", "Os A–D"], ["Pôdorys 2.NP"], ["Rez A-A"]]


def png(w=400, h=300) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (240, 240, 240)).save(buf, format="PNG")
    return buf.getvalue()


async def drawing(client, s3, actor, pid, content, document_id=None, mime="application/pdf"):
    t = await upload(client, s3, actor, pid, content=content, document_id=document_id, title="Pôdorysy", mime=mime)
    r = await client.post(f"{API}/document-versions/{t['version_id']}/complete", headers=actor.headers)
    assert r.status_code == 200, r.text
    return t["document_id"], t["version_id"]


async def mark(client, actor, vid, expect=201, **body):
    r = await client.post(f"{API}/document-versions/{vid}/markups", headers=actor.headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


async def setup(client, s3, seed, prefix):
    owner = Actor(unique_email(f"{prefix}-owner"))
    org = await register(client, owner, seed)
    oid = org["id"]
    p = await new_project(client, owner, oid, f"{prefix.upper()}-1")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    doc_id, vid = await drawing(client, s3, pm, p["id"], ps.make_pdf(PAGES))
    return owner, oid, p, pm, foreman, doc_id, vid


async def test_pages_markups_and_permissions(client, s3):
    owner, oid, p, pm, foreman, doc_id, vid = await setup(client, s3, 8900301, "mk")
    outsider = Actor(unique_email("mk-out"))
    await register(client, outsider, 8900302, "Iná firma s.r.o.")

    r = await client.get(f"{API}/document-versions/{vid}/pages", headers=foreman.headers)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["page_count"] == 3 and info["title"] == "Pôdorysy" and info["can_manage"] is False and info["can_share"] is False
    assert (await client.get(f"{API}/document-versions/{vid}/pages", headers=pm.headers)).json()["can_share"] is True
    r = await client.get(f"{API}/document-versions/{vid}/pages/2", headers=foreman.headers)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    img = Image.open(io.BytesIO(r.content))
    assert max(img.size) <= 2400 and max(img.size) > 1000
    assert (await client.get(f"{API}/document-versions/{vid}/pages/4", headers=foreman.headers)).status_code == 404
    assert (await client.get(f"{API}/document-versions/{vid}/pages", headers=outsider.headers)).status_code == 404
    assert (await client.get(f"{API}/document-versions/{vid}/markups", headers=outsider.headers)).status_code == 404

    # majster na stavbe smie značiť (stačí čítanie výkresu)
    a = await mark(client, foreman, vid, page=1, kind="arrow", geometry={"x1": 0.1, "y1": 0.2, "x2": 0.4, "y2": 0.5, "evil": 1})
    assert a["geometry"] == {"x1": 0.1, "y1": 0.2, "x2": 0.4, "y2": 0.5} and a["can_edit"] is True and a["created_by_name"]
    c = await mark(client, foreman, vid, page=2, kind="cloud", geometry={"x1": 0.5, "y1": 0.5, "x2": 0.7, "y2": 0.6},
                   color="#2563eb", text="Chýba prestup pre VZT")
    t = await mark(client, pm, vid, page=1, kind="text", geometry={"x": 0.3, "y": 0.3, "size": 14}, text="  Overiť kótu  ")
    assert t["text"] == "Overiť kótu"
    f = await mark(client, pm, vid, page=3, kind="freehand", geometry={"points": [[0.1, 0.1], [0.2, 0.15], [0.3, 0.1]]})
    assert len(f["geometry"]["points"]) == 3
    await mark(client, pm, vid, page=1, kind="pin", geometry={"x": 0.9, "y": 0.9})

    # validácia: súradnice 0–1, nulová plocha, text bez textu, neplatná farba a druh
    await mark(client, pm, vid, 422, kind="rect", geometry={"x1": 0.1, "y1": 0.1, "x2": 1.4, "y2": 0.5})
    await mark(client, pm, vid, 422, kind="rect", geometry={"x1": 0.1, "y1": 0.1, "x2": 0.1, "y2": 0.5})
    await mark(client, pm, vid, 422, kind="text", geometry={"x": 0.1, "y": 0.1}, text="  ")
    await mark(client, pm, vid, 422, kind="arrow", geometry={"x1": True, "y1": 0, "x2": 0.2, "y2": 0.2})
    await mark(client, pm, vid, 422, kind="arrow", geometry={"x1": 0, "y1": 0, "x2": 0.2, "y2": 0.2}, color="red")
    await mark(client, pm, vid, 422, kind="circle", geometry={"x": 0.1, "y": 0.1})
    await mark(client, pm, vid, 422, kind="freehand", geometry={"points": [[0.1, 0.1]]})
    await mark(client, outsider, vid, 404, kind="pin", geometry={"x": 0.5, "y": 0.5})

    lst = (await client.get(f"{API}/document-versions/{vid}/markups", headers=foreman.headers)).json()
    assert [m["page"] for m in lst] == [1, 1, 1, 2, 3]
    mine = {m["id"]: m["can_edit"] for m in lst}
    assert mine[a["id"]] is True and mine[t["id"]] is False                 # cudziu značku majster neupraví

    # úprava: autor áno, cudzí bez práva zápisu nie, správca dokumentácie áno; súbežná zmena → 409
    r = await client.patch(f"{API}/markups/{t['id']}", headers=foreman.headers, json={"status": "resolved", "version": t["version"]})
    assert r.status_code == 403
    r = await client.patch(f"{API}/markups/{a['id']}", headers=foreman.headers,
                           json={"geometry": {"x1": 0.2, "y1": 0.2, "x2": 0.5, "y2": 0.6}, "version": a["version"]})
    assert r.status_code == 200 and r.json()["geometry"]["x1"] == 0.2
    r = await client.patch(f"{API}/markups/{a['id']}", headers=foreman.headers, json={"color": "#16a34a", "version": a["version"]})
    assert r.status_code == 409
    r = await client.patch(f"{API}/markups/{c['id']}", headers=pm.headers, json={"status": "resolved", "version": c["version"]})
    assert r.status_code == 200 and r.json()["status"] == "resolved"
    r = await client.patch(f"{API}/markups/{t['id']}", headers=pm.headers, json={"text": "", "version": t["version"]})
    assert r.status_code == 422
    r = await client.patch(f"{API}/markups/{a['id']}", headers=foreman.headers, json={"geometry": {"x1": 2}, "version": 2})
    assert r.status_code == 422

    # mazanie: cudzí bez práva nie, autor áno
    assert (await client.delete(f"{API}/markups/{t['id']}", headers=foreman.headers)).status_code == 403
    assert (await client.delete(f"{API}/markups/{f['id']}", headers=pm.headers)).status_code == 204
    assert (await client.delete(f"{API}/markups/{f['id']}", headers=pm.headers)).status_code == 404

    # databáza: značku nemožno presunúť do iného výkresu ani na inú stranu; audit sa zapisuje
    with psycopg.connect(TEST_DSN) as conn:
        with pytest.raises(psycopg.ProgrammingError, match="Značku nemožno|Neplatné umiestnenie"):
            conn.execute("UPDATE documents.markups SET page = 3 WHERE id = %s", [a["id"]])
        conn.rollback()
        with pytest.raises(psycopg.ProgrammingError, match="Značku nemožno|Neplatné umiestnenie"):
            conn.execute("UPDATE documents.markups SET photo_key = 'org/x/evil.png', photo_mime = 'image/png', photo_size = 5,"
                         " photo_status = 'ready' WHERE id = %s", [a["id"]])
        conn.rollback()
        n = conn.execute("SELECT count(*) FROM core.audit_logs WHERE table_name = 'markups' AND record_id = %s", [a["id"]]).fetchone()[0]
        assert n >= 2

    # obrázok ako výkres: jedna strana
    _, ivid = await drawing(client, s3, pm, p["id"], png(), mime="image/png")
    assert (await client.get(f"{API}/document-versions/{ivid}/pages", headers=pm.headers)).json()["page_count"] == 1
    assert (await client.get(f"{API}/document-versions/{ivid}/pages/2", headers=pm.headers)).status_code == 404


async def test_photo_issue_task_and_carry(client, s3):
    owner, oid, p, pm, foreman, doc_id, vid = await setup(client, s3, 8900311, "mkc")
    pin = await mark(client, foreman, vid, page=2, kind="pin", geometry={"x": 0.4, "y": 0.4}, text="Prasklina v stene")
    old = await mark(client, foreman, vid, page=3, kind="rect", geometry={"x1": 0.1, "y1": 0.1, "x2": 0.3, "y2": 0.3})
    done = await mark(client, pm, vid, page=1, kind="arrow", geometry={"x1": 0.1, "y1": 0.1, "x2": 0.3, "y2": 0.3})
    r = await client.patch(f"{API}/markups/{done['id']}", headers=pm.headers, json={"status": "resolved", "version": done["version"]})
    assert r.status_code == 200

    # fotka pri značke: overí sa veľkosť aj obsah súboru
    photo = png(64, 48)
    r = await client.post(f"{API}/markups/{pin['id']}/photo", headers=pm.headers, json={"mime_type": "image/png", "size_bytes": 10})
    assert r.status_code == 201
    s3.put_object(Bucket="acm-test", Key=key_from_url(r.json()["upload_url"]), Body=b"not an image", ContentType="image/png")
    r = await client.post(f"{API}/markups/{pin['id']}/photo/complete", headers=pm.headers)
    assert r.status_code == 422
    r = await client.post(f"{API}/markups/{pin['id']}/photo", headers=foreman.headers,
                          json={"mime_type": "image/png", "size_bytes": len(photo)})
    assert r.status_code == 201
    key = key_from_url(r.json()["upload_url"])
    assert f"/projects/{p['id']}/markups/{pin['id']}/" in key
    s3.put_object(Bucket="acm-test", Key=key, Body=photo, ContentType="image/png")
    r = await client.post(f"{API}/markups/{pin['id']}/photo/complete", headers=foreman.headers)
    assert r.status_code == 200 and r.json()["photo_url"]
    assert (await client.post(f"{API}/markups/{pin['id']}/photo/complete", headers=foreman.headers)).status_code == 409
    r = await client.post(f"{API}/markups/{pin['id']}/photo", headers=foreman.headers, json={"mime_type": "image/gif", "size_bytes": 5})
    assert r.status_code == 422

    # nedostatok a úloha zo značky (vznikajú s oprávneniami používateľa, odkazujú na miesto vo výkrese)
    r = await client.post(f"{API}/markups/{pin['id']}/issue", headers=pm.headers, json={"title": "Prasklina v stene 2.NP",
                                                                                          "severity": "high"})
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["issue_id"] and m["issue_status"]
    with psycopg.connect(TEST_DSN) as conn:
        loc, desc = conn.execute("SELECT location, description FROM quality.issues WHERE id = %s", [m["issue_id"]]).fetchone()
    assert "Pôdorysy" in loc and "strana 2" in loc and desc == "Prasklina v stene"
    assert (await client.post(f"{API}/markups/{pin['id']}/issue", headers=pm.headers, json={"title": "Znova"})).status_code == 409
    r = await client.post(f"{API}/markups/{old['id']}/task", headers=pm.headers, json={"title": "Doplniť detail kotvenia",
                                                                                         "priority": "high"})
    assert r.status_code == 201, r.text
    assert r.json()["task_id"] and r.json()["task_status"]

    # nová revízia výkresu má iba 2 strany: otvorené značky sa prenesú, značka zo strany 3 sa preskočí, vyriešené ostanú
    _, v2 = await drawing(client, s3, pm, p["id"], ps.make_pdf(PAGES[:2]), document_id=doc_id)
    r = await client.post(f"{API}/document-versions/{v2}/markups/carry", headers=foreman.headers, json={"from_version_id": vid})
    assert r.status_code == 200, r.text
    assert r.json() == {"copied": 1, "skipped": 1, "from_version_no": 1}
    again = await client.post(f"{API}/document-versions/{v2}/markups/carry", headers=foreman.headers,
                              json={"from_version_id": vid, "include_resolved": True})
    assert again.json()["copied"] == 1                                       # už prenesené sa neopakujú
    new = (await client.get(f"{API}/document-versions/{v2}/markups", headers=foreman.headers)).json()
    assert {x["carried_from"] for x in new} == {pin["id"], done["id"]}
    carried = next(x for x in new if x["carried_from"] == pin["id"])
    assert carried["text"] == "Prasklina v stene" and carried["photo_url"] is None and carried["issue_id"] is None
    assert carried["can_edit"] is True                                       # kto preniesol, je autor kópie
    other = await new_project(client, owner, oid, "MKC-2")
    _, ov = await drawing(client, s3, owner, other["id"], ps.make_pdf(PAGES))
    r = await client.post(f"{API}/document-versions/{v2}/markups/carry", headers=owner.headers, json={"from_version_id": ov})
    assert r.status_code == 422
    r = await client.post(f"{API}/document-versions/{v2}/markups/carry", headers=owner.headers, json={"from_version_id": v2})
    assert r.status_code == 422


async def test_sharing_links_emails_and_limits(client, s3, monkeypatch):
    owner, oid, p, pm, foreman, doc_id, vid = await setup(client, s3, 8900321, "mks")
    other_site = await invite_and_join(client, owner, oid, "site_manager")       # nie je pridelený na stavbu
    outsider = Actor(unique_email("mks-out"))
    out_org = await register(client, outsider, 8900322, "Cudzia s.r.o.")
    await mark(client, foreman, vid, page=1, kind="cloud", geometry={"x1": 0.1, "y1": 0.1, "x2": 0.3, "y2": 0.3}, text="Strana 1")
    await mark(client, foreman, vid, page=2, kind="pin", geometry={"x": 0.5, "y": 0.5}, text="Strana 2")

    body = {"label": "Pre statika", "valid_days": 7, "message": "Prosím pozrite mrak v osi B.",
            "emails": [" Statik@Example.SK ", "statik@example.sk", "projektant@example.sk"],
            "user_ids": [str(foreman.id), str(other_site.id), str(outsider.id)]}
    r = await client.post(f"{API}/document-versions/{vid}/markup-shares", headers=foreman.headers, json=body)
    assert r.status_code == 403                                                 # majster zdieľať mimo firmy nesmie
    r = await client.post(f"{API}/document-versions/{vid}/markup-shares", headers=pm.headers, json=body)
    assert r.status_code == 201, r.text
    s = r.json()
    assert len(s["token"]) == 64 and s["path"] == f"/share/markup/{s['token']}" and s["active"] is True
    assert s["recipients"] == ["statik@example.sk", "projektant@example.sk"] or sorted(s["recipients"]) == [
        "projektant@example.sk", "statik@example.sk"]
    assert s["emailed"] == 3 and s["skipped"] == 2                               # 2 adresy + majster; cudzí a nepridelený nie
    with psycopg.connect(TEST_DSN) as conn:
        rows = conn.execute("SELECT user_id::text, to_email, link_path, body FROM core.email_outbox WHERE organization_id = %s"
                            " AND kind = 'markup_share' ORDER BY to_email NULLS LAST", [oid]).fetchall()
        stored = conn.execute("SELECT token_hash FROM documents.markup_shares WHERE id = %s", [s["id"]]).fetchone()[0]
    assert len(rows) == 3
    ext = [x for x in rows if x[1]]
    assert {x[1] for x in ext} == {"statik@example.sk", "projektant@example.sk"}
    assert all(x[2] == s["path"] and "mrak v osi B" in x[3] for x in ext)
    internal = [x for x in rows if x[0]]
    assert internal[0][0] == str(foreman.id) and internal[0][2].startswith(f"/projects/{p['id']}/documents/{doc_id}/markup?version=")
    assert s["token"].encode() not in bytes(stored)                              # v DB iba odtlačok tokenu

    # validácia a limity
    bad = {**body, "emails": ["nie-je-email"], "user_ids": []}
    assert (await client.post(f"{API}/document-versions/{vid}/markup-shares", headers=pm.headers, json=bad)).status_code == 422
    many = {**body, "emails": [f"a{i}@example.sk" for i in range(21)], "user_ids": []}
    assert (await client.post(f"{API}/document-versions/{vid}/markup-shares", headers=pm.headers, json=many)).status_code == 422
    assert (await client.post(f"{API}/document-versions/{vid}/markup-shares", headers=pm.headers,
                              json={**body, "valid_days": 31})).status_code == 422

    # verejný odkaz: bez prihlásenia, bez úložiskových kľúčov, počíta prístupy
    r = await client.get(f"{API}/public/markup-shares/{s['token']}")
    assert r.status_code == 200, r.text
    pub = r.json()
    assert "storage_key" not in pub and pub["page_count"] == 3 and pub["document"] == "Pôdorysy"
    assert pub["project"]["number"] == "MKS-1" and pub["shared_by"] and len(pub["markups"]) == 2
    assert all("photo_key" not in m for m in pub["markups"])
    r = await client.get(f"{API}/public/markup-shares/{s['token']}/pages/2")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.headers["x-robots-tag"] == "noindex"
    assert (await client.get(f"{API}/public/markup-shares/{'0' * 64}")).status_code == 404
    assert (await client.get(f"{API}/public/markup-shares/abc")).status_code == 422

    # odkaz iba na jednu stranu
    r = await client.post(f"{API}/document-versions/{vid}/markup-shares", headers=pm.headers,
                          json={"label": "Iba 2. strana", "page": 2})
    one = r.json()
    pub1 = (await client.get(f"{API}/public/markup-shares/{one['token']}")).json()
    assert [m["text"] for m in pub1["markups"]] == ["Strana 2"]
    assert (await client.get(f"{API}/public/markup-shares/{one['token']}/pages/1")).status_code == 404

    # zoznam odkazov a zrušenie
    lst = (await client.get(f"{API}/documents/{doc_id}/markup-shares", headers=foreman.headers)).json()
    assert {x["id"] for x in lst} == {s["id"], one["id"]} and next(x for x in lst if x["id"] == s["id"])["access_count"] == 2
    assert all("token" not in x for x in lst)
    assert (await client.get(f"{API}/documents/{doc_id}/markup-shares", headers=outsider.headers)).status_code == 404
    assert (await client.post(f"{API}/markup-shares/{s['id']}/revoke", headers=foreman.headers)).status_code == 403
    assert (await client.post(f"{API}/markup-shares/{s['id']}/revoke", headers=outsider.headers)).status_code == 404
    r = await client.post(f"{API}/markup-shares/{s['id']}/revoke", headers=owner.headers)
    assert r.status_code == 200 and r.json()["active"] is False and r.json()["revoked_at"]
    assert (await client.get(f"{API}/public/markup-shares/{s['token']}")).status_code == 404
    with psycopg.connect(TEST_DSN) as conn:                                      # vypršaný odkaz
        conn.execute("UPDATE documents.markup_shares SET expires_at = now() - interval '1 minute' WHERE id = %s", [one["id"]])
    assert (await client.get(f"{API}/public/markup-shares/{one['token']}/pages/2")).status_code == 404

    # priamy zápis do tabuľky zdieľaní nie je povolený
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE documents.markup_shares SET revoked_at = NULL")

    # denný limit 100 e-mailov mimo aplikácie na firmu
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("INSERT INTO core.email_outbox (organization_id, to_email, kind, subject, body, dedup_key, status)"
                     " SELECT %s, 'x' || g || '@example.sk', 'markup_share', 's', 'b', 'lim:' || g, 'sent' FROM generate_series(1, 97) g",
                     [oid])
    r = await client.post(f"{API}/document-versions/{vid}/markup-shares", headers=pm.headers,
                          json={"label": "Limit", "emails": ["l1@example.sk", "l2@example.sk"]})
    assert r.status_code == 429, r.text
    assert out_org["id"] != oid

    # odoslanie: adresát mimo aplikácie dostane odkaz na výkres bez pokynov k nastaveniam aplikácie
    st = get_settings()
    monkeypatch.setattr(st, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(st, "smtp_from", "Stavby <noreply@example.test>")
    sent = []
    monkeypatch.setattr(mailer, "_send_batch", lambda messages: sent.extend(messages) or [None] * len(messages))
    with psycopg.connect(TEST_DSN) as conn:          # fronta je spoločná: správy iných testov by zaplnili dávku 100 e-mailov
        conn.execute("UPDATE core.email_outbox SET status = 'skipped' WHERE status = 'pending' AND organization_id <> %s", [oid])
    await run_notifications()
    ext_msg = next(m for m in sent if m["To"] == "statik@example.sk")
    txt = ext_msg.get_content()
    assert f"Otvoriť výkres: http://localhost:3000/share/markup/{s['token']}" in txt and "Moje upozornenia" not in txt
    int_msg = next(m for m in sent if foreman.email in m["To"] and "Pôdorysy" in m["Subject"])
    assert "Otvoriť v aplikácii" in int_msg.get_content() and "Moje upozornenia" in int_msg.get_content()


async def test_export_with_marks(client, s3):
    from pypdf import PdfReader

    owner, oid, p, pm, foreman, doc_id, vid = await setup(client, s3, 9731011, "mkx")
    outsider = Actor(unique_email("mkx-out"))
    await register(client, outsider, 9731012, "Iná firma s.r.o.")
    await mark(client, foreman, vid, page=1, kind="arrow", geometry={"x1": 0.1, "y1": 0.2, "x2": 0.4, "y2": 0.5})
    await mark(client, foreman, vid, page=1, kind="text", geometry={"x": 0.2, "y": 0.6}, text="Overiť kótu")
    await mark(client, pm, vid, page=1, kind="rect", geometry={"x1": 0.5, "y1": 0.5, "x2": 0.8, "y2": 0.8})
    await mark(client, pm, vid, page=2, kind="cloud", geometry={"x1": 0.5, "y1": 0.5, "x2": 0.7, "y2": 0.6})
    pin = await mark(client, pm, vid, page=2, kind="pin", geometry={"x": 0.4, "y": 0.4}, text="Prasklina v stene")
    await mark(client, pm, vid, page=3, kind="freehand", geometry={"points": [[0.1, 0.1], [0.2, 0.3], [0.3, 0.1]]})
    r = await client.patch(f"{API}/markups/{pin['id']}", headers=pm.headers, json={"status": "resolved", "version": pin["version"]})
    assert r.status_code == 200
    url = f"{API}/document-versions/{vid}/export"

    # celý výkres: tri strany a zoznam značiek; pôvodný text výkresu ostáva textom (vektorové PDF)
    r = await client.get(url, headers=foreman.headers)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert "P%C3%B4dorysy%20v1.pdf" in r.headers["content-disposition"]
    text = [x.extract_text() for x in PdfReader(io.BytesIO(r.content)).pages]
    assert len(text) == 4 and "1.NP" in text[0] and "Overiť kótu" in text[0]
    assert "Zoznam značiek" in text[3] and "Prasklina v stene" in text[3] and "vyriešená" in text[3]

    # jedna strana bez vyriešených značiek
    r = await client.get(url, headers=foreman.headers, params={"page": 2, "resolved": "false"})
    text = [x.extract_text() for x in PdfReader(io.BytesIO(r.content)).pages]
    assert len(text) == 2 and "2.NP" in text[0] and "Prasklina" not in text[1]
    assert "strana%202" in r.headers["content-disposition"]

    plain = Image.open(io.BytesIO((await client.get(f"{API}/document-versions/{vid}/pages/1", headers=pm.headers)).content))
    for fmt, kind in (("jpg", "JPEG"), ("png", "PNG")):
        r = await client.get(url, headers=pm.headers, params={"format": fmt, "page": 1})
        img = Image.open(io.BytesIO(r.content))
        assert r.status_code == 200 and img.format == kind
        assert img.height / img.width > plain.height / plain.width           # pod výkresom je zoznam značiek
        h = img.width * plain.height / plain.width
        red = img.convert("RGB").getpixel((round(img.width * 0.65), round(h * 0.5)))    # horná hrana obdĺžnika
        assert red[0] > 180 and red[1] < 90

    r = await client.get(url, headers=pm.headers, params={"format": "original"})
    assert r.content.startswith(b"%PDF") and len(PdfReader(io.BytesIO(r.content)).pages) == 3
    assert (await client.get(url, headers=pm.headers, params={"page": 9})).status_code == 404
    assert (await client.get(url, headers=pm.headers, params={"format": "dwg"})).status_code == 422
    assert (await client.get(url, headers=outsider.headers)).status_code == 404

    # výkres, ktorý je obrázok, a strana bez značiek
    _, ivid = await drawing(client, s3, pm, p["id"], png(), mime="image/png")
    for fmt in ("pdf", "jpg", "png"):
        r = await client.get(f"{API}/document-versions/{ivid}/export", headers=pm.headers, params={"format": fmt})
        assert r.status_code == 200, r.text

    # verejný odkaz na jednu stranu dá iba túto stranu, po zrušení nič
    r = await client.post(f"{API}/document-versions/{vid}/markup-shares", headers=pm.headers,
                          json={"label": "Statik", "valid_days": 7, "page": 2, "emails": [], "user_ids": []})
    assert r.status_code == 201, r.text
    share = r.json()
    pub = f"{API}/public/markup-shares/{share['token']}/export"
    text = [x.extract_text() for x in PdfReader(io.BytesIO((await client.get(pub)).content)).pages]
    assert len(text) == 2 and "2.NP" in text[0]
    assert (await client.get(pub, params={"page": 1})).status_code == 404
    assert (await client.get(pub, params={"format": "original"})).status_code == 422
    assert (await client.post(f"{API}/markup-shares/{share['id']}/revoke", headers=pm.headers)).status_code == 200
    assert (await client.get(pub)).status_code == 404


async def test_export_rotated_cropped_and_fallback(monkeypatch):
    """Značka ostane na tom istom mieste aj na otočenej a orezanej strane; neupraviteľné PDF sa vloží ako obrázok."""
    from pypdf import PdfReader, PdfWriter

    from app import markup_export as mx

    m = [{"page": 1, "kind": "rect", "geometry": {"x1": 0.2, "y1": 0.3, "x2": 0.6, "y2": 0.7}, "color": "#dc2626",
          "text": None, "status": "open"}]

    def red_box(data: bytes):
        img = mx._raster(data, 1, 1000)
        px = img.load()
        pts = [(x, y) for x in range(0, img.width, 2) for y in range(0, img.height, 2) if px[x, y][0] > 200 and px[x, y][1] < 60]
        return (min(p[0] for p in pts) / img.width, min(p[1] for p in pts) / img.height,
                max(p[0] for p in pts) / img.width, max(p[1] for p in pts) / img.height)

    for rotation in (0, 90, 180, 270):
        w = PdfWriter()
        w.append(io.BytesIO(ps.make_pdf([["Rez"]])))
        page = w.pages[0]
        page.cropbox.lower_left = (50, 30)
        page.cropbox.upper_right = (500, 700)
        page.rotate(rotation)
        buf = io.BytesIO()
        w.write(buf)
        out = mx.export(buf.getvalue(), False, 1, m, "pdf", None, True, "Rez")
        assert red_box(out) == pytest.approx((0.2, 0.3, 0.6, 0.7), abs=0.02), rotation

    def broken(*_):
        raise ValueError("neplatná štruktúra")

    monkeypatch.setattr(mx, "_vector", broken)
    out = mx.export(ps.make_pdf([["Rez"]]), False, 1, m, "pdf", None, True, "Rez")
    assert len(PdfReader(io.BytesIO(out)).pages) == 2 and red_box(out) == pytest.approx((0.2, 0.3, 0.6, 0.7), abs=0.02)
