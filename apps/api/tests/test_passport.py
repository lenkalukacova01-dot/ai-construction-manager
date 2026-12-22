# ruff: noqa: E501 – prehľadnosť testovacích krokov
"""QR pas budovy: zariadenia, revízie, fotky (aj z denníka), štítky a verejný pohľad po naskenovaní bez prihlásenia."""
import io
import re
from datetime import date, timedelta

import psycopg
import pytest
from PIL import Image

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_diary_media import add_photo, jpeg, pdf_text
from .test_diary_tasks import entry
from .test_documents import PDF, key_from_url

pytestmark = pytest.mark.asyncio
TODAY = date.today()


async def call(client, actor, method, path, body=None, expect=200):
    r = await client.request(method, API + path, headers=actor.headers if actor else {}, json=body)
    assert r.status_code == expect, r.text
    return r.json() if r.content and r.headers["content-type"].startswith("application/json") else r


async def setup_building(client, seed, number="QP-1"):
    owner = Actor(unique_email("qp-owner"), "Mária Šťastná")
    org = await register(client, owner, seed)
    p = await new_project(client, owner, org["id"], number, client_name="Tajný klient a.s.", contract_value="987654.32")
    s = await call(client, owner, "PUT", f"/projects/{p['id']}/passport",
                   {"building_name": "Bytový dom Lipa", "address": "Lipová 5, Žilina", "contact_phone": "+421 900 111 222"})
    return owner, org["id"], p["id"], s


async def add_asset(client, actor, pid, expect=201, **body):
    return await call(client, actor, "POST", f"/projects/{pid}/passport/assets",
                      {"kind": "boiler", "name": "Plynový kotol", "location": "Kotolňa 1. PP", **body}, expect)


async def upload(client, s3, actor, asset_id, content, mime="image/jpeg", category="hidden", public=True, complete=200, **extra):
    t = await call(client, actor, "POST", f"/passport-assets/{asset_id}/files",
                   {"file_name": "IMG_1.jpg", "mime_type": mime, "size_bytes": len(content), "category": category, "is_public": public, **extra}, 201)
    s3.put_object(Bucket="acm-test", Key=key_from_url(t["upload_url"]), Body=content, ContentType=mime)
    await call(client, actor, "POST", f"/passport-files/{t['file_id']}/complete", expect=complete)
    return t["file_id"]


def token(code):
    return re.fullmatch(r"http://localhost:3000/pas/([0-9a-f]{24})", code["url"]).group(1)


