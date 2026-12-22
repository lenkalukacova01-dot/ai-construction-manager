"""Stavebný denník: fotky, export do PDF a zdieľanie odkazom (úložisko emuluje moto)."""
import io

import psycopg
import pytest
from PIL import Image

from .conftest import TEST_DSN, Actor, signature_png, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_diary_tasks import entry
from .test_documents import key_from_url

pytestmark = pytest.mark.asyncio


def jpeg(color=(200, 80, 40), size=(640, 480)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "JPEG")
    return out.getvalue()


async def add_photo(client, s3, actor, entry_id, content, mime="image/jpeg", caption="Výstuž stropu", declared=None,
                    expect=201, complete_expect=200):
    r = await client.post(f"{API}/diary/{entry_id}/photos/uploads", headers=actor.headers, json={
        "file_name": "IMG_0001.jpg", "mime_type": mime, "size_bytes": declared or len(content), "caption": caption})
    assert r.status_code == expect, r.text
    if expect != 201:
        return None
    t = r.json()
    s3.put_object(Bucket="acm-test", Key=key_from_url(t["upload_url"]), Body=content, ContentType=mime)
    r = await client.post(f"{API}/diary-photos/{t['photo_id']}/complete", headers=actor.headers)
    assert r.status_code == complete_expect, r.text
    return r.json() if complete_expect == 200 else t


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)


async def sign(client, actor, e):
    r = await client.post(f"{API}/diary/{e['id']}/sign", headers=actor.headers,
                          json={"version": e["version"], "signature": signature_png()})
    assert r.status_code == 200, r.text
    return r.json()


