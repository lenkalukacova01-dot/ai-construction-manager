"""Etapa 3: projektová dokumentácia s verziami (úložisko emuluje moto)."""
from urllib.parse import parse_qs, urlparse

import psycopg
import pytest

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio
PDF = b"%PDF-1.7\n" + b"0" * 2048


def key_from_url(url: str) -> str:
    return urlparse(url).path.split("/acm-test/", 1)[-1] if "/acm-test/" in url else urlparse(url).path.lstrip("/")


async def upload(client, s3, actor, project_id, content=PDF, document_id=None, title="Stavebné povolenie",
                 mime="application/pdf", declared=None, expect=201):
    r = await client.post(f"{API}/projects/{project_id}/documents/uploads", headers=actor.headers, json={
        "document_id": document_id, "title": title, "category": "permit", "file_name": "povolenie č.1.pdf",
        "mime_type": mime, "size_bytes": declared or len(content)})
    assert r.status_code == expect, r.text
    if expect != 201:
        return None
    t = r.json()
    q = parse_qs(urlparse(t["upload_url"]).query)
    assert "X-Amz-Signature" in q and int(q["X-Amz-Expires"][0]) <= 300
    assert "content-length" in q["X-Amz-SignedHeaders"][0] and "content-type" in q["X-Amz-SignedHeaders"][0]
    # Prehliadač by nahral súbor na podpísanú URL; tu ho uložíme priamo do emulovaného úložiska.
    s3.put_object(Bucket="acm-test", Key=key_from_url(t["upload_url"]), Body=content, ContentType=mime)
    return t