async def test_scan_shows_only_published_public_data(client, s3):
    owner, _, pid, s = await setup_building(client, 9900001)
    assert s["passport"]["is_published"] is False and s["can_publish"] is True
    await call(client, owner, "POST", f"/projects/{pid}/passport/publish", {"published": True, "version": 1}, 422)    # prázdny pas
    a = await add_asset(client, owner, pid, manufacturer="Viessmann", model="Vitodens 200", serial_number="VT-77",
                        installed_on="2026-06-01", warranty_until="2028-06-01", internal_note="INTERNE: reklamovaný ventil, cena 4200")
    other = await add_asset(client, owner, pid, kind="switchboard", name="Hlavný rozvádzač", location="Chodba")
    exif = Image.Exif()
    exif[0x010F] = "TelefonMajstra"
    buf = io.BytesIO()
    Image.new("RGB", (2400, 1200), (10, 120, 200)).save(buf, "JPEG", exif=exif)
    assert b"TelefonMajstra" in buf.getvalue()
    pub = await upload(client, s3, owner, a["id"], buf.getvalue(), caption="Potrubie pred zakrytím")
    private = await upload(client, s3, owner, a["id"], jpeg(), public=False, caption="iba interne")
    manual = await upload(client, s3, owner, a["id"], PDF, "application/pdf", "manual")
    t, bt, ot = token(a["code"]), token(s["passport"]["code"]), token(other["code"])

    # Nezverejnený, neznámy aj neplatný kód sa navonok nedajú rozlíšiť.
    hidden = await call(client, None, "GET", f"/public/passports/{t}", expect=410)
    assert hidden == await call(client, None, "GET", f"/public/passports/{'0' * 24}", expect=410)
    await call(client, None, "GET", f"/public/passports/{t}/files/{pub}", expect=410)
    await call(client, None, "GET", "/public/passports/zle", expect=422)

    await call(client, owner, "POST", f"/projects/{pid}/passport/publish", {"published": True, "version": 1})
    r = await client.get(f"{API}/public/passports/{t}")
    v = r.json()
    assert v["asset"]["manufacturer"] == "Viessmann" and v["asset"]["warranty_until"] == "2028-06-01"
    assert v["building"]["name"] == "Bytový dom Lipa" and v["company"]["phone"] == "+421 900 111 222" and v["assets"] == []
    assert {f["id"] for f in v["asset"]["files"]} == {pub, manual}
    for secret in ("INTERNE", "Tajný klient", "987654", "iba interne", "Šťastná", pid, "storage_key", "org/", ot, bt):
        assert secret not in r.text, secret

    # Fotka sa vydá zmenšená a bez metadát, PDF cez krátkodobý odkaz, neverejný súbor vôbec.
    img = await client.get(f"{API}/public/passports/{t}/files/{pub}")
    assert img.headers["content-type"] == "image/jpeg" and b"TelefonMajstra" not in img.content
    assert Image.open(io.BytesIO(img.content)).size == (1800, 900)
    small = await client.get(f"{API}/public/passports/{t}/files/{pub}?size=thumb")
    assert Image.open(io.BytesIO(small.content)).size == (480, 240)
    assert "X-Amz-Expires" in (await call(client, None, "GET", f"/public/passports/{t}/files/{manual}"))["url"]
    await call(client, None, "GET", f"/public/passports/{t}/files/{private}", expect=404)
    await call(client, None, "GET", f"/public/passports/{ot}/files/{pub}", expect=404)      # súbor iného zariadenia

    # Kód budovy vypíše všetky zariadenia.
    b = await call(client, None, "GET", f"/public/passports/{bt}")
    assert b["asset"] is None and {x["token"] for x in b["assets"]} == {t, ot}

    # Skenovania sa počítajú, ale nezapĺňajú audit.
    assert (await call(client, owner, "GET", f"/passport-assets/{a['id']}"))["code"]["scan_count"] == 1
    with psycopg.connect(TEST_DSN) as c:
        assert c.execute("SELECT count(*) FROM core.audit_logs WHERE table_name = 'codes' AND action = 'UPDATE'").fetchone()[0] == 0

    # Výmena kódu zneplatní starý štítok, vyradenie zariadenia a skrytie pasu zneplatnia aj nový.
    fresh = token((await call(client, owner, "POST", f"/passport-assets/{a['id']}/code/renew"))["code"])
    await call(client, None, "GET", f"/public/passports/{t}", expect=410)
    await call(client, None, "GET", f"/public/passports/{fresh}")
    await call(client, owner, "PATCH", f"/passport-assets/{other['id']}", {"archived": True, "version": 1})
    await call(client, None, "GET", f"/public/passports/{ot}", expect=410)
    await call(client, owner, "POST", f"/projects/{pid}/passport/publish", {"published": False, "version": 2})
    await call(client, None, "GET", f"/public/passports/{fresh}", expect=410)

    # Neprihlásená rola nevidí žiadnu tabuľku.
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE anon")
        for table in ("passports", "assets", "revisions", "files", "codes"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(f"SELECT 1 FROM passport.{table}")
            c.rollback()
            c.execute("SET ROLE anon")


async def test_revisions_due_and_daily_notice(client):
    owner, oid, pid, _ = await setup_building(client, 9900002)
    soon, later = TODAY + timedelta(days=10), TODAY + timedelta(days=400)
    a = await add_asset(client, owner, pid, first_revision_due=str(soon), warranty_until=str(TODAY + timedelta(days=20)))
    assert a["next_due"] == str(soon)
    path = f"/passport-assets/{a['id']}/revisions"
    await call(client, owner, "POST", path, {"title": "Kontrola", "performed_on": str(TODAY + timedelta(days=2))}, 422)
    await call(client, owner, "POST", path, {"title": "Kontrola", "performed_on": str(TODAY), "next_due": str(TODAY)}, 422)
    d = await call(client, owner, "POST", path, {"title": "Odborná prehliadka", "performed_on": str(TODAY - timedelta(days=400)),
                                                 "next_due": str(TODAY - timedelta(days=35)), "performed_by": "Revízie s.r.o."}, 201)
    assert d["next_due"] == str(TODAY - timedelta(days=35))
    ov = await call(client, owner, "GET", f"/organizations/{oid}/passports")
    assert [(x["kind"], x["overdue"]) for x in ov["due"]] == [("revision", True), ("warranty", False)] and ov["buildings"][0]["assets"] == 1

    def run():
        with psycopg.connect(TEST_DSN, autocommit=True) as c:
            c.execute("SELECT passport.run_daily()")
            return c.execute("SELECT body FROM core.inbox WHERE organization_id = %s AND kind = 'passport_due'", [oid]).fetchall()
    first = run()
    assert len(first) == 1 and "revízia do" in first[0][0] and "záruka končí" in first[0][0]
    assert run() == first                                                               # rovnaký zoznam druhýkrát nie

    # Nová revízia toho istého druhu starý termín nahradí, iný druh sa počíta zvlášť.
    d = await call(client, owner, "POST", path, {"title": "odborná prehliadka ", "performed_on": str(TODAY), "next_due": str(later), "result": "defects"}, 201)
    assert d["next_due"] == str(later)
    d = await call(client, owner, "POST", path, {"title": "Kontrola komína", "performed_on": str(TODAY), "next_due": str(soon)}, 201)
    assert d["next_due"] == str(soon)
    await call(client, owner, "DELETE", f"/passport-revisions/{d['revisions'][0]['id']}", expect=204)


async def test_permissions_isolation_and_diary_photos(client, s3):
    owner, oid, pid, _ = await setup_building(client, 9900003)
    foreman = await invite_and_join(client, owner, oid, "foreman", [pid])
    worker = await invite_and_join(client, owner, oid, "employee", [pid])
    manager = await invite_and_join(client, owner, oid, "site_manager", [pid])
    stranger, _, spid, _ = await setup_building(client, 9900004, "QP-X")
    a = await add_asset(client, foreman, pid)
    foreign = await add_asset(client, stranger, spid)

    await call(client, worker, "GET", f"/projects/{pid}/passport", expect=403)
    await call(client, worker, "GET", f"/passport-assets/{a['id']}", expect=404)
    await add_asset(client, worker, pid, expect=403)
    await call(client, foreman, "POST", f"/projects/{pid}/passport/publish", {"published": True, "version": 1}, 403)
    await call(client, foreman, "POST", f"/passport-assets/{a['id']}/code/renew", expect=403)
    for method, path in (("GET", f"/projects/{pid}/passport"), ("GET", f"/passport-assets/{a['id']}"),
                         ("GET", f"/passport-codes/{token(a['code'])}"), ("POST", f"/projects/{pid}/passport/code/renew")):
        await call(client, stranger, method, path, expect=404)
    assert (await call(client, stranger, "GET", f"/organizations/{oid}/passports", expect=404))["detail"]
    assert (await call(client, foreman, "GET", f"/passport-codes/{token(a['code'])}"))["asset_id"] == a["id"]

    # Fotka z denníka sa prevezme bez opätovného nahratia; cudzia stavba sa vynechá.
    ph = await add_photo(client, s3, foreman, (await entry(client, foreman, pid, str(TODAY)))["id"], jpeg(), caption="Podlahové kúrenie")
    ph2 = await add_photo(client, s3, stranger, (await entry(client, stranger, spid, str(TODAY)))["id"], jpeg())
    assert [x["id"] for x in await call(client, foreman, "GET", f"/passport-assets/{a['id']}/diary-photos?q=podlah")] == [ph["id"]]
    d = await call(client, foreman, "POST", f"/passport-assets/{a['id']}/diary-photos", {"photo_ids": [ph["id"], ph2["id"]], "is_public": True})
    assert [(f["caption"], f["from_diary"]) for f in d["files"]] == [("Podlahové kúrenie", True)]
    assert await call(client, foreman, "GET", f"/passport-assets/{a['id']}/diary-photos") == []
    await call(client, foreman, "POST", f"/passport-assets/{foreign['id']}/diary-photos", {"photo_ids": [ph["id"]]}, 404)
    await call(client, manager, "POST", f"/projects/{pid}/passport/publish", {"published": True, "version": 1})
    url = f"/public/passports/{token(a['code'])}/files/{d['files'][0]['id']}"
    assert (await call(client, None, "GET", url)).content[:3] == b"\xff\xd8\xff"
    f = await call(client, foreman, "PATCH", f"/passport-files/{d['files'][0]['id']}", {"is_public": False, "version": 1})
    assert f["is_public"] is False and f["caption"] == "Podlahové kúrenie"
    await call(client, None, "GET", url, expect=404)
    await call(client, foreman, "DELETE", f"/passport-files/{f['id']}", expect=204)

    # Podvrhnutý obsah a nepovolený typ.
    await upload(client, s3, foreman, a["id"], b"<html>x</html>", complete=422)
    await call(client, foreman, "POST", f"/passport-assets/{a['id']}/files",
               {"file_name": "x.svg", "mime_type": "image/svg+xml", "size_bytes": 5, "category": "photo"}, 422)


async def test_labels_pdf(client):
    owner, _, pid, _ = await setup_building(client, 9900005)
    a = await add_asset(client, owner, pid)
    await add_asset(client, owner, pid, name="Nevybraný rozvádzač")
    r = await call(client, owner, "POST", f"/projects/{pid}/passport/labels/pdf", {"asset_ids": [a["id"]], "building": True})
    text = pdf_text(r.content)
    assert "Plynový kotol" in text and "Kotolňa 1. PP" in text and "Pas budovy" in text and "Nevybraný" not in text
    await call(client, owner, "POST", f"/projects/{pid}/passport/labels/pdf", {}, 422)