async def test_photos_pdf_and_sharing(client, s3):
    owner = Actor(unique_email("dm-owner"), "Mária Šťastná")
    org = await register(client, owner, 6100001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "FD-01", client_name="Mesto Žilina", site_address="Hlavná 1, Žilina")
    sm = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])

    e1 = await entry(client, foreman, p["id"], "2026-12-15", weather="frost", temperature_min="-4", temperature_max="1",
                     workers_count=5, inspections="Prevzatie výstuže stropu – bez výhrad")
    e2 = await entry(client, foreman, p["id"], "2026-12-16")

    # Fotka: overí sa veľkosť aj obsah (podvrhnutý súbor sa odmietne a označí ako neúspešný).
    ph = await add_photo(client, s3, foreman, e1["id"], jpeg())
    assert ph["url"] and ph["after_signing"] is False and ph["author_name"]
    await add_photo(client, s3, foreman, e1["id"], b"<html>nie obrazok</html>" + b"x" * 100, complete_expect=422)
    await add_photo(client, s3, foreman, e1["id"], jpeg(), declared=10, complete_expect=422)
    await add_photo(client, s3, foreman, e1["id"], b"x", mime="image/gif", expect=422)
    await add_photo(client, s3, foreman, e1["id"], b"x", declared=16 * 1024 * 1024, expect=422)
    await add_photo(client, s3, worker, e1["id"], jpeg(), expect=404)
    detail = (await client.get(f"{API}/diary/{e1['id']}", headers=sm.headers)).json()
    assert len(detail["photos"]) == 1

    # Fotku nepodpísaného záznamu možno zmazať; po podpise už nie.
    extra = await add_photo(client, s3, foreman, e2["id"], jpeg((10, 120, 200)))
    assert (await client.delete(f"{API}/diary-photos/{extra['id']}", headers=foreman.headers)).status_code == 204
    e1 = await sign(client, sm, (await client.get(f"{API}/diary/{e1['id']}", headers=sm.headers)).json())
    assert (await client.delete(f"{API}/diary-photos/{ph['id']}", headers=owner.headers)).status_code == 409
    late = await add_photo(client, s3, foreman, e1["id"], jpeg((0, 160, 0)), caption="Doplnená fotka")
    assert late["after_signing"] is True
    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        with pytest.raises(psycopg.Error, match="nemenná"):
            conn.execute("UPDATE diary.photos SET caption = 'x' WHERE id = %s", [ph["id"]])

    # PDF pre interné použitie: obsahuje diakritiku, podpis, fotky aj nepodpísaný návrh.
    r = await client.get(f"{API}/projects/{p['id']}/diary/export.pdf", headers=sm.headers)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    text = pdf_text(r.content)
    for needle in ("Stavebný denník", "FD-01", "Mesto Žilina", "15.12.2026", "Prevzatie výstuže stropu", "Mráz",
                   "NEPODPÍSANÝ NÁVRH", "pridané po podpise"):
        assert needle in text, needle
    r = await client.get(f"{API}/projects/{p['id']}/diary/export.pdf", headers=sm.headers, params={"signed_only": "true"})
    assert "NEPODPÍSANÝ" not in pdf_text(r.content) and "16.12.2026" not in pdf_text(r.content)
    assert (await client.get(f"{API}/projects/{p['id']}/diary/export.pdf", headers=worker.headers)).status_code == 403

    # Zdieľanie: iba s oprávnením, token sa ukáže iba raz a v DB je len jeho odtlačok.
    r = await client.post(f"{API}/projects/{p['id']}/diary/shares", headers=foreman.headers, json={"label": "TDI"})
    assert r.status_code == 403
    r = await client.post(f"{API}/projects/{p['id']}/diary/shares", headers=sm.headers,
                          json={"label": "Technický dozor investora", "valid_days": 14})
    assert r.status_code == 201, r.text
    share = r.json()
    token = share["token"]
    assert len(token) == 64 and share["active"]
    await client.post(f"{API}/projects/{p['id']}/diary/shares", headers=sm.headers, json={"label": "Dlho", "valid_days": 91})
    lst = (await client.get(f"{API}/projects/{p['id']}/diary/shares", headers=sm.headers)).json()
    assert [s["id"] for s in lst] == [share["id"]] and "token" not in lst[0]
    with psycopg.connect(TEST_DSN) as conn:
        stored = conn.execute("SELECT token_hash FROM diary.share_links WHERE id = %s", [share["id"]]).fetchone()[0]
        assert token.encode() not in bytes(stored)
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, true)", [f'{{"sub": "{sm.id}"}}'])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT token_hash FROM diary.share_links")

    # Verejný odkaz bez prihlásenia: iba podpísané záznamy, s označením príjemcu; otvorenie sa počíta.
    r = await client.get(f"{API}/public/diary-shares/{token}/pdf")
    assert r.status_code == 200
    text = pdf_text(r.content)
    assert "Technický dozor investora" in text and "15.12.2026" in text and "16.12.2026" not in text
    assert (await client.get(f"{API}/public/diary-shares/{'0' * 64}/pdf")).status_code == 410
    assert (await client.get(f"{API}/public/diary-shares/abc/pdf")).status_code == 422
    lst = (await client.get(f"{API}/projects/{p['id']}/diary/shares", headers=sm.headers)).json()
    assert lst[0]["access_count"] == 1 and lst[0]["last_accessed_at"]

    # Rola anon nemá priamy prístup k tabuľkám denníka.
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE anon")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM diary.entries")

    # Zrušený a expirovaný odkaz prestane fungovať.
    r = await client.post(f"{API}/diary-shares/{share['id']}/revoke", headers=sm.headers)
    assert r.status_code == 200 and r.json()["active"] is False
    assert (await client.get(f"{API}/public/diary-shares/{token}/pdf")).status_code == 410
    r = await client.post(f"{API}/projects/{p['id']}/diary/shares", headers=owner.headers, json={"label": "Banka", "valid_days": 1})
    t2 = r.json()
    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        conn.execute("UPDATE diary.share_links SET expires_at = now() - interval '1 minute' WHERE id = %s", [t2["id"]])
    assert (await client.get(f"{API}/public/diary-shares/{t2['token']}/pdf")).status_code == 410

    # Iná firma nemôže zdieľať ani rušiť.
    rival = Actor(unique_email("dm-rival"))
    await register(client, rival, 6100002)
    assert (await client.post(f"{API}/diary-shares/{t2['id']}/revoke", headers=rival.headers)).status_code == 404
    assert (await client.post(f"{API}/projects/{p['id']}/diary/shares", headers=rival.headers,
                              json={"label": "cudzí"})).status_code == 404