async def test_document_upload_versions_and_download(client, s3):
    owner = Actor(unique_email("doc-owner"), "Vlastník Dokumentov")
    org = await register(client, owner, 3000001)
    p = await new_project(client, owner, org["id"], "D-001")

    t1 = await upload(client, s3, owner, p["id"])
    # Pred dokončením dokument nemá aktuálnu verziu a nedá sa stiahnuť.
    d = (await client.get(f"{API}/documents/{t1['document_id']}", headers=owner.headers)).json()
    assert d["current_version_no"] is None and d["versions"][0]["status"] == "pending"
    assert (await client.get(f"{API}/document-versions/{t1['version_id']}/download", headers=owner.headers)).status_code == 409

    r = await client.post(f"{API}/document-versions/{t1['version_id']}/complete", headers=owner.headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ready" and r.json()["created_by_name"] == "Vlastník Dokumentov"
    assert (await client.post(f"{API}/document-versions/{t1['version_id']}/complete", headers=owner.headers)).status_code == 409

    # Nová verzia toho istého dokumentu.
    t2 = await upload(client, s3, owner, p["id"], content=PDF + b"v2", document_id=t1["document_id"])
    assert t2["version_no"] == 2 and t2["document_id"] == t1["document_id"]
    assert (await client.post(f"{API}/document-versions/{t2['version_id']}/complete", headers=owner.headers)).status_code == 200
    docs = (await client.get(f"{API}/projects/{p['id']}/documents", headers=owner.headers)).json()
    assert len(docs) == 1 and docs[0]["current_version_no"] == 2 and docs[0]["current_size_bytes"] == len(PDF) + 2

    # Stiahnutie: krátkodobý podpísaný odkaz na správny objekt; ak to firma chce, zapíše sa do auditu.
    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        conn.execute("UPDATE core.organization_settings SET audit_document_views = true WHERE organization_id = %s", [org["id"]])
    r = await client.get(f"{API}/document-versions/{t1['version_id']}/download", headers=owner.headers)
    assert r.status_code == 200
    url = r.json()["url"]
    assert key_from_url(url) == key_from_url(t1["upload_url"]) and "response-content-disposition" in url
    logs = (await client.get(f"{API}/organizations/{org['id']}/audit-logs", headers=owner.headers)).json()
    items = logs["items"] if isinstance(logs, dict) else logs
    assert any(e["action"] == "VIEW" and e["record_id"] == t1["version_id"] for e in items)

    # Archivácia dokumentu; verzie zostávajú.
    r = await client.patch(f"{API}/documents/{t1['document_id']}", headers=owner.headers,
                           json={"archived": True, "version": docs[0]["version"]})
    assert r.status_code == 200 and r.json()["archived"] is True
    assert (await client.get(f"{API}/projects/{p['id']}/documents", headers=owner.headers)).json() == []
    await upload(client, s3, owner, p["id"], document_id=t1["document_id"], expect=404)


async def test_document_upload_validation_and_integrity(client, s3):
    owner = Actor(unique_email("doc-val"))
    org = await register(client, owner, 3000002)
    p = await new_project(client, owner, org["id"], "D-002")

    # Nepovolený typ, prázdny názov, príliš veľký súbor, cesta v názve súboru.
    await upload(client, s3, owner, p["id"], mime="text/html", expect=422)
    await upload(client, s3, owner, p["id"], title=None, expect=422)
    await upload(client, s3, owner, p["id"], declared=200 * 1024 * 1024, expect=422)
    r = await client.post(f"{API}/projects/{p['id']}/documents/uploads", headers=owner.headers, json={
        "title": "x", "file_name": "../../etc/passwd", "mime_type": "application/pdf", "size_bytes": 10})
    assert r.status_code == 422

    # Súbor v úložisku chýba -> verzia zostáva čakajúca; iná veľkosť -> verzia je neúspešná.
    r = await client.post(f"{API}/projects/{p['id']}/documents/uploads", headers=owner.headers, json={
        "title": "Výkres", "file_name": "a.pdf", "mime_type": "application/pdf", "size_bytes": 100})
    vid = r.json()["version_id"]
    assert (await client.post(f"{API}/document-versions/{vid}/complete", headers=owner.headers)).status_code == 409
    t = await upload(client, s3, owner, p["id"], declared=len(PDF) + 1)
    r = await client.post(f"{API}/document-versions/{t['version_id']}/complete", headers=owner.headers)
    assert r.status_code == 422
    d = (await client.get(f"{API}/documents/{t['document_id']}", headers=owner.headers)).json()
    assert d["versions"][0]["status"] == "failed" and d["current_version_no"] is None

    # Ani priamo v databáze nemožno zmeniť nahratú verziu alebo si nastaviť aktuálnu verziu.
    ok = await upload(client, s3, owner, p["id"])
    await client.post(f"{API}/document-versions/{ok['version_id']}/complete", headers=owner.headers)
    with psycopg.connect(TEST_DSN) as conn:
        for stmt in (f"UPDATE documents.document_versions SET storage_key = storage_key || 'x' WHERE id = '{ok['version_id']}'",
                     f"DELETE FROM documents.document_versions WHERE id = '{ok['version_id']}'",
                     f"UPDATE documents.documents SET current_version_no = 9 WHERE id = '{ok['document_id']}'"):
            conn.execute("SET ROLE authenticated")
            conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
            with pytest.raises(psycopg.Error):
                conn.execute(stmt)
            conn.rollback()


async def test_document_permissions(client, s3):
    owner = Actor(unique_email("doc-perm"))
    org = await register(client, owner, 3000003)
    oid = org["id"]
    p1 = await new_project(client, owner, oid, "D-101")
    p2 = await new_project(client, owner, oid, "D-102")
    site = await invite_and_join(client, owner, oid, "site_manager", [p1["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p1["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p1["id"]])

    t = await upload(client, s3, site, p1["id"])
    assert (await client.post(f"{API}/document-versions/{t['version_id']}/complete", headers=site.headers)).status_code == 200
    await upload(client, s3, site, p2["id"], expect=403)

    # Majster číta a sťahuje, ale nenahráva. Dokončiť cudzie nahrávanie nemôže nikto iný.
    assert len((await client.get(f"{API}/projects/{p1['id']}/documents", headers=foreman.headers)).json()) == 1
    assert (await client.get(f"{API}/document-versions/{t['version_id']}/download", headers=foreman.headers)).status_code == 200
    await upload(client, s3, foreman, p1["id"], expect=403)
    pending = await upload(client, s3, site, p1["id"], document_id=t["document_id"])
    assert (await client.post(f"{API}/document-versions/{pending['version_id']}/complete",
                              headers=owner.headers)).status_code == 403

    # Zamestnanec dokumentáciu nevidí (podľa matice rolí MVP 1).
    assert (await client.get(f"{API}/projects/{p1['id']}/documents", headers=worker.headers)).json() == []
    assert (await client.get(f"{API}/document-versions/{t['version_id']}/download", headers=worker.headers)).status_code == 404

    stranger = Actor(unique_email("doc-x"))
    await register(client, stranger, 3000004, "Cudzia")
    assert (await client.get(f"{API}/documents/{t['document_id']}", headers=stranger.headers)).status_code == 404
    assert (await client.get(f"{API}/document-versions/{t['version_id']}/download", headers=stranger.headers)).status_code == 404
