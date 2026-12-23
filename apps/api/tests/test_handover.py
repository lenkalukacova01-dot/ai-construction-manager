"""Etapa 48: odovzdávacia dokumentácia v jednom ZIP."""

import io
import zipfile
from datetime import datetime

import pytest

from app.handover import Entry, safe_name, stream_zip, unique

from .conftest import Actor, unique_email
from .test_core_flows import API, invite_and_join, register
from .test_documents import PDF
from .test_documents import upload as upload_document
from .test_passport import add_asset, call, setup_building
from .test_passport import upload as upload_file
from .test_quality import inspection, set_item


def test_names_and_streaming():
    assert safe_name("Výkres č.1 / 1.NP: pôdorys.pdf") == "Vykres c.1 - 1.NP- podorys.pdf"
    assert safe_name("../../etc/passwd") == "etc-passwd" and safe_name("???") == "subor"
    long = safe_name("a" * 200 + ".pdf")
    assert len(long) == 90 and long.endswith(".pdf")
    es = unique([Entry("a/x.pdf", b"1"), Entry("a/X.pdf", b"2"), Entry("a/zle.bin", key="nie"), Entry("a/v.bin", key="ano")])
    assert [e.path for e in es] == ["a/x.pdf", "a/X (2).pdf", "a/zle.bin", "a/v.bin"]

    def read(key):
        if key == "nie":
            raise OSError("chýba")
        yield b"A" * 1000
        yield b"B" * 1000

    parts = list(stream_zip(es, read, datetime(2026, 1, 1)))
    assert len(parts) > 3
    z = zipfile.ZipFile(io.BytesIO(b"".join(parts)))
    assert z.testzip() is None and z.read("a/v.bin") == b"A" * 1000 + b"B" * 1000 and z.read("a/X (2).pdf") == b"2"
    assert "a/zle.bin" in z.read("CHYBAJUCE SUBORY.txt").decode("utf-8-sig") and "a/zle.bin" not in z.namelist()


@pytest.mark.asyncio
async def test_handover_package(client, s3):
    owner, oid, pid, _ = await setup_building(client, 9480001, "OD-1")
    worker = await invite_and_join(client, owner, oid, "employee", [pid])
    pm = await invite_and_join(client, owner, oid, "project_manager", [pid])
    rival = Actor(unique_email("od-r"))
    await register(client, rival, 9480002)
    a = await add_asset(client, owner, pid, internal_note="INTERNE: cena 4200", warranty_until="2030-01-01", manufacturer="Viessmann")
    await add_asset(client, owner, pid, kind="hidden", name="Rozvody v podlahe")
    await upload_file(client, s3, owner, a["id"], PDF, mime="application/pdf", category="manual")
    secret = b"%PDF-1.7\n" + b"9" * 500
    await upload_file(client, s3, owner, a["id"], secret, mime="application/pdf", category="other", public=False)
    t = await upload_document(client, s3, owner, pid, title="Stavebné povolenie")
    r = await client.post(f"{API}/document-versions/{t['version_id']}/complete", headers=owner.headers)
    assert r.status_code == 200, r.text
    ins = await inspection(client, owner, pid, kind="handover", title="Odovzdanie bytu", items=["Vykurovacia skúška"])

    url = f"/projects/{pid}/handover"
    await call(client, worker, "GET", url, expect=403)
    await call(client, rival, "GET", url, expect=404)
    await call(client, worker, "GET", url + ".zip", expect=403)
    await call(client, rival, "GET", url + ".zip", expect=404)
    o = await call(client, owner, "GET", url)
    assert (
        o["assets"] == 2 and o["public_files"] == 1 and o["internal_files"] == 1 and o["draft_inspections"] == 1 and o["inspections"] == 0
    )
    assert [(g["name"], g["missing"]) for g in o["gaps"]] == [("Plynový kotol", ["warranty", "revision"])]
    assert {d["category"]: d["files"] for d in o["documents"]}["permit"] == 1 and "invoice" not in {d["category"] for d in o["documents"]}

    async def get(**params):
        r = await client.get(f"{API}{url}.zip", headers=owner.headers, params=params)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "application/zip" and "odovzdanie-OD-1-" in r.headers["content-disposition"]
        z = zipfile.ZipFile(io.BytesIO(r.content))
        assert z.testzip() is None
        return z

    z = await get()
    names = z.namelist()
    assert (
        not any(n.startswith("2 ") for n in names)
        and "CHYBAJUCE SUBORY.txt" not in names
        and sum("Plynovy kotol/" in n for n in names) == 1
    )
    assert z.read(next(n for n in names if "/Navody/" in n)) == PDF
    raw = b"".join(z.read(n) for n in names) + zipfile.ZipFile(io.BytesIO(z.read("1 Pas budovy/zariadenia a revizie.xlsx"))).read(
        "xl/worksheets/sheet1.xml"
    )
    assert b"INTERNE" not in raw and secret not in raw
    assert "Lipov" in z.read("OBSAH.txt").decode("utf-8-sig")
    z = await get(category=["permit"], internal_files="true")
    assert z.read("2 Dokumenty/Povolenia/Stavebne povolenie.pdf") == PDF
    assert secret in [z.read(n) for n in z.namelist()]
    await call(client, owner, "GET", url + ".zip?category=invoice", expect=422)

    det = await set_item(client, owner, ins["items"][0], "ok")
    r = await client.post(f"{API}/inspections/{ins['id']}/complete?version={det['version']}", headers=owner.headers)
    assert r.status_code == 200, r.text
    names = (await get()).namelist()
    assert any(n.startswith("3 Protokoly z kontrol/") and n.endswith("Odovzdanie bytu.pdf") for n in names)
    assert not any(n.startswith("3 ") for n in (await get(inspections="false")).namelist())
    await call(client, pm, "GET", url)  # projektový manažér smie balík pripraviť tiež
