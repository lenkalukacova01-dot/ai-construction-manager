"""Vlastnoručný podpis denníka, pečiatka firmy a podpis na vydanej faktúre (vrátane PDF)."""
import base64
import io
from datetime import date

import psycopg
import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader

from .conftest import TEST_DSN, Actor, signature_png, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_diary_tasks import entry
from .test_finance import add_line, approve_inv, new_invoice

pytestmark = pytest.mark.asyncio
SIG = signature_png()


def stamp_photo() -> bytes:
    """Pečiatka odfotená na sivastom papieri (JPEG bez priehľadnosti)."""
    im = Image.new("RGB", (1200, 800), (214, 212, 208))
    d = ImageDraw.Draw(im)
    d.rectangle([300, 250, 900, 550], outline=(25, 45, 140), width=14)
    d.line([(350, 400), (850, 400)], fill=(25, 45, 140), width=20)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=90)
    return out.getvalue()


def pdf(content: bytes) -> tuple[str, int]:
    pages = PdfReader(io.BytesIO(content)).pages
    return "\n".join(p.extract_text() for p in pages), sum(len(p.images) for p in pages)


async def put_stamp(client, actor, oid, data=None):
    return await client.put(f"{API}/organizations/{oid}/stamp", headers=actor.headers,
                            files={"file": ("peciatka.jpg", data or stamp_photo(), "image/jpeg")})


async def test_diary_handwritten_signature(client):
    owner = Actor(unique_email("sg-owner"), "Ján Vlastník")
    oid = (await register(client, owner, 8941501))["id"]
    p = await new_project(client, owner, oid, "SG-1")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    e = await entry(client, owner, p["id"], str(date.today()))
    url = f"{API}/diary/{e['id']}"

    async def sign(actor, signature=SIG):
        body = {"version": e["version"], **({"signature": signature} if signature is not None else {})}
        return await client.post(url + "/sign", headers=actor.headers, json=body)

    # Bez podpisu, s prázdnym poľom, bodkou alebo iným súborom sa záznam neuzamkne.
    dot = signature_png(strokes=False)
    svg = base64.b64encode(b"<svg><script>alert(1)</script></svg>").decode()
    for bad in (None, "", "nie je base64!", svg, dot, signature_png(strokes=False, background=(255, 255, 255, 255))):
        assert (await sign(owner, bad)).status_code == 422, bad
    assert (await sign(foreman)).status_code == 403
    assert (await client.get(url, headers=owner.headers)).json()["status"] == "draft"

    assert (await sign(owner, "data:image/png;base64," + SIG)).status_code == 200
    d = (await client.get(url, headers=foreman.headers)).json()
    assert d["status"] == "signed" and d["signed_by_name"] == "Ján Vlastník"
    with Image.open(io.BytesIO(base64.b64decode(d["signature"]))) as im:
        assert im.format == "PNG" and im.width < 600 and im.getchannel("A").getextrema() == (0, 255)     # orezané, priehľadné

    # Podpis je v PDF, aj cez verejný zdieľací odkaz.
    r = await client.get(f"{API}/projects/{p['id']}/diary/export.pdf", headers=owner.headers)
    assert pdf(r.content)[1] == 1
    s = await client.post(f"{API}/projects/{p['id']}/diary/shares", headers=owner.headers, json={"label": "TDI", "valid_days": 7})
    assert pdf((await client.get(f"{API}/public/diary-shares/{s.json()['token']}/pdf")).content)[1] == 1

    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        for q in ("UPDATE diary.signatures SET created_at = now()", "DELETE FROM diary.signatures"):
            with pytest.raises(psycopg.Error, match="nemenný"):
                conn.execute(q + " WHERE entry_id = %s", [e["id"]])
        log = conn.execute("SELECT new_values, actor_user_id FROM core.audit_logs WHERE table_name = 'signatures' AND record_id = %s",
                           [e["id"]]).fetchall()
        assert len(log) == 1 and log[0][1] == owner.id and log[0][0]["has_image"] is True and "image" not in log[0][0]


