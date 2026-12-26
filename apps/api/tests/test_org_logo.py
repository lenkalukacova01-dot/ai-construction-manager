"""Logo firmy: nahratie iba správcom, prevod na bezpečné PNG, viditeľnosť iba pre členov, logo v PDF reportoch."""
import io
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image

from app import deps
from app.main import app

from .conftest import Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio


def image(fmt: str, size=(2400, 900), color=(200, 30, 30)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, format=fmt)
    return out.getvalue()


async def put_logo(client, actor, oid, data: bytes, name="logo.png", mime="image/png"):
    return await client.put(f"{API}/organizations/{oid}/logo", headers=actor.headers, files={"file": (name, data, mime)})


async def test_org_logo(client):
    owner = Actor(unique_email("logo-owner"))
    oid = (await register(client, owner, 8901401))["id"]
    p = await new_project(client, owner, oid, "LG-1")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    outsider = Actor(unique_email("logo-out"))
    await register(client, outsider, 8901402, "Iná s.r.o.")

    assert (await client.get(f"{API}/organizations/{oid}/logo", headers=owner.headers)).status_code == 404

    # Neplatné súbory sa odmietnu: SVG (môže obsahovať skript), text, GIF, príliš veľký súbor.
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert (await put_logo(client, owner, oid, svg, "logo.svg", "image/svg+xml")).status_code == 422
    assert (await put_logo(client, owner, oid, b"nie je obrazok" * 10)).status_code == 422
    assert (await put_logo(client, owner, oid, image("GIF", (50, 50)), "logo.gif", "image/gif")).status_code == 422
    assert (await put_logo(client, owner, oid, b"\x89PNG" + b"0" * (5 * 1024 * 1024 + 10))).status_code == 413

    # Iba správca firmy smie meniť logo.
    assert (await put_logo(client, foreman, oid, image("PNG"))).status_code == 403
    assert (await put_logo(client, outsider, oid, image("PNG"))).status_code == 403

    # Veľký JPEG sa prevedie na zmenšené PNG.
    r = await put_logo(client, owner, oid, image("JPEG"), "logo.jpg", "image/jpeg")
    assert r.status_code == 200, r.text
    assert r.json()["logo_path"].startswith("db:")
    r = await client.get(f"{API}/organizations/{oid}/logo", headers=foreman.headers)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    with Image.open(io.BytesIO(r.content)) as im:
        assert im.format == "PNG" and im.width <= 800 and im.height <= 300

    # Cudzia firma logo nevidí (RLS).
    assert (await client.get(f"{API}/organizations/{oid}/logo", headers=outsider.headers)).status_code == 404

    # Logo v PDF reporte stavby a v PDF stavebného denníka (aj cez verejný zdieľací odkaz).
    r = await client.get(f"{API}/projects/{p['id']}/report", headers=owner.headers, params={"format": "pdf"})
    assert r.status_code == 200 and b"/Subtype /Image" in r.content
    r = await client.get(f"{API}/projects/{p['id']}/diary/export.pdf", headers=owner.headers)
    assert r.status_code == 200 and b"/Subtype /Image" in r.content
    r = await client.post(f"{API}/projects/{p['id']}/diary/shares", headers=owner.headers, json={"label": "TDI", "valid_days": 7})
    assert r.status_code == 201, r.text
    r = await client.get(f"{API}/public/diary-shares/{r.json()['token']}/pdf")
    assert r.status_code == 200 and b"/Subtype /Image" in r.content

    # Odstránenie loga.
    assert (await client.delete(f"{API}/organizations/{oid}/logo", headers=foreman.headers)).status_code == 403
    r = await client.delete(f"{API}/organizations/{oid}/logo", headers=owner.headers)
    assert r.status_code == 200 and r.json()["logo_path"] is None
    assert (await client.get(f"{API}/organizations/{oid}/logo", headers=owner.headers)).status_code == 404
    r = await client.get(f"{API}/projects/{p['id']}/report", headers=owner.headers, params={"format": "pdf"})
    assert b"/Subtype /Image" not in r.content


async def test_logo_animation(client):
    owner = Actor(unique_email("anim-owner"))
    oid = (await register(client, owner, 8901403))["id"]
    p = await new_project(client, owner, oid, "LA-1")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    outsider = Actor(unique_email("anim-out"))
    await register(client, outsider, 8901404, "Cudzia s.r.o.")

    async def change(actor, value):
        return (await client.patch(f"{API}/organizations/{oid}/logo", headers=actor.headers, json={"animation": value})).status_code

    async def shown(actor):
        me = (await client.get(f"{API}/me", headers=actor.headers)).json()
        return next(m["logo_animation"] for m in me["memberships"] if m["organization_id"] == oid)

    assert await change(owner, "bounce") == 404                      # bez loga niet čo nastaviť
    assert await shown(owner) == "zoom-out"
    assert (await put_logo(client, owner, oid, image("PNG"))).status_code == 200
    assert await change(owner, "spin") == 422
    assert await change(foreman, "none") == 403 and await change(outsider, "none") == 403
    assert await change(owner, "bounce") == 204
    assert await shown(foreman) == "bounce"
    # Výmena loga voľbu animácie nezmení.
    assert (await put_logo(client, owner, oid, image("PNG", (300, 200)))).status_code == 200
    assert await shown(owner) == "bounce"


async def test_logo_saved_before_response(client, monkeypatch):
    """Web hneď po nahratí loga ukladá animáciu, preto sa zmena musí potvrdiť v databáze ešte pred odpoveďou."""
    owner = Actor(unique_email("logo-commit"))
    oid = (await register(client, owner, 8901479))["id"]
    events: list[str] = []
    original = deps.user_transaction

    @asynccontextmanager
    async def recorded(*args):
        async with original(*args) as conn:
            yield conn
        events.append("commit")

    async def recorded_app(scope, receive, send):
        async def recorded_send(message):
            if message["type"] == "http.response.start":
                events.append("response")
            await send(message)
        await app(scope, receive, recorded_send)

    monkeypatch.setattr(deps, "user_transaction", recorded)
    async with AsyncClient(transport=ASGITransport(app=recorded_app), base_url="http://test") as c:
        assert (await put_logo(c, owner, oid, image("PNG", (60, 30)))).status_code == 200
        r = await c.patch(f"{API}/organizations/{oid}/logo", headers=owner.headers, json={"animation": "bounce"})
        assert r.status_code == 204, r.text
        assert (await c.delete(f"{API}/organizations/{oid}/logo", headers=owner.headers)).status_code == 200
    assert events == ["commit", "response"] * 3