async def test_stamp_settings(client):
    owner = Actor(unique_email("st-owner"))
    oid = (await register(client, owner, 8941502))["id"]
    p = await new_project(client, owner, oid, "ST-1")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    outsider = Actor(unique_email("st-out"))
    await register(client, outsider, 8941503, "Iná s.r.o.")
    url = f"{API}/organizations/{oid}/stamp"

    assert (await put_stamp(client, owner, oid, b"<svg/>" * 20)).status_code == 422
    assert (await put_stamp(client, owner, oid, b"0" * (5 * 1024 * 1024 + 1))).status_code == 413
    for a in (pm, foreman, outsider):
        assert (await put_stamp(client, a, oid)).status_code == 403
    assert (await put_stamp(client, owner, oid)).status_code == 204

    # Papier je priehľadný, okraje orezané. Pečiatku vidí iba správca a vystavovateľ faktúr.
    r = await client.get(url, headers=pm.headers)
    with Image.open(io.BytesIO(r.content)) as im:
        im = im.convert("RGBA")
        assert im.getpixel((im.width // 2, im.height // 4))[3] == 0 and im.getpixel((im.width // 2, im.height // 2))[3] == 255
        assert 1.8 < im.width / im.height < 2.2
    for a in (foreman, outsider):
        assert (await client.get(url, headers=a.headers)).status_code == 404
    assert (await client.delete(url, headers=pm.headers)).status_code == 403
    assert (await client.delete(url, headers=owner.headers)).status_code == 204
    assert (await client.get(url, headers=owner.headers)).status_code == 404


async def test_invoice_marks_and_pdf(client):
    owner = Actor(unique_email("im-owner"), "Ján Vlastník")
    oid = (await register(client, owner, 8941504))["id"]
    p = await new_project(client, owner, oid, "IM-1")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    sm = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    outsider = Actor(unique_email("im-out"))
    await register(client, outsider, 8941505, "Iná s.r.o.")

    inv = await new_invoice(client, pm, p["id"], "issued", partner_name="Žilinský odberateľ, a.s.",
                            partner_address="Hlavná 1, 010 01 Žilina")
    url = f"{API}/invoices/{inv['id']}"

    async def mark(actor, expect, **body):
        r = await client.post(url + "/marks", headers=actor.headers, json=body)
        assert r.status_code == expect, r.text
        return r.json()

    async def get_pdf(actor=pm):
        r = await client.get(url + "/pdf", headers=actor.headers)
        assert r.status_code == 200, r.text
        return pdf(r.content)

    await add_line(client, pm, inv["id"], "3", "0.02")
    await add_line(client, pm, inv["id"], "1250.5", "12.3456", "19")
    await mark(pm, 409, signature=SIG)                       # návrh sa nepodpisuje
    assert "NÁVRH" in (await get_pdf())[0]
    inv = await approve_inv(client, pm, inv["id"])
    assert inv["can_mark"] and not inv["stamp_available"] and inv["marks"] is None

    await mark(pm, 422)                                      # nič nevybraté
    await mark(pm, 422, use_stamp=True)                      # firma nemá pečiatku
    await mark(sm, 403, signature=SIG)
    await mark(outsider, 404, signature=SIG)
    assert (await put_stamp(client, owner, oid)).status_code == 204
    text, images = await get_pdf()
    assert images == 1 and "Pečiatka" not in text            # jediný obrázok je platobný QR kód

    inv = await mark(owner, 201, signature=SIG, use_stamp=True)
    assert inv["marks"]["signature"] and inv["marks"]["stamp"] and inv["marks"]["created_by_name"] == "Ján Vlastník"
    assert inv["status"] == "approved" and inv["number"]
    await mark(pm, 409, signature=SIG)                       # druhýkrát až po odstránení
    text, images = await get_pdf()
    flat = text.replace("\xa0", " ")
    # 1250,5 × 12,3456 = 15 438,17; DPH 19 % = 2 933,25; k tomu 0,06 + 0,01.
    for part in (inv["number"], "Žilinský odberateľ", "Hlavná 1, 010 01 Žilina", "15 438,17", "2 933,25", "K úhrade: 18 371,49 EUR",
                 "Pečiatka a podpis: Ján Vlastník"):
        assert part in flat, (part, flat)
    assert images >= 3                                       # QR kód, podpis a pečiatka

    # Zmena pečiatky ani údajov firmy podpísanú faktúru nezmení.
    org = (await client.get(f"{API}/organizations/{oid}", headers=owner.headers)).json()
    assert (await client.delete(f"{API}/organizations/{oid}/stamp", headers=owner.headers)).status_code == 204
    r = await client.patch(f"{API}/organizations/{oid}", headers=owner.headers, json={"version": org["version"], "city": "Nové Mesto"})
    assert r.status_code == 200, r.text
    text, images = await get_pdf()
    assert images >= 3 and "Nové Mesto" not in text

    # Odstránenie a nový podpis bez pečiatky; audit zachytí obe zmeny bez obrázkov.
    assert (await client.delete(url + "/marks", headers=sm.headers)).status_code == 403
    r = await client.delete(url + "/marks", headers=pm.headers)
    assert r.status_code == 200 and r.json()["marks"] is None
    assert (await client.delete(url + "/marks", headers=pm.headers)).status_code == 404
    inv = await mark(pm, 201, signature=SIG)
    assert inv["marks"]["stamp"] is None
    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        log = conn.execute("SELECT action, coalesce(new_values, old_values) FROM core.audit_logs WHERE table_name = 'invoice_marks'"
                           " AND record_id = %s ORDER BY id", [inv["id"]]).fetchall()
    assert [a for a, _ in log] == ["INSERT", "DELETE", "INSERT"]
    assert all("signature" not in v and "stamp" not in v and v["has_signature"] for _, v in log)

    # Stornovaná faktúra zostane čitateľná, podpis sa už nemení.
    r = await client.post(url + "/cancel", headers=pm.headers, json={"reason": "Chybná suma"})
    assert r.status_code == 200 and r.json()["marks"] and not r.json()["can_mark"]
    assert (await client.delete(url + "/marks", headers=pm.headers)).status_code == 409
    assert "STORNOVANÁ" in (await get_pdf())[0]

    received = await new_invoice(client, owner, p["id"])
    assert (await client.get(f"{API}/invoices/{received['id']}/pdf", headers=owner.headers)).status_code == 409
    assert (await client.get(url + "/pdf", headers=outsider.headers)).status_code == 404


async def test_diary_correction_within_7_days(client):
    owner = Actor(unique_email("dc-owner"), "Ján Vlastník")
    oid = (await register(client, owner, 8941506))["id"]
    p = await new_project(client, owner, oid, "DC-1")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    outsider = Actor(unique_email("dc-out"))
    await register(client, outsider, 8941507, "Iná s.r.o.")
    e = await entry(client, owner, p["id"], str(date.today()), workers_count=5, temperature_min="-1.5", weather="snow")
    url = f"{API}/diary/{e['id']}"

    async def get(actor=owner):
        return (await client.get(url, headers=actor.headers)).json()

    async def correct(actor, expect, **body):
        version = (await get())["version"]
        r = await client.post(url + "/correct", headers=actor.headers,
                              json={"version": version, "reason": "Zlý počet ľudí", "signature": SIG, "workers_count": 8, **body})
        assert r.status_code == expect, r.text
        return r.json()

    def db(query, *params):
        with psycopg.connect(TEST_DSN, autocommit=True) as conn:
            cur = conn.execute(query, params)
            return cur.fetchall() if cur.description else None

    await correct(owner, 409)                                        # návrh sa upravuje priamo
    r = await client.post(url + "/sign", headers=owner.headers, json={"version": e["version"], "signature": SIG})
    assert r.status_code == 200 and r.json()["can_correct"] and r.json()["correctable_until"]
    first = await get()
    assert not (await get(foreman))["can_correct"]

    await correct(foreman, 403)
    await correct(outsider, 404)
    await correct(owner, 422, reason="")
    await correct(owner, 422, signature=signature_png(strokes=False))
    await correct(owner, 422, workers_count=5)                       # bez zmeny
    await correct(owner, 422, work_description=None)
    await correct(owner, 422, temperature_max="-9")
    await correct(owner, 409, version=first["version"] - 1)
    assert (await get()) == first or (await get())["revisions"] == []

    d = await correct(owner, 200, materials="Betón C25/30")
    assert d["status"] == "signed" and d["workers_count"] == 8 and d["materials"] == "Betón C25/30" and d["weather"] == "snow"
    assert d["correctable_until"] == first["correctable_until"]      # lehota sa opravou nepredlžuje
    d = await get(foreman)
    old = d["revisions"][0]
    assert len(d["revisions"]) == 1 and old["content"]["workers_count"] == 5 and old["content"]["materials"] is None
    assert old["signature"] and old["reason"] == "Zlý počet ľudí" and old["signed_at"] == first["signed_at"]

    r = await client.get(f"{API}/projects/{p['id']}/diary/export.pdf", headers=owner.headers)
    assert "Opravené po podpise (Ján Vlastník" in pdf(r.content)[0] and "Zlý počet ľudí" in pdf(r.content)[0]

    # Bežná úprava a zmazanie zostávajú zakázané, história je nemenná, priame SQL používateľa neprejde.
    r = await client.patch(url, headers=owner.headers, json={"version": d["version"], "workers_count": 1})
    assert r.status_code == 409
    assert (await client.delete(url, headers=owner.headers)).status_code == 409
    for q in ("UPDATE diary.revisions SET reason = 'iné' WHERE entry_id = %s", "DELETE FROM diary.revisions WHERE entry_id = %s"):
        with pytest.raises(psycopg.Error, match="nemenná"):
            db(q, e["id"])
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SELECT set_config('request.jwt.claims', %s, true), set_config('app.diary_correct', 'on', true)",
                     [f'{{"sub": "{owner.id}"}}'])
        conn.execute("SET LOCAL ROLE authenticated")
        with pytest.raises(psycopg.Error, match="uzamknutý"):
            conn.execute("UPDATE diary.entries SET workers_count = 99 WHERE id = %s", [e["id"]])
    log = db("SELECT new_values FROM core.audit_logs WHERE table_name = 'revisions' AND record_id = %s", e["id"])
    assert len(log) == 1 and "signature" not in log[0][0]

    # Po 7 dňoch od prvého podpisu sa už opraviť nedá, doplnok áno.
    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        conn.execute("SET session_replication_role = replica")
        conn.execute("UPDATE diary.revisions SET signed_at = signed_at - interval '7 days 1 minute' WHERE entry_id = %s", [e["id"]])
    assert not (await get())["can_correct"]
    assert "7 dní" in (await correct(owner, 409, workers_count=9))["detail"]
    r = await client.post(url + "/addenda", headers=owner.headers, json={"text": "Doplnok po lehote"})
    assert r.status_code == 201
